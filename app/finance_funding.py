"""Project ownership/funding movements with linked equity and debt records."""
from datetime import datetime
from decimal import Decimal
from . import db
from .auditing import record_audit
from .finance import reporting_amount,summarize
from .finance_planning import money
from .financial_controls import assert_period_open
from .models import (CapitalAllocation,Category,Creditor,DebtPayment,EquityCapital,EquityTransaction,ExchangeRate,Expense,
    Project,ProjectFundingFlow,TransactionClassification,Wallet)
from .utils import apply_transaction_to_wallet,get_exchange_rate

FUNDING_KINDS=('owner_contribution','partner_contribution','project_loan','owner_withdrawal','project_reimbursement','profit_distribution','loan_repayment')
INFLOWS=('owner_contribution','partner_contribution','project_loan')


def quote(source,target):
    if source==target:
        return Decimal(1)
    direct=ExchangeRate.query.filter_by(from_currency=source,to_currency=target).order_by(ExchangeRate.date.desc()).first()
    if direct and direct.rate>0:
        return Decimal(str(direct.rate))
    inverse=ExchangeRate.query.filter_by(from_currency=target,to_currency=source).order_by(ExchangeRate.date.desc()).first()
    if inverse and inverse.rate>0:
        return 1/Decimal(str(inverse.rate))
    value=get_exchange_rate(source,target)
    verified=ExchangeRate.query.filter_by(from_currency=source,to_currency=target).first()
    if not verified or value<=0:
        raise ValueError(f'Add a verified {source}/{target} exchange rate first.')
    return Decimal(str(value))


def funding_balance(user_id,project_id,wallet_id=None):
    cash=summarize(user_id,'projects',project_id=project_id)
    balances={}
    for rows,sign in ((cash.income_transactions,1),(cash.expense_transactions,-1)):
        for row in rows:
            if wallet_id is None or row.wallet_id==wallet_id:
                balances[row.wallet_id]=balances.get(row.wallet_id,0)+sign*float(row.amount)
    flows=ProjectFundingFlow.query.filter_by(user_id=user_id,project_id=project_id)
    if wallet_id is not None:
        flows=flows.filter_by(wallet_id=wallet_id)
    for flow in flows:
        balances[flow.wallet_id]=balances.get(flow.wallet_id,0)+float(flow.amount)*(1 if flow.is_inflow else -1)
    return sum(units*float(quote(db.session.get(Wallet,key).currency,'GHS')) for key,units in balances.items())


def record_funding(user_id,data):
    project=Project.query.filter_by(id=int(data.get('project_id',0)),user_id=user_id).first_or_404()
    wallet=Wallet.query.filter_by(id=int(data.get('wallet_id',0)),user_id=user_id).with_for_update().populate_existing().first_or_404()
    kind,mode=data.get('kind'),data.get('mode')
    if kind not in FUNDING_KINDS or mode not in ('ownership','transfer','external'):
        raise ValueError('Choose a funding kind and movement mode.')
    if kind in ('project_loan','loan_repayment') and mode!='external':
        raise ValueError('External project loans and repayments must use an actual external receipt/payment.')
    amount=money(data.get('amount'))
    reference=str(data.get('reference_key',''))
    if not reference or len(reference)>64:
        raise ValueError('A funding reference is required.')
    previous=ProjectFundingFlow.query.filter_by(user_id=user_id,reference_key=reference).with_for_update().first()
    if previous:
        if previous.project_id!=project.id or previous.wallet_id!=wallet.id or previous.amount!=amount:
            raise ValueError('This funding reference was already used for a different entry.')
        return previous
    description=str(data.get('description','')).strip()
    counterparty=str(data.get('counterparty','')).strip()
    if amount<=0 or not description or len(description)>300 or len(counterparty)>150:
        raise ValueError('A positive amount and description up to 300 characters are required.')
    if kind in ('partner_contribution','project_loan') and not counterparty:
        raise ValueError('Provide the partner or lender name.')
    day=datetime.strptime(data.get('date',''),'%Y-%m-%d')
    assert_period_open(db.session,user_id,[day])
    rate=quote(wallet.currency,'GHS')
    base=money(amount*rate)
    incoming=kind in INFLOWS
    if not incoming and float(base)>max(funding_balance(user_id,project.id,wallet.id),0)+.005:
        raise ValueError('The project does not have sufficient recorded funds in this wallet.')
    counter=None
    if mode=='transfer':
        counter=Wallet.query.filter_by(id=int(data.get('counter_wallet_id',0)),user_id=user_id).with_for_update().populate_existing().first_or_404()
        if counter.id==wallet.id:
            raise ValueError('Use ownership mode when money stays in the same wallet.')
        converted=money(amount*quote(wallet.currency,counter.currency))
        if incoming and converted>money(counter.balance):
            raise ValueError('The source wallet has insufficient funds.')
        if incoming:
            from .finance_planning import cash_plan
            available=next(row['unallocated'] for row in cash_plan(user_id)['all_wallets'] if row['id']==counter.id)
            if float(base)>available+.005:
                raise ValueError('The source wallet’s money is already reserved or project-owned.')
    if not incoming and mode!='ownership' and amount>money(wallet.balance):
        raise ValueError('The project wallet has insufficient cash.')
    if mode=='ownership':
        if kind in ('project_loan','loan_repayment'):
            raise ValueError('External project loans and repayments require an actual external receipt/payment or wallet transfer.')
        from .finance_planning import cash_plan
        available=next(row['unallocated'] for row in cash_plan(user_id)['all_wallets'] if row['id']==wallet.id)
        if incoming and float(base)>available+.005:
            raise ValueError('You cannot assign more project ownership than the wallet’s unallocated balance.')
        tx_type='ownership_in' if incoming else 'ownership_out'
    elif mode=='transfer':
        tx_type='transfer_in' if incoming else 'transfer_out'
    else:
        tx_type=('liability' if kind=='project_loan' else 'capital_in') if incoming else 'capital_out'
    category=Category.query.filter_by(user_id=user_id,name='Project Funding').first()
    if not category:
        category=Category(user_id=user_id,name='Project Funding',icon='landmark')
        db.session.add(category)
        db.session.flush()
    expense=Expense(user_id=user_id,project_id=project.id,wallet_id=wallet.id,category_id=category.id,amount=float(amount),original_amount=float(amount),original_currency=wallet.currency,
        transaction_type=tx_type,date=day,description=description[:200],tags='project_funding,'+kind)
    expense._classification_rules_applied=True
    db.session.add(expense)
    apply_transaction_to_wallet(wallet,tx_type,amount)
    counterpart=None
    if counter:
        counterpart=Expense(user_id=user_id,wallet_id=counter.id,category_id=category.id,amount=float(converted),original_amount=float(amount),original_currency=wallet.currency,
            transaction_type='transfer_out' if incoming else 'transfer_in',date=day,description=('Project funding: '+description)[:200],tags='project_funding,transfer')
        counterpart.scope_decision=TransactionClassification(user_id=user_id,scope='personal')
        counterpart._classification_rules_applied=True
        db.session.add(counterpart)
        apply_transaction_to_wallet(counter,counterpart.transaction_type,converted)
    db.session.flush()
    flow=ProjectFundingFlow(user_id=user_id,project_id=project.id,wallet_id=wallet.id,counter_wallet_id=counter.id if counter else None,
        kind=kind,mode=mode,amount=amount,currency=wallet.currency,reporting_rate=rate,date=day,counterparty=counterparty or None,description=description,
        expense_id=expense.id,counter_expense_id=counterpart.id if counterpart else None,reference_key=reference)
    if kind=='project_loan':
        creditor=Creditor(user_id=user_id,name=counterparty,amount=float(amount),original_amount=float(amount),currency=wallet.currency,debt_type='Project Loan',description=f'Funding for {project.name}',status='active')
        db.session.add(creditor)
        db.session.flush()
        flow.creditor_id=creditor.id
        expense.creditor_id=creditor.id
    elif kind=='loan_repayment':
        creditor=Creditor.query.filter_by(id=int(data.get('creditor_id',0)),user_id=user_id).with_for_update().first_or_404()
        source=ProjectFundingFlow.query.filter_by(user_id=user_id,project_id=project.id,kind='project_loan',creditor_id=creditor.id).first()
        native=money(amount*quote(wallet.currency,creditor.currency))
        if not source or float(native)>creditor.amount+.005:
            raise ValueError('Choose a project loan and repay no more than its outstanding principal.')
        creditor.amount-=float(native)
        creditor.status='paid_off' if creditor.amount<=.005 else 'active'
        flow.creditor_id=creditor.id
        flow.counterparty=creditor.name
        expense.creditor_id=creditor.id
        db.session.add(DebtPayment(user_id=user_id,creditor_id=creditor.id,expense_id=expense.id,amount=float(native),date=day,notes=description))
    elif kind in ('owner_contribution','partner_contribution','owner_withdrawal','profit_distribution') and project.category_id:
        equity=EquityCapital.query.filter_by(user_id=user_id,category_id=project.category_id).first()
        if not equity:
            equity=EquityCapital(user_id=user_id,category_id=project.category_id)
            db.session.add(equity)
            db.session.flush()
        movement=EquityTransaction(user_id=user_id,equity_capital_id=equity.id,transaction_type='injection' if kind=='owner_contribution' else ('partner_contribution' if kind=='partner_contribution' else ('distribution' if kind=='profit_distribution' else 'drawing')),
            amount=float(base),date=day,wallet_id=wallet.id,description=description,partner_name=counterparty or None,affects_wallet=False)
        db.session.add(movement)
        db.session.flush()
        from .routes_equity import _record_journal_entry
        _record_journal_entry(movement,project.category.name,user_id=user_id)
        flow.equity_transaction_id=movement.id
        if incoming:
            allocation=CapitalAllocation(user_id=user_id,equity_capital_id=equity.id,project_id=project.id,equity_transaction_id=movement.id,allocation_type='project_funding',funding_source='capital',amount=float(base),date=day,description=description)
            db.session.add(allocation)
            db.session.flush()
            flow.capital_allocation_id=allocation.id
        elif kind=='owner_withdrawal':
            allocated=sum(a.amount for a in CapitalAllocation.query.filter_by(user_id=user_id,project_id=project.id,equity_capital_id=equity.id,funding_source='capital'))
            release=min(max(allocated,0),float(base))
            if release:
                allocation=CapitalAllocation(user_id=user_id,equity_capital_id=equity.id,project_id=project.id,equity_transaction_id=movement.id,
                    allocation_type='project_funding',funding_source='capital',amount=-release,date=day,description='Release capital: '+description[:270])
                db.session.add(allocation)
                db.session.flush()
                flow.capital_allocation_id=allocation.id
    db.session.add(flow)
    db.session.flush()
    record_audit(user_id,'fund','project_funding_flow',flow.id,after={'kind':kind,'mode':mode,'amount':str(amount),'currency':wallet.currency,'expense_id':expense.id})
    return flow


def reverse_funding(user_id,flow_id,day,reason):
    original=ProjectFundingFlow.query.filter_by(id=flow_id,user_id=user_id).with_for_update().first_or_404()
    previous=ProjectFundingFlow.query.filter_by(user_id=user_id,reversal_of=original.id).with_for_update().first()
    if previous:
        return previous
    if original.reversal_of or not reason.strip():
        raise ValueError('Choose an original movement and provide a reversal reason.')
    when=datetime.strptime(day,'%Y-%m-%d')
    if when<original.date:
        raise ValueError('Reversal date cannot precede the original movement.')
    assert_period_open(db.session,user_id,[when])
    wallet=Wallet.query.filter_by(id=original.wallet_id,user_id=user_id).with_for_update().populate_existing().one()
    if original.is_inflow and funding_balance(user_id,original.project_id,wallet.id)+.005<float(original.amount*quote(original.currency,'GHS')):
        raise ValueError('Resolve subsequent project spending or withdrawals before reversing this funding.')
    sources=[original.expense]
    if original.counter_expense_id:
        sources.append(db.session.get(Expense,original.counter_expense_id))
    reversals=[]
    for source in sources:
        source_wallet=Wallet.query.filter_by(id=source.wallet_id,user_id=user_id).with_for_update().populate_existing().one()
        from .utils import wallet_balance_delta
        delta=wallet_balance_delta(source.transaction_type,-source.amount)
        if delta<0 and source_wallet.balance<abs(delta):
            raise ValueError('A wallet has insufficient cash to reverse the original movement.')
        row=Expense(user_id=user_id,project_id=source.project_id,wallet_id=source.wallet_id,category_id=source.category_id,amount=-source.amount,
            original_amount=-source.original_amount if source.original_amount is not None else None,original_currency=source.original_currency,
            transaction_type=source.transaction_type,date=when,description=f'Reversal funding #{original.id}: {reason}'[:200],tags=source.tags,
            reporting_rate=source.reporting_rate,wallet_exchange_rate=source.wallet_exchange_rate,rate_date=source.rate_date,rate_source='reversal')
        row._classification_rules_applied=True
        if row.project_id is None:
            row.scope_decision=TransactionClassification(user_id=user_id,scope='personal')
        db.session.add(row)
        apply_transaction_to_wallet(source_wallet,row.transaction_type,row.amount)
        reversals.append(row)
    db.session.flush()
    flow=ProjectFundingFlow(user_id=user_id,project_id=original.project_id,wallet_id=wallet.id,counter_wallet_id=original.counter_wallet_id,
        kind=original.kind,mode='reversal',amount=-original.amount,currency=original.currency,reporting_rate=original.reporting_rate,date=when,
        counterparty=original.counterparty,description=reason[:300],expense_id=reversals[0].id,counter_expense_id=reversals[1].id if len(reversals)>1 else None,
        reference_key='reverse-'+str(original.id),reversal_of=original.id,creditor_id=original.creditor_id)
    if original.equity_transaction_id:
        source=db.session.get(EquityTransaction,original.equity_transaction_id)
        movement=EquityTransaction(user_id=user_id,equity_capital_id=source.equity_capital_id,transaction_type=source.transaction_type,
            amount=-source.amount,date=when,wallet_id=source.wallet_id,description=f'Reversal: {reason}'[:300],partner_name=source.partner_name,affects_wallet=False)
        db.session.add(movement)
        db.session.flush()
        from .routes_equity import _record_journal_entry
        _record_journal_entry(movement,original.project.category.name,user_id=user_id)
        flow.equity_transaction_id=movement.id
        if original.capital_allocation_id:
            old=db.session.get(CapitalAllocation,original.capital_allocation_id)
            allocation=CapitalAllocation(user_id=user_id,equity_capital_id=old.equity_capital_id,project_id=old.project_id,equity_transaction_id=movement.id,
                allocation_type=old.allocation_type,funding_source=old.funding_source,amount=-old.amount,date=when,description=f'Reversal: {reason}'[:300])
            db.session.add(allocation)
            db.session.flush()
            flow.capital_allocation_id=allocation.id
    if original.creditor_id:
        creditor=Creditor.query.filter_by(id=original.creditor_id,user_id=user_id).with_for_update().one()
        if original.kind=='project_loan':
            if abs(creditor.amount-float(original.amount))>.005:
                raise ValueError('Reverse repayments before reversing the original project loan.')
            native=float(original.amount)
            creditor.amount-=native
        else:
            payment=DebtPayment.query.filter_by(user_id=user_id,expense_id=original.expense_id).one()
            native=-payment.amount
            creditor.amount-=native
        creditor.status='paid_off' if creditor.amount<=.005 else 'active'
        db.session.add(DebtPayment(user_id=user_id,creditor_id=creditor.id,expense_id=reversals[0].id,amount=native,date=when,notes=reason[:200]))
    db.session.add(flow)
    db.session.flush()
    record_audit(user_id,'reverse','project_funding_flow',flow.id,after={'original':original.id,'amount':str(flow.amount)},reason=reason)
    return flow
