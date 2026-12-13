"""Accounting controls shared by web, API, imports, and project writers."""
from datetime import datetime

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from .models import Expense, FinancialPeriod, TransactionClassification, TradeDocument, TradePayment, AuditLog, StatementMatch, StatementLine, StatementImport
from .models import EquityTransaction, CapitalAllocation, JournalEntry, ProjectItemPayment, DebtPayment, DebtorPayment, BankReconciliation
from .models import ProjectFundingFlow
from sqlalchemy import or_


class ClosedPeriodError(ValueError):
    pass


class LinkedFinancialRecordError(ValueError):
    pass


def assert_period_open(session, user_id, dates):
    for date in {value for value in dates if value is not None}:
        pending=session.info.get('finance_pending_closed')
        if pending is None:
            pending={(row.user_id,row.year,row.month) for row in list(session.new)+list(session.dirty) if isinstance(row,FinancialPeriod) and row.status=='closed'}
        pending_closed=(user_id,date.year,date.month) in pending
        cache=session.info.get('finance_period_check_cache')
        key=(user_id,date.year,date.month)
        closed=cache.get(key) if cache is not None and key in cache else session.execute(select(FinancialPeriod.id).where(
            FinancialPeriod.user_id == user_id,
            FinancialPeriod.year == date.year,
            FinancialPeriod.month == date.month,
            FinancialPeriod.status == 'closed',
        )).first()
        if cache is not None:
            cache[key]=closed
        if closed or pending_closed:
            raise ClosedPeriodError(f'{date:%B %Y} is closed. Reopen the period with a reason before changing its transactions.')


@event.listens_for(Session, 'before_flush')
def protect_closed_periods(session, flush_context, instances):
    session.info['finance_period_check_cache']={}
    session.info['finance_rule_cache']={}
    session.info['finance_fx_cache']={}
    session.info['finance_pending_closed']={(row.user_id,row.year,row.month) for row in list(session.new)+list(session.dirty) if isinstance(row,FinancialPeriod) and row.status=='closed'}
    from .automation_engine import apply_classification_rules
    for row in list(session.new):
        if isinstance(row,Expense):
            apply_classification_rules(session,row)
    for row in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(row, Expense):
            if row in session.dirty and not session.is_modified(row, include_collections=False):
                continue
            dates = [row.date or datetime.utcnow()]
            dates.extend(inspect(row).attrs.date.history.deleted)
            stored=None
            if row not in session.new:
                stored = session.connection().execute(select(Expense.__table__).where(Expense.id==row.id)).mappings().first()
                if stored:
                    dates.append(stored['date'])
                    if row in session.deleted:
                        from .finance import transaction_scope
                        stored=dict(stored)
                        stored['financial_scope']=transaction_scope(row)
                        allocated=session.connection().execute(select(CapitalAllocation.id).where(CapitalAllocation.expense_id==row.id)).first()
                        debt_payment=session.connection().execute(select(DebtPayment.id).where(DebtPayment.expense_id==row.id)).first()
                        stored['restore_allowed']=row.transaction_type in ('income','expense') and not row.creditor_id and not allocated and not debt_payment
                linked = session.connection().execute(select(TradePayment.id).where(TradePayment.expense_id==row.id)).first()
                if linked:
                    raise LinkedFinancialRecordError('This transaction is allocated to an invoice or bill. Its payment allocation must be reversed before changing it.')
                funding=session.connection().execute(select(ProjectFundingFlow.id).where(or_(ProjectFundingFlow.expense_id==row.id,ProjectFundingFlow.counter_expense_id==row.id))).first()
                if funding:
                    raise LinkedFinancialRecordError('Correct this linked funding movement with a reversal in the project funding ledger.')
                reconciled=session.connection().execute(select(StatementMatch.id).where(StatementMatch.expense_id==row.id)).first()
                if reconciled:
                    raise LinkedFinancialRecordError('Unmatch this transaction in Statement Review before editing or deleting it. Reconciled statements must be reopened first.')
            assert_period_open(session, row.user_id, dates)
            from .finance_currency import capture_transaction_rate
            capture_transaction_rate(session,row,stored)
            from .auditing import snapshot_transaction
            session.info.setdefault('finance_audit_queue',[]).append((row,'create' if row in session.new else ('delete' if row in session.deleted else 'update'),dict(stored) if row not in session.new and stored else None,snapshot_transaction(row)))
        elif isinstance(row, TransactionClassification):
            expense = row.expense or session.get(Expense, row.expense_id)
            if expense:
                assert_period_open(session, expense.user_id, [expense.date])
        elif isinstance(row,TradeDocument):
            assert_period_open(session,row.user_id,[datetime.combine(row.issue_date,datetime.min.time())])
        elif isinstance(row,AuditLog) and row not in session.new:
            raise LinkedFinancialRecordError('Financial audit history is append-only.')
        elif isinstance(row,ProjectFundingFlow) and row not in session.new:
            raise LinkedFinancialRecordError('Funding records are immutable. Record a reversal to correct a funding movement.')
        elif isinstance(row,(EquityTransaction,CapitalAllocation,JournalEntry,ProjectItemPayment,DebtPayment,DebtorPayment,BankReconciliation)):
            if row in session.dirty and not session.is_modified(row,include_collections=False):
                continue
            date_field='payment_date' if isinstance(row,ProjectItemPayment) else 'date'
            value=getattr(row,date_field,None)
            dates=[value or datetime.utcnow()]
            before=None
            if row not in session.new:
                if isinstance(row,(EquityTransaction,CapitalAllocation)):
                    link_column=ProjectFundingFlow.equity_transaction_id if isinstance(row,EquityTransaction) else ProjectFundingFlow.capital_allocation_id
                    if session.connection().execute(select(ProjectFundingFlow.id).where(link_column==row.id)).first():
                        raise LinkedFinancialRecordError('This record belongs to a project funding movement. Use its funding reversal workflow.')
                stored=session.connection().execute(select(row.__table__).where(row.__table__.c.id==row.id)).mappings().first()
                if stored:
                    before=dict(stored)
                    dates.append(stored.get(date_field))
            assert_period_open(session,row.user_id,dates)
            after={column.name:getattr(row,column.name) for column in row.__table__.columns}
            session.info.setdefault('finance_audit_queue',[]).append((row,'create' if row in session.new else ('delete' if row in session.deleted else 'update'),before,after))


@event.listens_for(Session,'after_flush_postexec')
def write_transaction_audits(session,flush_context):
    import json
    queue=session.info.pop('finance_audit_queue',[])
    session.info.pop('finance_period_check_cache',None)
    session.info.pop('finance_rule_cache',None)
    session.info.pop('finance_pending_closed',None)
    session.info.pop('finance_fx_cache',None)
    records=[]
    for row,action,before,after in queue:
        reason=session.info.get('finance_audit_reasons',{}).pop((row.__tablename__,row.id),None)
        if action=='create':
            if isinstance(row,Expense):
                from .auditing import snapshot_transaction
                after=snapshot_transaction(row)
            else:
                after={column.name:getattr(row,column.name) for column in row.__table__.columns}
        records.append(dict(user_id=row.user_id,action=action,table_name=row.__tablename__,record_id=row.id,
            details=json.dumps(dict(before=before,after=after,reason=reason),default=str,sort_keys=True),created_at=datetime.utcnow()))
    if records:
        session.connection().execute(AuditLog.__table__.insert(),records)


@event.listens_for(Session,'after_rollback')
@event.listens_for(Session,'after_commit')
def clear_audit_queue(session):
    session.info.pop('finance_audit_queue',None)
    session.info.pop('finance_audit_reasons',None)
    session.info.pop('finance_period_check_cache',None)
    session.info.pop('finance_rule_cache',None)
    session.info.pop('finance_pending_closed',None)
    session.info.pop('finance_fx_cache',None)
