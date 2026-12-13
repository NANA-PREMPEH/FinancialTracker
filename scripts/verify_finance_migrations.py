"""Restore a SQL backup into an isolated MySQL database and verify migrations.

Creates a uniquely named local staging database and leaves it available for
inspection. Never drops or changes the source database. Usage:
  python scripts/verify_finance_migrations.py instance/backups/backup.sql.gz
"""
from pathlib import Path
import gzip
import hashlib
import json
import re
import sys
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from flask_migrate import upgrade,downgrade
from sqlalchemy import MetaData,inspect,select,text
import pymysql
from pymysql.constants import CLIENT
from app import create_app,db
from app.config import TestingConfig


def fingerprint(engine,tables):
    result={}
    with engine.connect() as connection:
        for table in tables:
            query=select(table).order_by(*table.primary_key.columns)
            digest=hashlib.sha256()
            count=0
            for row in connection.execute(query):
                digest.update(json.dumps(tuple(row),default=str,ensure_ascii=False).encode('utf-8'))
                count+=1
            result[table.name]=(count,digest.hexdigest())
    return result


def main(path):
    source=create_app()
    with source.app_context():
        if db.engine.dialect.name!='mysql':
            raise RuntimeError('This staging verification command requires MySQL.')
        folder=(Path(source.instance_path)/'backups').resolve()
        path=Path(path).resolve()
        if path.parent!=folder or not path.name.endswith('.sql.gz'):
            raise ValueError('Choose an existing SQL backup directly inside instance/backups.')
        staging_name='fintracker_finance_stage_'+uuid.uuid4().hex[:12]
        if not re.fullmatch(r'fintracker_finance_stage_[0-9a-f]{12}',staging_name):
            raise RuntimeError('Invalid staging target.')
        url=db.engine.url
        with db.engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
            connection.execute(text('CREATE DATABASE `'+staging_name+'` CHARACTER SET utf8mb4'))
        target_url=url.set(database=staging_name)
        options=target_url.translate_connect_args(username='user')
        options.update(charset='utf8mb4',client_flag=CLIENT.MULTI_STATEMENTS)
        connection=pymysql.connect(**options)
        try:
            script=gzip.open(path,'rt',encoding='utf-8').read()
            with connection.cursor() as cursor:
                cursor.execute(script)
                while cursor.nextset():
                    pass
            connection.commit()
        finally:
            connection.close()
    class StagingConfig(TestingConfig):
        SQLALCHEMY_DATABASE_URI=target_url.render_as_string(hide_password=False)
    app=create_app(StagingConfig)
    with app.app_context():
        metadata=MetaData()
        metadata.reflect(bind=db.engine)
        tables=[table for table in metadata.tables.values() if table.name!='alembic_version']
        baseline=db.session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
        db.session.remove()
        before=fingerprint(db.engine,tables)
        upgrade()
        after=fingerprint(db.engine,tables)
        if before!=after:
            raise RuntimeError('Legacy data changed during upgrade; inspect staging database '+staging_name)
        downgrade(revision=baseline)
        if before!=fingerprint(db.engine,tables):
            raise RuntimeError('Legacy data changed during rollback; inspect staging database '+staging_name)
        upgrade()
        if before!=fingerprint(db.engine,tables):
            raise RuntimeError('Legacy data changed during repeated upgrade; inspect staging database '+staging_name)
        head=db.session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
        print('Staging database:',staging_name)
        print('Verified baseline:',baseline,'->',head,'->',baseline,'->',head)
        print('Preserved legacy tables:',len(tables),'; rows:',sum(row[0] for row in before.values()))
        print('Source database untouched. Staging retained for inspection.')


if __name__=='__main__':
    if len(sys.argv)!=2:
        raise SystemExit('Pass a backup SQL gzip path.')
    main(sys.argv[1])
