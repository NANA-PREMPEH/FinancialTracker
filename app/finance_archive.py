"""Evidence archives and safeguards for the legacy JSON restore format.

Financial evidence has linked IDs and immutable audit history. The legacy
natural-key JSON importer cannot reconstruct that graph; full recovery uses
the consistent SQL backup plus private document archive.
"""
from datetime import date,datetime
from decimal import Decimal
from . import db
from .models import Expense,TradeDocument,TradeLine,StatementImport,StatementLine,StatementMatch

TABLES=('financial_period','transaction_classification','money_bucket','bucket_movement','planning_preference','trade_document','trade_payment','statement_import','financial_finding_state','saved_financial_report','project_budget_line','wallet_valuation','project_funding_flow','audit_log')


def financial_archive(user_id):
    from sqlalchemy import select
    records={}
    for name in TABLES:
        table=db.metadata.tables[name]
        records[name]=[dict(row) for row in db.session.execute(select(table).where(table.c.user_id==user_id)).mappings()]
    documents=db.session.query(TradeDocument.id).filter_by(user_id=user_id)
    statements=db.session.query(StatementImport.id).filter_by(user_id=user_id)
    lines=db.session.query(StatementLine.id).filter(StatementLine.statement_id.in_(statements))
    for model,condition in ((TradeLine,TradeLine.document_id.in_(documents)),(StatementLine,StatementLine.statement_id.in_(statements)),(StatementMatch,StatementMatch.line_id.in_(lines))):
        table=model.__table__
        records[table.name]=[dict(row) for row in db.session.execute(select(table).where(condition)).mappings()]
    records['transaction_evidence']=[dict(id=row.id,project_id=row.project_id,creditor_id=row.creditor_id,reporting_rate=row.reporting_rate,wallet_exchange_rate=row.wallet_exchange_rate,rate_date=row.rate_date,rate_source=row.rate_source) for row in Expense.query.filter_by(user_id=user_id)]
    def scalar(value):
        return value.isoformat() if isinstance(value,(date,datetime)) else str(value) if isinstance(value,Decimal) else value
    return {name:[{key:scalar(value) for key,value in row.items()} for row in rows] for name,rows in records.items()}


def assert_legacy_restore_safe(user_id,data):
    from sqlalchemy import select
    evidence = data.get('financial_evidence', {})
    # A plain transaction also has an evidence row containing just its old ID.
    linked = any(rows for key, rows in evidence.items() if key != 'transaction_evidence')
    if linked or any(any(value is not None for key, value in row.items() if key != 'id')
                     for row in evidence.get('transaction_evidence', [])):
        sections = [f'{len(rows)} {key.replace("_", " ")} records'
                    for key, rows in evidence.items() if rows and key != 'transaction_evidence']
        detail = ', '.join(sections) or 'linked transaction records'
        raise ValueError(
            f'This account export contains {detail}. Account exports omit original IDs '
            'needed to reconnect these records. Full recovery requires a server database '
            'backup from the intended restore date and its accompanying files.'
        )
    for name in TABLES:
        table=db.metadata.tables[name]
        if db.session.execute(select(table.c.id).where(table.c.user_id==user_id).limit(1)).first():
            raise ValueError('This account has advanced financial records. Use full database recovery to preserve its audit, allocations, payments, and reconciliations.')
    if Expense.query.filter(Expense.user_id==user_id,db.or_(Expense.reporting_rate.isnot(None),Expense.project_id.isnot(None))).first():
        raise ValueError('This account has classified or currency-valued transactions. Use full database recovery to preserve their evidence.')


def delete_financial_extensions(user_id):
    """Only for explicit whole-account erasure, inside its DB transaction."""
    from sqlalchemy import select
    documents=db.session.query(TradeDocument.id).filter_by(user_id=user_id)
    statements=db.session.query(StatementImport.id).filter_by(user_id=user_id)
    lines=db.session.query(StatementLine.id).filter(StatementLine.statement_id.in_(statements))
    for model,condition in ((StatementMatch,StatementMatch.line_id.in_(lines)),(StatementLine,StatementLine.statement_id.in_(statements)),(TradeLine,TradeLine.document_id.in_(documents))):
        db.session.execute(model.__table__.delete().where(condition))
    funding=db.metadata.tables['project_funding_flow']
    db.session.execute(funding.delete().where(funding.c.user_id==user_id,funding.c.reversal_of.isnot(None)))
    for name in ('project_funding_flow','trade_payment','trade_document','statement_import','bucket_movement','money_bucket','planning_preference','financial_period','transaction_classification','financial_finding_state','saved_financial_report','project_budget_line','wallet_valuation'):
        table=db.metadata.tables[name]
        db.session.execute(table.delete().where(table.c.user_id==user_id))
