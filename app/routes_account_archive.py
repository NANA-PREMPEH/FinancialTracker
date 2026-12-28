from contextlib import contextmanager
from datetime import datetime, timezone
import json

from flask import Blueprint, Response, current_app, flash, jsonify, redirect, request, session, url_for
from flask_login import current_user, login_required
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.utils import secure_filename
import sqlalchemy as sa

from . import db
from . import account_archive as archive
from .routes_financial_controls import verify_csrf

portable = Blueprint('portable', __name__, url_prefix='/backup/account')


@contextmanager
def transaction():
    # A separate connection avoids adopting the login loader's existing transaction.
    with db.engine.connect().execution_options(isolation_level='SERIALIZABLE') as conn:
        with conn.begin():
            yield conn


def download(content, prefix, manifest, kind):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    name = f'{prefix}_{stamp}.zip'
    with db.engine.begin() as conn:
        history = db.metadata.tables['backup_history']
        conn.execute(history.insert().values(
            user_id=current_user.id, backup_type=kind, file_name=name, file_size=len(content),
            record_count=sum(manifest['counts'].values()), checksum=archive.digest(content),
            status='completed', notes='Generated verified account ZIP'))
    return Response(content, mimetype='application/zip', headers={
        'Content-Disposition': f'attachment; filename="{name}"',
        'Cache-Control': 'no-store'})


def upload():
    f = request.files.get('file')
    if not f:
        raise ValueError('Choose a FinancialTracker ZIP backup.')
    raw = f.read(archive.LIMIT + 1)
    if len(raw) > archive.LIMIT:
        raise ValueError('Archive exceeds 128 MiB.')
    return raw


def failure(exc):
    if isinstance(exc, (ValueError, OSError)):
        return str(exc)
    current_app.logger.warning('Portable backup validation failed (%s)', type(exc).__name__)
    return 'The database or a record constraint prevented this operation. Preview again before retrying.'


def restore_feedback(message, success=False):
    if request.form.get('return_to') == 'backup':
        flash(message, 'success' if success else 'error')
        return redirect(url_for('backup.backup_page'), code=303)
    if success:
        return jsonify(message=message)
    return jsonify(error=message), 400


def proof_signer(step):
    return URLSafeTimedSerializer(current_app.secret_key, salt='account-zip-' + step)


def restore_ticket(step, uid):
    token = request.form.get('restore_proof')
    if token:
        try:
            ticket = proof_signer(step).loads(token, max_age=3600)
        except BadData:
            raise ValueError('This restore confirmation expired or is invalid. Preview the ZIP again.') from None
        if ticket[0] == uid:
            return ticket
        raise ValueError('This restore confirmation belongs to another account.')
    # Compatibility with existing clients that use the session-based flow.
    return session.get('account_restore')


@portable.post('/download')
@login_required
def export_zip():
    verify_csrf()
    try:
        with transaction() as conn:
            payload, files = archive.snapshot(conn, current_user.id)
        content = archive.pack(payload, files, current_user.id)
        manifest, _, _ = archive.unpack(content)
        return download(content, 'financialtracker_account', manifest, 'manual')
    except (ValueError, OSError, sa.exc.SQLAlchemyError) as exc:
        flash(failure(exc), 'error')
        return redirect(url_for('backup.backup_page'))


def destination(conn, uid):
    if conn.dialect.name in ('mysql', 'mariadb'):
        narrow = conn.execute(sa.text("""
            SELECT table_name, column_name FROM information_schema.columns
            WHERE table_schema = DATABASE()
              AND (data_type = 'float' OR (data_type = 'datetime' AND datetime_precision < 6))
        """))
        financial = {t.name for t in archive.tables()}
        if any(name in financial for name, _ in narrow):
            raise ValueError('This MySQL installation needs the financial precision migration. Run flask db upgrade before restoring.')
    share = db.metadata.tables['wallet_share']
    if conn.scalar(sa.select(share.c.id).where(share.c.owner_id == uid).limit(1)):
        raise ValueError('Replacing this account would affect shared wallets. Review outgoing wallet shares first.')
    # Detect references owned by a different account, even on SQLite installations
    # that have foreign-key enforcement disabled.
    for child in archive.tables():
        for fk in child.foreign_keys:
            parent = fk.column.table
            if parent.name in archive.LOCAL:
                continue
            if parent is child:
                parent = parent.alias()
            referenced = sa.select(parent.c.id).where(archive.owner(parent, uid))
            edge = sa.select(child.c.id).where(~archive.owner(child, uid), fk.parent.in_(referenced)).limit(1)
            if conn.scalar(edge):
                raise ValueError(f'Replacement would affect another account’s {child.name} record.')
    return archive.snapshot(conn, uid)


@portable.post('/preview')
@login_required
def preview():
    verify_csrf()
    session.pop('account_restore', None)
    try:
        uid = current_user.id
        raw = upload()
        manifest, records, files = archive.unpack(raw)
        archive.stage(records)
        with transaction() as conn:
            payload, _ = destination(conn, uid)
        before = {name: len(rows) for name, rows in json.loads(payload).items()}
        session['account_restore'] = [uid, archive.digest(raw), archive.digest(payload), False]
        return jsonify(before=before, after=manifest['counts'], files=len(files),
                       preview_proof=proof_signer('preview').dumps(session['account_restore']))
    except (ValueError, TypeError, ArithmeticError, OSError, sa.exc.SQLAlchemyError) as exc:
        return jsonify(error=failure(exc)), 400


@portable.post('/rollback-copy')
@login_required
def rollback_copy():
    verify_csrf()
    try:
        uid = current_user.id
        ticket = restore_ticket('preview', uid)
        if not ticket or ticket[0] != uid:
            raise ValueError('Preview the replacement first.')
        with transaction() as conn:
            payload, files = destination(conn, uid)
        if archive.digest(payload) != ticket[2]:
            raise ValueError('Account data changed. Preview again for current counts.')
        content = archive.pack(payload, files, uid)
        manifest, records, _ = archive.unpack(content)
        archive.stage(records)
        response = download(content, 'financialtracker_before_replace', manifest, 'pre_restore')
        if request.form.get('delivery') == 'inline':
            # The browser creates the actual download from the verified bytes.
            # An attachment response to fetch can be diverted to a download handler.
            response.headers.pop('Content-Disposition')
        session['account_restore'] = [*ticket[:3], True]
        response.headers['X-Restore-Proof'] = proof_signer('rollback').dumps(session['account_restore'])
        return response
    except (ValueError, TypeError, ArithmeticError, OSError, sa.exc.SQLAlchemyError) as exc:
        return restore_feedback(failure(exc))


@portable.post('/replace')
@login_required
def restore():
    verify_csrf()
    created = []
    try:
        uid = current_user.id
        raw = upload()
        ticket = restore_ticket('rollback', uid)
        if not ticket or ticket[:2] != [uid, archive.digest(raw)] or not ticket[3]:
            raise ValueError('Preview this ZIP and download the rollback copy first.')
        manifest, records, files = archive.unpack(raw)
        with transaction() as conn:
            user = db.metadata.tables['user']
            conn.execute(sa.select(user.c.id).where(user.c.id == uid).with_for_update())
            payload, _ = destination(conn, uid)
            if archive.digest(payload) != ticket[2]:
                raise ValueError('Account data changed. Preview again before replacing it.')
            paths = archive.write_files(files, records, created)
            archive.replace(conn, uid, records, paths)
            history = db.metadata.tables['backup_history']
            name = secure_filename(request.files['file'].filename or '')[:200] or 'account.zip'
            conn.execute(history.insert().values(user_id=uid, backup_type='restore',
                file_name=name, file_size=len(raw), record_count=sum(manifest['counts'].values()),
                checksum=archive.digest(raw), status='completed', notes='Portable ZIP account replacement'))
        created.clear()
        session.pop('account_restore', None)
        transactions = manifest['counts']['expense']
        wallets = manifest['counts']['wallet']
        return restore_feedback(f'Account replaced successfully. Restored {transactions:,} transactions and {wallets:,} wallets.', success=True)
    except (ValueError, TypeError, ArithmeticError, OSError, sa.exc.SQLAlchemyError) as exc:
        return restore_feedback(failure(exc))
    finally:
        for path in created:
            path.unlink(missing_ok=True)
