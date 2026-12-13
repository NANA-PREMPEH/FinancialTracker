"""Create a consistent local SQL backup before schema migration.

Run with the application's dependencies and DATABASE_URL environment loaded.
The dump contains sensitive financial data; keep it in ignored instance/backups.
Restore into a separate empty MySQL database using the mysql client first.
"""
import gzip
import hashlib
import sys
from zipfile import ZipFile, ZIP_DEFLATED
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / '.env')
from app import create_app, db


def backup():
    app = create_app()
    with app.app_context():
        if db.engine.dialect.name != 'mysql':
            raise RuntimeError('This backup command is only for MySQL.')
        folder = Path(app.instance_path) / 'backups'
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ('before_financial_controls_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.sql.gz')
        connection = db.engine.raw_connection()
        counts = {}
        try:
            cursor = connection.cursor()
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            cursor.execute('START TRANSACTION WITH CONSISTENT SNAPSHOT')
            cursor.execute('SHOW FULL TABLES WHERE Table_type = %s', ('BASE TABLE',))
            tables = [row[0] for row in cursor.fetchall()]
            with gzip.open(path, 'xt', encoding='utf-8') as out:
                out.write('SET NAMES utf8mb4;\nSET FOREIGN_KEY_CHECKS=0;\n')
                for table in tables:
                    quoted = '`' + table.replace('`', '``') + '`'
                    cursor.execute('SHOW CREATE TABLE ' + quoted)
                    out.write(cursor.fetchone()[1] + ';\n')
                    cursor.execute('SELECT * FROM ' + quoted)
                    columns = ','.join('`' + c[0].replace('`', '``') + '`' for c in cursor.description)
                    count = 0
                    while True:
                        batch = cursor.fetchmany(500)
                        if not batch:
                            break
                        for row in batch:
                            values = ','.join(connection.literal(value) for value in row)
                            out.write(f'INSERT INTO {quoted} ({columns}) VALUES ({values});\n')
                            count += 1
                    counts[table] = count
                out.write('SET FOREIGN_KEY_CHECKS=1;\n')
            connection.rollback()
        finally:
            connection.close()
        with gzip.open(path, 'rt', encoding='utf-8') as check:
            assert check.read().endswith('SET FOREIGN_KEY_CHECKS=1;\n')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        print(f'Backup: {path}')
        print(f'Tables: {len(counts)}; rows: {sum(counts.values())}; SHA256: {digest}')
        assets=path.with_suffix('').with_suffix('.assets.zip')
        roots=[Path(app.instance_path)/'financial_documents',Path(app.root_path)/'static'/'uploads']
        with ZipFile(assets,'x',compression=ZIP_DEFLATED) as archive:
            for root in roots:
                if root.is_dir():
                    for entry in root.rglob('*'):
                        if entry.is_file() and not entry.is_symlink():
                            archive.write(entry,root.name+'/'+entry.relative_to(root).as_posix())
        print(f'Private documents and uploads: {assets}; SHA256: {hashlib.sha256(assets.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    backup()
