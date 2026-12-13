"""Deterministic planning calculations. Scenarios never write transactions."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from dateutil.relativedelta import relativedelta

from .finance_planning import money,funding_schedule,cash_plan
from .models import Commitment, Creditor, RecurringTransaction, Wallet, TradeDocument,Goal,MoneyBucket,ProjectFundingFlow
from .utils import get_exchange_rate


def occurrence_dates(start, frequency, through, after=None):
    """Generate anchored dates (Jan 31 -> Feb 28 -> Mar 31, without drift)."""
    increments = {'daily': dict(days=1),'weekly': dict(weeks=1),'monthly': dict(months=1),'yearly': dict(years=1)}
    if frequency not in increments:
        if start <= through and (after is None or start > after):
            yield start
        return
    for index in range(100000):
        step = {key: value*index for key,value in increments[frequency].items()}
        candidate = start + relativedelta(**step)
        if candidate > through:
            return
        if after is None or candidate > after:
            yield candidate
    raise ValueError('Recurrence date range is too large.')


def forecast(user_id, days=90, today=None, scenario=None):
    today = today or date.today()
    if days not in (30,60,90):
        raise ValueError('Choose 30, 60, or 90 days.')
    through = today + timedelta(days=days)
    wallets = Wallet.query.filter_by(user_id=user_id).all()
    rates = {}

    def convert(value, currency):
        currency = (currency or 'GHS').upper()
        if currency not in rates:
            rates[currency] = 1 if currency == 'GHS' else get_exchange_rate(currency,'GHS')
        return money(float(value or 0)*rates[currency])

    opening = sum((convert(w.balance,w.currency) for w in wallets), Decimal(0))
    reservations=[]
    for goal in Goal.query.filter_by(user_id=user_id,is_completed=False):
        schedule=funding_schedule(goal.target_amount,goal.current_amount or 0,goal.deadline.date() if goal.deadline else None,today)
        if schedule['shortfall']:
            reservations.append(dict(source='goal',id=goal.id,name=goal.name,scope='personal',monthly_required=schedule['monthly_required'],remaining=schedule['shortfall'],due=goal.deadline.date().isoformat() if goal.deadline else None))
    for bucket in MoneyBucket.query.filter_by(user_id=user_id,archived=False):
        schedule=funding_schedule(bucket.target_amount,bucket.allocated_amount,bucket.due_date,today,bucket.contribution_frequency)
        reservations.append(dict(source='bucket',id=bucket.id,name=bucket.name,scope='projects' if bucket.project_id else 'personal',monthly_required=float(convert(schedule['monthly_required'],bucket.wallet.currency)) if schedule['monthly_required'] is not None else None,remaining=float(convert(schedule['shortfall'],bucket.wallet.currency)),due=bucket.due_date.isoformat() if bucket.due_date else None,allocated=float(convert(bucket.allocated_amount,bucket.wallet.currency))))
    events = []
    project_debts={row.creditor_id for row in ProjectFundingFlow.query.filter_by(user_id=user_id,kind='project_loan') if row.creditor_id}
    for recurring in RecurringTransaction.query.filter_by(user_id=user_id,is_active=True):
        if recurring.transaction_type not in ('income','expense'):
            continue
        anchor = recurring.start_date.date()
        end = min(through,recurring.end_date.date()) if recurring.end_date else through
        after = max(today, recurring.last_created.date()) if recurring.last_created else today
        for due in occurrence_dates(anchor,recurring.frequency,end,after):
            if recurring.next_due and due < recurring.next_due.date():
                continue
            amount = convert(recurring.amount,recurring.wallet.currency)
            events.append(dict(date=due,description=recurring.description,amount=amount if recurring.transaction_type=='income' else -amount,
                               certainty='estimated',source='recurring',source_id=recurring.id,wallet_id=recurring.wallet_id,scope='unclassified' if recurring.category and 'project' in recurring.category.name.lower() else 'personal'))
    for commitment in Commitment.query.filter(Commitment.user_id==user_id,Commitment.status!='paid',Commitment.due_date.isnot(None)):
        anchor = commitment.due_date.date()
        if anchor <= today:
            events.append(dict(date=today,description=commitment.name,amount=-money(commitment.amount),certainty='scheduled',source='commitment',source_id=commitment.id))
        for due in occurrence_dates(anchor,commitment.frequency,through,today):
            events.append(dict(date=due,description=commitment.name,amount=-money(commitment.amount),certainty='scheduled',source='commitment',source_id=commitment.id))
    for debt in Creditor.query.filter(Creditor.user_id==user_id,Creditor.amount>0,Creditor.status!='paid_off'):
        if not debt.minimum_payment:
            continue
        remaining = convert(debt.amount,debt.currency)
        anchor = max(debt.due_date.date(),today) if debt.due_date else today+timedelta(days=30)
        for due in occurrence_dates(anchor,debt.payment_frequency or 'monthly',through,today-timedelta(days=1)):
            payment = min(convert(debt.minimum_payment,debt.currency),remaining)
            if payment <= 0:
                break
            events.append(dict(date=due,description=debt.name,amount=-payment,certainty='estimated',source='debt',source_id=debt.id,scope='projects' if debt.id in project_debts else 'personal'))
            remaining -= payment
    for document in TradeDocument.query.filter_by(user_id=user_id,status='issued'):
        if document.outstanding<=0 or document.due_date>through:
            continue
        due=max(document.due_date,today)
        amount=convert(document.outstanding,document.currency)
        events.append(dict(date=due,description=f'{document.number}: {document.counterparty}',amount=amount if document.kind=='invoice' else -amount,
            certainty='estimated' if document.kind=='invoice' else 'scheduled',source=document.kind,source_id=document.id,scope='projects' if document.project_id else 'personal'))
    scenario = scenario or {}
    income_change = money(scenario.get('income_change_percent',0))
    if income_change < -100 or income_change > 1000:
        raise ValueError('Income change must be between -100% and 1000%.')
    delay = int(scenario.get('income_delay_days',0))
    if not 0 <= delay <= 365:
        raise ValueError('Payment delay must be between 0 and 365 days.')
    for event in events:
        if event['amount'] > 0:
            event['amount'] = money(event['amount']*(1+income_change/100))
            event['date'] += timedelta(days=delay)
    one_time = money(scenario.get('one_time_expense',0))
    if one_time < 0:
        raise ValueError('One-time expense cannot be negative.')
    if one_time:
        events.append(dict(date=today,description='Scenario purchase',amount=-one_time,certainty='scenario',source='scenario',source_id=None))
    retained_asset = money(scenario.get('retained_asset_value',0))
    if retained_asset < 0 or retained_asset > one_time:
        raise ValueError('Retained equipment value must be between zero and the purchase cost.')
    loan=money(scenario.get('loan_amount',0))
    loan_rate=Decimal(str(scenario.get('loan_annual_rate',0)))
    loan_months=int(scenario.get('loan_months',12))
    monthly_expense=money(scenario.get('additional_monthly_expense',0))
    savings=money(scenario.get('monthly_savings_transfer',0))
    if loan<0 or monthly_expense<0 or savings<0 or not loan_rate.is_finite() or not 0<=loan_rate<=1000 or not 1<=loan_months<=600:
        raise ValueError('Scenario amounts must be nonnegative, loan rate 0–1000%, and loan duration 1–600 months.')
    remaining_loan=loan
    loan_payment=Decimal(0)
    loan_interest=Decimal(0)
    savings_assets=Decimal(0)
    if loan:
        monthly_rate=loan_rate/1200
        loan_payment=money(loan/loan_months if not monthly_rate else loan*monthly_rate/(1-(1+monthly_rate)**(-loan_months)))
        events.append(dict(date=today,description='Scenario loan proceeds',amount=loan,certainty='scenario',source='scenario_loan',source_id=None))
    for month in range(1,601):
        due=today+relativedelta(months=month)
        if due>through:
            break
        if remaining_loan>0 and month<=loan_months:
            interest=money(remaining_loan*loan_rate/1200)
            payment=remaining_loan+interest if month==loan_months else min(loan_payment,remaining_loan+interest)
            remaining_loan=money(remaining_loan+interest-payment)
            loan_interest+=interest
            events.append(dict(date=due,description='Scenario loan repayment',amount=-payment,certainty='scenario',source='scenario_loan',source_id=None))
        if monthly_expense:
            events.append(dict(date=due,description='Scenario additional monthly expense',amount=-monthly_expense,certainty='scenario',source='scenario_expense',source_id=None))
        if savings:
            events.append(dict(date=due,description='Scenario savings transfer outside tracked wallets',amount=-savings,certainty='scenario',source='scenario_savings',source_id=None))
            savings_assets+=savings
    events = sorted((e for e in events if e['date'] <= through),key=lambda e:(e['date'],e['source'],e['source_id'] or 0))
    balance = opening
    plan=cash_plan(user_id,today)
    personal_available=money(plan['cash']-plan['reserved']-plan['project_reserve']-plan['unclassified_reserve'])
    eligible={row['id'] for row in plan['wallets']}
    timeline = []
    cursor = 0
    for offset in range(days+1):
        day = today+timedelta(days=offset)
        while cursor<len(events) and events[cursor]['date']==day:
            balance += events[cursor]['amount']
            event=events[cursor]
            if event.get('scope','personal')=='personal' and (event.get('wallet_id') is None or event['wallet_id'] in eligible):
                personal_available+=event['amount']
            cursor += 1
        timeline.append(dict(date=day.isoformat(),balance=float(balance),personal_available=float(personal_available)))
    return dict(currency='GHS',scope='combined',personal_available_closing=float(personal_available),planned_reservations=reservations,opening=float(opening),closing=float(balance),days=days,
                scenario_retained_asset=float(retained_asset),scenario_loan_balance=float(remaining_loan),scenario_loan_payment=float(loan_payment),scenario_interest=float(loan_interest),scenario_savings_assets=float(savings_assets),
                minimum_balance=min(row['balance'] for row in timeline),timeline=timeline,
                first_shortfall=next((row['date'] for row in timeline if row['balance']<0),None),
                events=[dict(e,date=e['date'].isoformat(),amount=float(e['amount'])) for e in events])


def debt_schedule(debts, extra=0, strategy='avalanche', maximum_months=600):
    """Monthly interest model; preserves caller data and reports non-amortization."""
    if strategy not in ('snowball','avalanche','custom'):
        raise ValueError('Unknown repayment strategy.')
    extra = money(extra)
    if extra < 0:
        raise ValueError('Extra payment cannot be negative.')
    balances = []
    for index,d in enumerate(debts):
        balance, minimum, rate = money(d['balance']),money(d.get('minimum',0)),Decimal(str(d.get('rate',0)))
        if not rate.is_finite() or rate<0 or rate>1000 or balance<0 or minimum<0:
            raise ValueError('Debt inputs must be finite and nonnegative.')
        if balance:
            balances.append(dict(id=d.get('id',index),name=d.get('name',str(index)),balance=balance,minimum=minimum,rate=rate,priority=d.get('priority',index)))
    budget = sum((d['minimum'] for d in balances),extra)
    interest_total = Decimal(0)
    schedule = []
    if not balances:
        return dict(months=0,interest=0.,paid_off=True,schedule=[])
    for month in range(1,maximum_months+1):
        starting = sum(d['balance'] for d in balances)
        interest = Decimal(0)
        for debt in balances:
            charge = money(debt['balance']*debt['rate']/1200)
            debt['balance'] += charge
            interest += charge
        interest_total += interest
        available = budget
        payments = {}
        for debt in balances:
            payment = min(debt['minimum'],debt['balance'],available)
            debt['balance'] -= payment
            available -= payment
            payments[debt['id']] = payment
        key = (lambda d:d['balance']) if strategy=='snowball' else ((lambda d:-d['rate']) if strategy=='avalanche' else (lambda d:d['priority']))
        for debt in sorted(balances,key=key):
            payment = min(debt['balance'],available)
            debt['balance'] -= payment
            available -= payment
            payments[debt['id']] += payment
        remaining = sum(d['balance'] for d in balances)
        schedule.append(dict(month=month,payment=float(budget-available),interest=float(interest),remaining=float(remaining),payments={str(k):float(v) for k,v in payments.items()}))
        if remaining <= 0:
            return dict(months=month,interest=float(interest_total),paid_off=True,schedule=schedule)
        if remaining >= starting and month==1:
            return dict(months=None,interest=float(interest_total),paid_off=False,reason='Payments do not cover interest.',schedule=schedule)
    return dict(months=None,interest=float(interest_total),paid_off=False,reason='Balance remains after the 50-year calculation limit.',schedule=schedule)
