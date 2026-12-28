"""Account archive acceptance tests. Optional integration URLs must name empty test databases."""
from io import BytesIO
from datetime import date, datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from flask import Blueprint, Flask, get_flashed_messages, jsonify
from flask_login import LoginManager
import sqlalchemy as sa

from app import db, account_archive as archive
from app.models import User
from app.routes_account_archive import portable


class AccountArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = self.make_app('source')
        self.target = self.make_app('target')
        self.seed(self.source, 1, 100, 'Exported')
        self.seed(self.target, 1, 500, 'Previous')
        self.seed(self.target, 2, 100, 'Other account')
        self.client = self.signed_in(self.target)
        self.raw = self.signed_in(self.source).post('/backup/account/download',
                        data={'csrf_token': 'test'}).data

    def make_app(self, name):
        path = Path(self.temp.name) / name
        path.mkdir()
        uri = os.environ.get('ACCOUNT_ARCHIVE_TEST_' + name.upper() + '_URL', 'sqlite:///' + str(path / 'test.db'))
        url = sa.engine.make_url(uri)
        if url.get_backend_name() != 'sqlite':
            self.assertTrue(url.database.startswith('fintracker_archive_test_'))
        app = Flask(__name__ + name, instance_path=str(path), static_folder=str(path / 'static'))
        app.config.update(SECRET_KEY='test', TESTING=True, SQLALCHEMY_DATABASE_URI=uri)
        db.init_app(app)
        login = LoginManager(app)
        login.user_loader(lambda uid: db.session.get(User, int(uid)))
        app.register_blueprint(portable)
        backup = Blueprint('backup', __name__)

        @backup.get('/backup')
        def backup_page():
            return jsonify(messages=get_flashed_messages(), restores=db.session.scalar(
                sa.select(sa.func.count()).select_from(db.metadata.tables['backup_history'])
                .where(db.metadata.tables['backup_history'].c.backup_type == 'restore')))

        app.register_blueprint(backup)
        with app.app_context():
            self.assertFalse(sa.inspect(db.engine).get_table_names())
            db.create_all()
            engine = db.engine

        def cleanup():
            with app.app_context():
                db.session.remove()
                db.drop_all()
                engine.dispose()
        self.addCleanup(cleanup)
        return app

    def seed(self, app, uid, key, name):
        def insert(table, **fields):
            conn.execute(db.metadata.tables[table].insert().values(**fields))
        with app.app_context(), db.engine.begin() as conn:
            insert('user', id=uid, name=name, email=f'{uid}@example.test', password_hash='test')
            insert('wallet', id=key, user_id=uid, name=name, balance=41)
            insert('category', id=key, user_id=uid, name='Food')
            folder = archive.root('expense')
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f'{key}.pdf').write_bytes(b'%PDF-sample-' + name.encode())
            insert('expense', id=key, user_id=uid, wallet_id=key, category_id=key,
                   amount=12.751234567, date=datetime(2026, 12, 1, 9, 0, 0, 123456),
                   description=name, receipt_path=f'receipts/{key}.pdf')
            insert('transaction_classification', id=key, user_id=uid, expense_id=key, scope='personal')
            insert('project', id=key, user_id=uid, name=name, wallet_id=key, funding_source='Wallet')
            insert('project_item', id=key, user_id=uid, project_id=key, item_name='Materials', cost=15)
            insert('project_item_payment', id=key, user_id=uid, project_item_id=key, amount=12.75)
            folder = archive.root('trade_document')
            folder.mkdir(parents=True, exist_ok=True)
            document = b'%PDF-invoice-' + name.encode()
            (folder / f'{key}.pdf').write_bytes(document)
            insert('trade_document', id=key, user_id=uid, project_id=key, number='INV1', kind='invoice',
                   counterparty=name, currency='GHS', issue_date=date(2026, 12, 1), due_date=date(2026, 12, 31), status='issued',
                   attachment_name='invoice.pdf', attachment_path=f'{key}.pdf', attachment_sha256=archive.digest(document))
            insert('trade_line', id=key, document_id=key, description='Materials', quantity=1, unit_price=12.75)
            insert('audit_log', id=key, user_id=uid, action='classify', table_name='expense',
                   record_id=key, details=json.dumps({'after': {'wallet_id': key}}))

    def signed_in(self, app):
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = '1'
            session['finance_csrf'] = 'test'
        return client

    def post(self, endpoint, raw=None):
        form = {'csrf_token': 'test'}
        if raw is not None:
            form['file'] = (BytesIO(raw), 'backup.zip')
        return self.client.post('/backup/account/' + endpoint, data=form)

    def test_replace_and_rollback(self):
        result = self.post('preview', self.raw)
        self.assertEqual(result.status_code, 200, result.data[:300])
        self.assertEqual(result.json['after']['expense'], 1)
        self.assertEqual(self.post('replace', self.raw).status_code, 400)
        rollback = self.post('rollback-copy')
        self.assertEqual(rollback.mimetype, 'application/zip', rollback.data[:300])
        result = self.post('replace', self.raw)
        self.assertEqual(result.status_code, 200, result.data[:300])
        with self.target.app_context(), db.engine.connect() as conn:
            def row(name, uid):
                t = db.metadata.tables[name]
                return conn.execute(sa.select(t).where(t.c.user_id == uid)).mappings().one()
            txn = row('expense', 1)
            self.assertEqual(txn['amount'], 12.751234567)
            self.assertEqual(txn['date'].microsecond, 123456)
            self.assertEqual(txn['description'], 'Exported')
            self.assertNotEqual(txn['id'], 100)
            self.assertEqual(row('wallet', 1)['id'], txn['wallet_id'])
            self.assertEqual(row('transaction_classification', 1)['expense_id'], txn['id'])
            self.assertEqual(row('project_item', 1)['project_id'], row('project', 1)['id'])
            self.assertEqual(row('project_item_payment', 1)['project_item_id'], row('project_item', 1)['id'])
            document = row('trade_document', 1)
            line = db.metadata.tables['trade_line']
            self.assertEqual(conn.scalar(sa.select(line.c.description).where(line.c.document_id == document['id'])), 'Materials')
            self.assertEqual((archive.root('trade_document') / document['attachment_path']).read_bytes(), b'%PDF-invoice-Exported')
            audit = row('audit_log', 1)
            self.assertEqual(audit['record_id'], txn['id'])
            self.assertEqual(json.loads(audit['details'])['archive_origin']['record_id'], 100)
            self.assertEqual((Path(self.target.static_folder) / txn['receipt_path']).read_bytes(), b'%PDF-sample-Exported')
            self.assertEqual(row('expense', 2)['id'], 100)
            self.assertEqual(row('expense', 2)['description'], 'Other account')
        self.assertEqual(self.post('preview', rollback.data).status_code, 200)
        self.assertEqual(self.post('rollback-copy').status_code, 200)
        self.assertEqual(self.post('replace', rollback.data).status_code, 200)
        with self.target.app_context(), db.engine.connect() as conn:
            t = db.metadata.tables['expense']
            self.assertEqual(conn.scalar(sa.select(t.c.description).where(t.c.user_id == 1)), 'Previous')

    def test_broken_links_and_stale_preview(self):
        manifest, records, files = archive.unpack(self.raw)
        records['transaction_classification'][0]['expense_id'] = 999
        broken = archive.pack(archive.encode(records), files, manifest['source_user'])
        response = self.post('preview', broken)
        self.assertEqual(response.status_code, 400)
        self.assertIn('missing expense #999', response.json['error'])
        self.assertEqual(self.post('replace', broken).status_code, 400)
        self.assertEqual(self.post('preview', self.raw).status_code, 200)
        self.assertEqual(self.post('rollback-copy').status_code, 200)
        with self.target.app_context(), db.engine.begin() as conn:
            t = db.metadata.tables['expense']
            conn.execute(t.update().where(t.c.user_id == 1).values(description='Later edit'))
        self.assertEqual(self.post('replace', self.raw).status_code, 400)
        with self.target.app_context(), db.engine.connect() as conn:
            self.assertEqual(conn.scalar(sa.select(t.c.description).where(t.c.user_id == 1)), 'Later edit')

    def test_damaged_attachment(self):
        out = BytesIO()
        with ZipFile(BytesIO(self.raw)) as original, ZipFile(out, 'w') as modified:
            for name in original.namelist():
                modified.writestr(name, b'changed' if name.startswith('files/') else original.read(name))
        response = self.post('preview', out.getvalue())
        self.assertEqual(response.status_code, 400)
        self.assertIn('Attachment checksum mismatch', response.json['error'])

    def test_browser_form_download_and_refresh(self):
        form = {'csrf_token': 'test', 'return_to': 'backup'}
        def replace():
            return self.client.post('/backup/account/replace', data={
                **form, 'file': (BytesIO(self.raw), 'selected.zip')})
        blocked = replace()
        self.assertEqual(blocked.status_code, 303)
        self.assertIn('Preview', self.client.get(blocked.location).json['messages'][0])
        preview = self.post('preview', self.raw)
        self.assertEqual(preview.status_code, 200)
        form['restore_proof'] = preview.json['preview_proof']
        with self.client.session_transaction() as state:
            state.pop('account_restore')
        # A preview alone cannot authorize replacement, even with a valid signature.
        refused = replace()
        self.assertEqual(self.client.get(refused.location).json['restores'], 0)
        download = self.client.post('/backup/account/rollback-copy', data={
            'csrf_token': 'test', 'restore_proof': form['restore_proof'], 'delivery': 'inline'})
        self.assertEqual(download.mimetype, 'application/zip')
        self.assertNotIn('Content-Disposition', download.headers)
        with ZipFile(BytesIO(download.data)) as rollback:
            self.assertIsNone(rollback.testzip())
            self.assertIn('records.json', rollback.namelist())
        form['restore_proof'] = download.headers['X-Restore-Proof']
        with self.client.session_transaction() as state:
            state.pop('account_restore')
        success = replace()
        self.assertEqual(success.status_code, 303)
        refreshed = self.client.get(success.location).json
        self.assertEqual(refreshed['restores'], 1)
        self.assertIn('Account replaced successfully', refreshed['messages'][0])

    def test_failure_after_insert_rolls_back_rows_and_files(self):
        self.assertEqual(self.post('preview', self.raw).status_code, 200)
        self.assertEqual(self.post('rollback-copy').status_code, 200)
        with self.target.app_context():
            before = set(archive.root('expense').iterdir()) | set(archive.root('trade_document').iterdir())
        with patch('app.account_archive.remap_embedded', side_effect=ValueError('Late validation failure')):
            self.assertEqual(self.post('replace', self.raw).status_code, 400)
        with self.target.app_context(), db.engine.connect() as conn:
            self.assertEqual(set(archive.root('expense').iterdir()) | set(archive.root('trade_document').iterdir()), before)
            t = db.metadata.tables['expense']
            self.assertEqual(conn.scalar(sa.select(t.c.description).where(t.c.user_id == 1)), 'Previous')


if __name__ == '__main__':
    unittest.main()
