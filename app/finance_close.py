"""Evidence used by the guided monthly close workflow."""
from datetime import datetime
from dateutil.relativedelta import relativedelta
from .finance import scoped_transactions,summarize
from .models import AuditLog,BankReconciliation,Expense,FinancialPeriod,TradeDocument,Wallet


def close_preview(user_id,month):
    start=datetime.strptime(month,'%Y-%m')
    end=start+relativedelta(months=1)
    rows=Expense.query.filter(Expense.user_id==user_id,Expense.date>=start,Expense.date<end).all()
    active_wallet_ids={row.wallet_id for row in rows}
    wallets=Wallet.query.filter(Wallet.user_id==user_id,Wallet.id.in_(active_wallet_ids)).all()
    checks=[]
    for wallet in wallets:
        reconciliation=BankReconciliation.query.filter(BankReconciliation.user_id==user_id,BankReconciliation.wallet_id==wallet.id,
            BankReconciliation.status=='reconciled',BankReconciliation.date>=end-relativedelta(days=1),BankReconciliation.date<end).order_by(BankReconciliation.date.desc()).first()
        checks.append(dict(id=wallet.id,name=wallet.name,reconciled=bool(reconciliation),date=reconciliation.date.isoformat() if reconciliation else None))
    unclassified=scoped_transactions(user_id,'unclassified',start,end).count()
    documents=TradeDocument.query.filter(TradeDocument.user_id==user_id,TradeDocument.status=='issued',TradeDocument.issue_date<end.date()).all()
    outstanding=[dict(id=d.id,number=d.number,kind=d.kind,counterparty=d.counterparty,currency=d.currency,amount=float(d.outstanding)) for d in documents if d.outstanding>0]
    period=FinancialPeriod.query.filter_by(user_id=user_id,year=start.year,month=start.month).first()
    return dict(month=month,unclassified=unclassified,wallets=checks,outstanding=outstanding,
        can_close=end<=datetime.utcnow() and unclassified==0 and all(w['reconciled'] for w in checks),status=period.status if period else 'open',
        personal=summarize(user_id,'personal',start,end).as_dict(),projects=summarize(user_id,'projects',start,end).as_dict(),
        report_note='Outstanding document amounts are current balances; the cash totals use the selected transaction month.')
