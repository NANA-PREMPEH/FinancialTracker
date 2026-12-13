"""Cash reservations and planning calculations, without wallet mutations."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math

from sqlalchemy import func
from . import db
from .auditing import record_audit
from .finance import summarize
from .models import BucketMovement, Commitment, Creditor, MoneyBucket, PlanningPreference, Wallet, TradeDocument, ProjectFundingFlow
from .utils import get_exchange_rate


def money(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite():
            raise ValueError('Amount must be finite.')
        if abs(amount) >= Decimal('100000000000000000'):
            raise ValueError('Amount is too large.')
        return amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError):
        raise ValueError('Enter a valid amount.')


def move_bucket(user_id, bucket_id, amount, reason):
    amount = money(amount)
    if not amount or not reason.strip():
        raise ValueError('A nonzero amount and reason are required.')
    # Serialize allocations on the wallet, including concurrent bucket creation.
    initial = MoneyBucket.query.filter_by(id=bucket_id, user_id=user_id).first_or_404()
    wallet = Wallet.query.filter_by(id=initial.wallet_id, user_id=user_id).with_for_update().populate_existing().one()
    bucket = MoneyBucket.query.filter_by(id=bucket_id, user_id=user_id).with_for_update().populate_existing().one()
    if bucket.archived:
        raise ValueError('Archived buckets cannot receive allocations.')
    allocated = money(db.session.query(func.sum(MoneyBucket.allocated_amount)).filter_by(user_id=user_id, wallet_id=wallet.id, archived=False).scalar() or 0)
    new_amount = money(bucket.allocated_amount) + amount
    if new_amount < 0:
        raise ValueError('You cannot release more than the bucket contains.')
    if amount > 0 and allocated + amount > money(wallet.balance):
        raise ValueError('This allocation exceeds the wallet’s unallocated balance.')
    if amount > 0:
        component=next(row for row in cash_plan(user_id)['all_wallets'] if row['id']==wallet.id)
        available=component['unallocated']+component['project_funds'].get(str(bucket.project_id),0)
        rate=1 if wallet.currency=='GHS' else get_exchange_rate(wallet.currency,'GHS')
        if float(amount)*rate > available+.005:
            raise ValueError('This allocation exceeds unallocated funds available to this scope. Other projects’ money is protected.')
    before = {'allocated_amount': str(bucket.allocated_amount)}
    bucket.allocated_amount = new_amount
    movement = BucketMovement(user_id=user_id, bucket_id=bucket.id, amount=amount, reason=reason[:300])
    db.session.add(movement)
    record_audit(user_id, 'allocate' if amount > 0 else 'release', 'money_bucket', bucket.id, before, {'allocated_amount': str(new_amount)}, reason)
    return bucket


def funding_schedule(target, allocated, due_date, today=None, frequency='monthly', started=None):
    today = today or date.today()
    shortfall = max(money(target) - money(allocated), Decimal(0))
    days = max((due_date - today).days, 0) if due_date else None
    periods = max(math.ceil(days / 30), 1) if days is not None else None
    cadence={'weekly':7,'monthly':30,'yearly':365}.get(frequency,30)
    installments=max(math.ceil(days/cadence),1) if days is not None else None
    status='funded' if not shortfall else ('overdue' if days==0 else 'funding')
    if shortfall and days and started and due_date>started:
        expected=float(target)*min(max((today-started).days,0)/(due_date-started).days,1)
        status='on_track' if float(allocated)>=expected else 'behind'
    return dict(shortfall=float(shortfall), days_remaining=days,frequency=frequency,
                periodic_required=float((shortfall/installments).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if installments else None,
                monthly_required=float((shortfall / periods).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)) if periods else None,
                status=status)


def cash_plan(user_id, today=None):
    today = today or date.today()
    prefs = PlanningPreference.query.filter_by(user_id=user_id).first()
    wallets = Wallet.query.filter_by(user_id=user_id).all()
    eligible = set(prefs.eligible_wallet_ids) if prefs else {w.id for w in wallets if w.wallet_type in ('cash', 'bank', 'ewallet')}
    buckets = MoneyBucket.query.filter_by(user_id=user_id, archived=False).all()
    rates = {}

    def ghs(amount, currency):
        currency = (currency or 'GHS').upper()
        if currency not in rates:
            rates[currency] = 1 if currency == 'GHS' else get_exchange_rate(currency, 'GHS')
        return float(amount or 0) * rates[currency]

    components = []
    all_components=[]
    cash = reserved = project_cash = unclassified_cash = emergency = 0.
    projects = summarize(user_id, 'projects')
    uncertain=summarize(user_id,'unclassified')
    unknown_receipts={}
    for row in uncertain.income_transactions:
        unknown_receipts[row.wallet_id]=unknown_receipts.get(row.wallet_id,0)+max(float(row.amount or 0),0)
    project_balances = {}
    for rows, sign in ((projects.income_transactions, 1), (projects.expense_transactions, -1)):
        for row in rows:
            key=(row.project_id,row.wallet_id)
            project_balances[key] = project_balances.get(key, 0) + sign * float(row.amount or 0)
    project_loans=set()
    for flow in ProjectFundingFlow.query.filter_by(user_id=user_id):
        key=(flow.project_id,flow.wallet_id)
        project_balances[key]=project_balances.get(key,0)+float(flow.amount)*(1 if flow.is_inflow else -1)
        if flow.kind=='project_loan' and flow.creditor_id:
            project_loans.add(flow.creditor_id)
    for wallet in wallets:
        balance = ghs(wallet.balance, wallet.currency)
        wallet_buckets = [b for b in buckets if b.wallet_id == wallet.id]
        allocation = sum(ghs(b.allocated_amount, wallet.currency) for b in wallet_buckets)
        owned={project_id:balance for (project_id,wallet_id),balance in project_balances.items() if wallet_id==wallet.id}
        project_reserve = sum(ghs(max(units-sum(float(b.allocated_amount) for b in wallet_buckets if b.project_id==project_id),0),wallet.currency) for project_id,units in owned.items())
        unknown_reserve=ghs(unknown_receipts.get(wallet.id,0),wallet.currency)
        project_funds={str(project_id):ghs(max(units-sum(float(b.allocated_amount) for b in wallet_buckets if b.project_id==project_id),0),wallet.currency) for project_id,units in owned.items()}
        component=dict(id=wallet.id,name=wallet.name,balance=balance,reserved=allocation,project_reserve=project_reserve,unclassified_reserve=unknown_reserve,unallocated=balance-allocation-project_reserve-unknown_reserve,project_funds=project_funds)
        all_components.append(component)
        if wallet.id not in eligible:
            continue
        emergency += sum(ghs(b.allocated_amount, wallet.currency) for b in wallet_buckets if b.purpose == 'emergency' and not b.project_id)
        cash += balance
        reserved += allocation
        project_cash += project_reserve
        unclassified_cash += unknown_reserve
        components.append(component)
    horizon = datetime.combine(today + timedelta(days=30), datetime.min.time())
    commitments = Commitment.query.filter(Commitment.user_id == user_id, Commitment.status != 'paid', Commitment.due_date <= horizon).all()
    debts = Creditor.query.filter(Creditor.user_id == user_id, Creditor.amount > 0, Creditor.status != 'paid_off').all()
    commitment_total = sum(float(c.amount or 0) for c in commitments)
    debt_total = sum(ghs(min(float(c.amount), float(c.minimum_payment or 0)), c.currency) for c in debts if c.id not in project_loans)
    bills=TradeDocument.query.filter(TradeDocument.user_id==user_id,TradeDocument.project_id.is_(None),TradeDocument.kind=='bill',TradeDocument.status=='issued',TradeDocument.due_date<=horizon.date()).all()
    payables=sum(ghs(b.outstanding,b.currency) for b in bills if b.outstanding>0)
    spending = summarize(user_id, 'personal', start=datetime.combine(today-timedelta(days=90), datetime.min.time()), end=datetime.combine(today+timedelta(days=1), datetime.min.time()))
    essential_ids = set(prefs.essential_category_ids) if prefs else set()
    essential_monthly = sum(spending.converted_amounts[row.id] for row in spending.expense_transactions if row.category_id in essential_ids) / 3
    return dict(currency='GHS', cash=cash, reserved=reserved, project_reserve=project_cash,unclassified_reserve=unclassified_cash,
                commitments=commitment_total, debt_payments=debt_total,
                payables=payables,payables_detail=[dict(id=b.id,number=b.number,amount=ghs(b.outstanding,b.currency)) for b in bills if b.outstanding>0],
                available=cash-reserved-project_cash-unclassified_cash-commitment_total-debt_total-payables,
                wallets=components,all_wallets=all_components, emergency=emergency, essential_monthly=essential_monthly,
                emergency_months=emergency/essential_monthly if essential_monthly else None,
                commitments_detail=[dict(id=c.id, name=c.name, amount=float(c.amount)) for c in commitments],
                debt_detail=[dict(id=c.id, name=c.name, amount=ghs(min(float(c.amount), float(c.minimum_payment or 0)), c.currency)) for c in debts if c.id not in project_loans],
                buckets=[dict(id=b.id, name=b.name, purpose=b.purpose, currency=b.wallet.currency, allocated=float(b.allocated_amount), target=float(b.target_amount), due_date=b.due_date, project=b.project.name if b.project else None,
                              **funding_schedule(b.target_amount,b.allocated_amount,b.due_date,today,b.contribution_frequency,b.created_at.date() if b.created_at else None)) for b in buckets])
