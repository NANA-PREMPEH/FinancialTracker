"""Portable account archives. All SQL is built from the application's table metadata."""
from datetime import date, datetime, timezone
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import re
from uuid import uuid4
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

from flask import current_app
import sqlalchemy as sa

from . import db

VERSION = 1
LIMIT = 128 * 1024 * 1024
# Deployment data, identity, access grants and delivery credentials belong to
# the destination. In particular an uploaded archive must never grant access.
LOCAL = set("""user exchange_rate wallet_share api_key password_reset_token
email_verification_token push_subscription backup_history security_event webhook_endpoint""".split())
CHILD = {'trade_line': 'document_id', 'statement_line': 'statement_id', 'statement_match': 'line_id'}
FILES = {'expense': 'receipt_path', 'trade_document': 'attachment_path'}


def tables():
    return [t for t in db.metadata.sorted_tables if t.name not in LOCAL]


def owner(t, uid):
    if 'user_id' in t.c:
        return t.c.user_id == uid
    column = t.c[CHILD[t.name]]
    parent = next(iter(column.foreign_keys)).column.table
    return column.in_(sa.select(parent.c.id).where(owner(parent, uid)))


def encode(value):
    def scalar(obj):
        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        if isinstance(obj, Decimal):
            return str(obj)
        raise TypeError('Unsupported archive field type.')
    return json.dumps(value, default=scalar, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), allow_nan=False).encode()


def digest(content):
    return sha256(content).hexdigest()


def root(table):
    if table == 'expense':
        return Path(current_app.static_folder) / 'receipts'
    return Path(current_app.instance_path) / 'financial_documents'


def file_kind(data):
    for signature, ext in ((b'%PDF-', '.pdf'), (b'\x89PNG\r\n\x1a\n', '.png'),
                           (b'\xff\xd8\xff', '.jpg'), (b'GIF87a', '.gif'), (b'GIF89a', '.gif')):
        if data.startswith(signature):
            return ext
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return '.webp'
    raise ValueError('Unsupported attachment format. Use PDF, JPEG, PNG, GIF or WebP.')


def snapshot(conn, uid):
    user = db.metadata.tables['user']
    currency = conn.execute(sa.select(user.c.default_currency).where(user.c.id == uid)).scalar_one()
    records, files = {'account_preferences': [{'default_currency': currency}]}, {}
    total = 0
    for t in tables():
        records[t.name] = rows = []
        for result in conn.execute(sa.select(t).where(owner(t, uid)).order_by(t.c.id)).mappings():
            row = dict(result)
            field = FILES.get(t.name)
            if field and row[field]:
                directory = root(t.name).resolve()
                path = (directory / Path(row[field]).name).resolve()
                if path.parent != directory or not path.is_file():
                    raise ValueError(f'Missing attachment for {t.name} #{row["id"]}: {Path(row[field]).name}')
                if path.stat().st_size > LIMIT:
                    raise ValueError('Attachment exceeds the archive size limit.')
                content = path.read_bytes()
                file_kind(content)
                key = digest(content)
                if row.get('attachment_sha256') and row['attachment_sha256'] != key:
                    raise ValueError(f'Attachment checksum mismatch for {t.name} #{row["id"]}.')
                if key not in files:
                    total += len(content)
                    if total > LIMIT:
                        raise ValueError('Archive exceeds 128 MiB.')
                    files[key] = content
                row[field] = key
            rows.append(row)
    payload = encode(records)
    if total + len(payload) > LIMIT - 65536:
        raise ValueError('Archive exceeds 128 MiB.')
    return payload, files


def pack(payload, files, uid):
    counts = {k: len(v) for k, v in json.loads(payload).items()}
    manifest = dict(format='financialtracker.account', version=VERSION, source_user=uid,
                    created=datetime.now(timezone.utc).isoformat(), counts=counts,
                    records_sha256=digest(payload), files=sorted(files))
    buf = BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as archive:
        archive.writestr('manifest.json', encode(manifest))
        archive.writestr('records.json', payload)
        for key, content in files.items():
            archive.writestr('files/' + key, content)
    return buf.getvalue()


def unpack(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            names = archive.namelist()
            if (len(raw) > LIMIT or len(names) != len(set(names)) or
                    sum(i.file_size for i in archive.infolist()) > LIMIT):
                raise ValueError('Duplicate archive entry or size above 128 MiB.')
            manifest = json.loads(archive.read('manifest.json'))
            if manifest['format'] != 'financialtracker.account' or manifest['version'] != VERSION:
                raise ValueError('Unsupported account backup version.')
            payload = archive.read('records.json')
            if digest(payload) != manifest['records_sha256']:
                raise ValueError('Record checksum mismatch.')
            records = json.loads(payload)
            if set(records) != {'account_preferences', *(t.name for t in tables())}:
                raise ValueError('Backup table set differs from this application version.')
            if manifest['counts'] != {k: len(v) for k, v in records.items()}:
                raise ValueError('Manifest record counts differ from the data.')
            files = {}
            for key in manifest['files']:
                content = archive.read('files/' + key)
                if digest(content) != key:
                    raise ValueError('Attachment checksum mismatch.')
                file_kind(content)
                files[key] = content
            if set(names) != {'manifest.json', 'records.json', *('files/' + k for k in files)}:
                raise ValueError('Unexpected archive entries.')
            validate(records, files, manifest['source_user'])
            return manifest, records, files
    except (BadZipFile, KeyError, TypeError, AttributeError, UnicodeError, RuntimeError, OSError) as exc:
        raise ValueError('Invalid or incomplete FinancialTracker ZIP backup.') from exc


def validate(records, files, source_user):
    if type(source_user) is not int or source_user <= 0:
        raise ValueError('Invalid source account ID.')
    prefs = records['account_preferences']
    if (not isinstance(prefs, list) or len(prefs) != 1 or not isinstance(prefs[0], dict)
            or set(prefs[0]) != {'default_currency'}):
        raise ValueError('Invalid account preferences.')
    typed(db.metadata.tables['user'].c.default_currency, prefs[0]['default_currency'])
    ids = {}
    used = set()
    for t in tables():
        ids[t.name] = set()
        for row in records[t.name]:
            if not isinstance(row, dict) or set(row) != set(t.c.keys()):
                raise ValueError(f'Unexpected columns in {t.name}.')
            rid = row['id']
            if type(rid) is not int or rid <= 0 or rid in ids[t.name]:
                raise ValueError(f'Invalid or duplicate {t.name} ID.')
            ids[t.name].add(rid)
            if 'user_id' in row and row['user_id'] != source_user:
                raise ValueError(f'Ownership mismatch for {t.name} #{rid}.')
            field = FILES.get(t.name)
            if field and row[field] is not None:
                key = row[field]
                if key not in files or row.get('attachment_sha256') not in (None, key):
                    raise ValueError(f'Missing or inconsistent attachment for {t.name} #{rid}.')
                used.add(key)
    if used != set(files):
        raise ValueError('Archive contains unreferenced attachments.')
    for t in tables():
        for fk in t.foreign_keys:
            parent = fk.column.table.name
            if parent == 'user':
                continue
            for row in records[t.name]:
                value = row[fk.parent.name]
                if value is not None and value not in ids[parent]:
                    raise ValueError(f'{t.name} #{row["id"]}: {fk.parent.name} references missing {parent} #{value}.')


def typed(column, value):
    if value is None:
        if not column.nullable:
            raise ValueError(f'{column} requires a value.')
        return None
    kind = column.type.python_type
    if kind in (datetime, date):
        return kind.fromisoformat(value)
    if kind is Decimal:
        number = Decimal(value)
        if not number.is_finite():
            raise ValueError(f'{column} requires a finite amount.')
        return number
    if kind is str:
        if not isinstance(value, str) or (column.type.length and len(value) > column.type.length):
            raise ValueError(f'Invalid text for {column}.')
    elif kind is int and type(value) is not int:
        raise ValueError(f'{column} requires a whole number.')
    elif kind is bool and type(value) is not bool:
        raise ValueError(f'{column} requires a boolean.')
    elif kind is float and (type(value) not in (int, float) or not math.isfinite(value)):
        raise ValueError(f'{column} requires a finite number.')
    return value


def write_files(files, records, created):
    paths = {}
    for table, field in FILES.items():
        for key in {row[field] for row in records[table] if row[field]}:
            content = files[key]
            directory = root(table)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (uuid4().hex + file_kind(content))
            with path.open('xb') as stream:
                created.append(path)
                stream.write(content)
            paths[table, key] = ('receipts/' if table == 'expense' else '') + path.name
    return paths


def replace(conn, uid, records, paths):
    order = tables()
    share = db.metadata.tables['wallet_share']
    if conn.scalar(sa.select(share.c.id).where(share.c.owner_id == uid).limit(1)):
        raise ValueError('This account has outgoing wallet shares. Resolve those grants before replacing its wallets.')
    for t in reversed(order):
        # Self-referencing rows can point forward or backward in the same table.
        for fk in t.foreign_keys:
            if fk.column.table is t:
                conn.execute(t.update().where(owner(t, uid)).values({fk.parent.name: None}))
        conn.execute(t.delete().where(owner(t, uid)))
    mappings, pending = {}, []
    for t in order:
        mapping = mappings[t.name] = {}
        for source in records[t.name]:
            row = {c.name: typed(c, source[c.name]) for c in t.c if c.name != 'id'}
            for fk in t.foreign_keys:
                field, parent = fk.parent.name, fk.column.table
                if parent.name == 'user':
                    row[field] = uid
                elif row[field] is not None:
                    if parent is t:
                        row[field] = None
                    else:
                        row[field] = mappings[parent.name][row[field]]
            field = FILES.get(t.name)
            if field and row[field]:
                row[field] = paths[t.name, row[field]]
            try:
                new_id = conn.execute(t.insert().values(row)).inserted_primary_key[0]
            except (sa.exc.IntegrityError, sa.exc.DataError, sa.exc.StatementError) as exc:
                raise ValueError(f'{t.name} #{source["id"]} failed a database constraint or field check.') from exc
            mapping[source['id']] = new_id
            for fk in t.foreign_keys:
                if fk.column.table is t and source[fk.parent.name] is not None:
                    pending.append((t, new_id, fk.parent.name, source[fk.parent.name]))
    for t, rid, field, old_id in pending:
        conn.execute(t.update().where(t.c.id == rid).values({field: mappings[t.name][old_id]}))
    remap_embedded(conn, records, mappings)
    # Verify against values read back from the destination driver. A successful
    # INSERT alone does not detect a server silently rounding a FLOAT or DATETIME.
    for t in order:
        columns = [c for c in t.c if isinstance(c.type, (sa.Float, sa.DateTime))]
        if not columns or not records[t.name]:
            continue
        expected = {mappings[t.name][row['id']]: row for row in records[t.name]}
        query = sa.select(t.c.id, *columns).where(owner(t, uid))
        for saved in conn.execute(query).mappings():
            row = expected[saved['id']]
            for col in columns:
                if saved[col.name] != typed(col, row[col.name]):
                    raise ValueError(f'{t.name} #{row["id"]}: the destination changed the precision of {col.name}.')
    user = db.metadata.tables['user']
    conn.execute(user.update().where(user.c.id == uid).values(records['account_preferences'][0]))

def remap_embedded(conn, records, maps):
    aliases = {'capital_pool': 'equity_capital', 'new_transaction': 'expense', 'transaction': 'expense',
               'account': 'chart_of_account', 'document': 'trade_document', 'bucket': 'money_bucket',
               'statement': 'statement_import', 'line': 'statement_line'}

    def translate(table, old, historical=False):
        if old in (None, ''):
            return old
        try:
            new = maps[table][int(old)]
        except (KeyError, ValueError, TypeError):
            if historical:
                return None
            raise ValueError(f'Unresolved embedded reference to {table} #{old}.')
        return str(new) if isinstance(old, str) else new

    def walk(value, historical=False):
        if isinstance(value, list):
            return [walk(v, historical) for v in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, child in value.items():
            name = key.removesuffix('_id')
            name = aliases.get(name, name)
            if historical and key in ('receipt_path', 'attachment_path'):
                # An old snapshot can refer to a file outside this archive.
                # Keep its source path only in the immutable origin details.
                result[key] = None
            elif key == 'archive_origin' and historical:
                result[key] = child
            elif key.endswith('_id') and name in maps:
                result[key] = translate(name, child, historical)
            else:
                result[key] = walk(child, historical)
        return result

    duplicate_keys = {}
    if any(r['finding_key'].startswith('duplicate:') for r in records['financial_finding_state']):
        groups = defaultdict(list)
        for row in records['expense']:
            signature = (row['wallet_id'], row['date'][:10], row['transaction_type'],
                         round(row['amount'], 2), ' '.join(row['description'].lower().split()))
            groups[signature].append(row)
        for group in groups.values():
            if len(group) < 2:
                continue
            def finding_key(ids):
                return 'duplicate:' + digest(','.join(map(str, ids)).encode())[:24]
            old = sorted((r['date'], r['id']) for r in group)
            new = sorted((r['date'], maps['expense'][r['id']]) for r in group)
            duplicate_keys[finding_key(i for _, i in old)] = finding_key(i for _, i in new)

    for name in ('planning_preference', 'saved_financial_report', 'automation_rule', 'audit_log', 'financial_finding_state'):
        t = db.metadata.tables[name]
        for row in records[name]:
            changes = {}
            if name == 'planning_preference':
                for field, target in [('eligible_wallet_ids', 'wallet'), ('essential_category_ids', 'category')]:
                    changes[field] = [translate(target, value) for value in row[field]]
            elif name == 'saved_financial_report':
                changes['filters'] = walk(row['filters'])
            elif name == 'automation_rule':
                def condition_id(match):
                    field, operator, value = match.groups()
                    mapped = translate(field, value) if value != '0' else value
                    return field + '_id' + operator + mapped
                condition = row['condition'] or ''
                rewritten = re.sub(r'\b(wallet|category|project)_id(\s*(?:==|!=|>=|<=|>|<)\s*)(\d+)\b',
                                   condition_id, condition)
                if rewritten != condition:
                    changes['condition'] = rewritten
                try:
                    params = json.loads(row['action_params'] or '{}')
                except ValueError:
                    params = {}  # Legacy rules may store a plain-text action.
                updated = walk(params)
                if updated != params:
                    changes['action_params'] = json.dumps(updated)
            elif name == 'audit_log':
                target = row['table_name']
                if target == 'automation_suggestion':
                    target = 'audit_log'
                current = translate(target, row['record_id'], True)
                changes['record_id'] = current
                try:
                    original = json.loads(row['details'] or '{}')
                except ValueError:
                    original = None
                details = walk(original, True) if isinstance(original, dict) else {}
                if (current != row['record_id'] or details != original or
                        maps[name][row['id']] != row['id']):
                    # Retain immutable source evidence separately from actionable local references.
                    details['archive_origin'] = (original.get('archive_origin') if isinstance(original, dict) else None) or {
                        'id': row['id'], 'record_id': row['record_id'], 'details': row['details']}
                    changes['details'] = json.dumps(details, ensure_ascii=False)
            elif name == 'financial_finding_state':
                prefix, sep, suffix = row['finding_key'].partition(':')
                target = {'scope':'expense','amount':'expense','category':'expense','recurring-increase':'expense',
                          'overdue':'trade_document','statement':'statement_import','bucket':'money_bucket',
                          'project-budget':'project_budget_line','budget':'budget','goal':'goal'}.get(prefix)
                if target and sep and suffix.isdigit():
                    changes['finding_key'] = prefix + ':' + str(translate(target, suffix))
                elif row['finding_key'] in duplicate_keys:
                    changes['finding_key'] = duplicate_keys[row['finding_key']]
            if changes:
                for column in t.c:
                    if column.onupdate is not None:
                        changes[column.name] = typed(column, row[column.name])
                conn.execute(t.update().where(t.c.id == maps[name][row['id']]).values(changes))


def stage(records):
    """Exercise insertion, types, uniqueness and foreign keys in a disposable database."""
    engine = sa.create_engine('sqlite://')
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql('PRAGMA foreign_keys=ON')
            db.metadata.create_all(conn)
            user = db.metadata.tables['user']
            conn.execute(user.insert().values(id=1, name='Preview', email='preview@invalid', password_hash=''))
            paths = {(name, row[field]): row[field] for name, field in FILES.items()
                     for row in records[name] if row[field]}
            replace(conn, 1, records, paths)
    finally:
        engine.dispose()
