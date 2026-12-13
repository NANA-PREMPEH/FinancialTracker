"""Read-only reporting over owned wallets and explicitly accepted wallet shares."""
from sqlalchemy import or_
from sqlalchemy.orm import joinedload
from .finance import normalize_scope,operating_type,reporting_amount,transaction_scope
from .models import Expense,Wallet,WalletShare
from .utils import get_exchange_rate


def household_report(user_id,scope='personal',start=None,end=None):
    scope=normalize_scope(scope)
    shared=WalletShare.query.filter_by(shared_with_id=user_id,accepted=True).filter(WalletShare.permission.in_(('view','contribute','manage'))).with_entities(WalletShare.wallet_id)
    wallets=Wallet.query.filter(or_(Wallet.user_id==user_id,Wallet.id.in_(shared))).all()
    ids=[wallet.id for wallet in wallets]
    query=Expense.query.options(joinedload(Expense.wallet),joinedload(Expense.category),joinedload(Expense.scope_decision)).filter(Expense.wallet_id.in_(ids))
    if start:
        query=query.filter(Expense.date>=start)
    if end:
        query=query.filter(Expense.date<end)
    rates={}
    income=expenses=0.
    unclassified=0
    rows=[]
    for row in query.order_by(Expense.date.desc(),Expense.id.desc()):
        row_scope=transaction_scope(row)
        unclassified+=row_scope=='unclassified'
        if (scope=='combined' and row_scope=='unclassified') or (scope!='combined' and scope!=row_scope):
            continue
        kind=operating_type(row)
        if kind=='excluded':
            continue
        amount=reporting_amount(row,rates=rates)
        if kind=='income':
            income+=amount
        else:
            expenses+=amount
        rows.append(dict(date=row.date.isoformat(),wallet=row.wallet.name,description=row.description,category=row.category.name,
            scope=row_scope,kind=kind,amount=amount,shared=row.wallet.user_id!=user_id))
    balances=[]
    for wallet in wallets:
        currency=wallet.currency or 'GHS'
        key=(currency,'GHS')
        if key not in rates:
            rates[key]=1 if currency=='GHS' else get_exchange_rate(currency,'GHS')
        balances.append(dict(name=wallet.name,currency=currency,balance=float(wallet.balance),reporting_balance=float(wallet.balance)*rates[key],shared=wallet.user_id!=user_id))
    return dict(scope=scope,currency='GHS',income=income,expenses=expenses,result=income-expenses,wallets=balances,
        total_wallet_balance=sum(row['reporting_balance'] for row in balances),transactions=rows,unclassified=unclassified)
