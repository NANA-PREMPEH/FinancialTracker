"""Historical transaction rates and explainable currency gains/losses."""
from datetime import datetime
from decimal import Decimal,InvalidOperation
from sqlalchemy import select
from . import db
from .auditing import record_audit
from .finance_planning import money
from .models import EquityTransaction,ExchangeRate,Expense,TradePayment,Wallet,WalletValuation
from .utils import get_exchange_rate,wallet_balance_delta


def capture_transaction_rate(session,expense,stored=None):
    if expense.rate_source in ('reversal','restoration') and expense.reporting_rate is not None:
        return
    amount=Decimal(str(expense.amount or 0))
    original_amount=Decimal(str(expense.original_amount)) if expense.original_amount is not None else None
    expense.wallet_exchange_rate=abs(amount/original_amount) if original_amount else None
    if stored and expense.reporting_rate is not None and stored['wallet_id']==expense.wallet_id and stored['date']==expense.date:
        return
    wallet=session.connection().execute(select(Wallet.__table__.c.currency).where(Wallet.id==expense.wallet_id)).first()
    if not wallet:
        return
    currency=(wallet[0] or 'GHS').upper()
    original=(expense.original_currency or currency).upper()
    if currency=='GHS':
        if original!='GHS' and original_amount is not None and abs(amount-original_amount)<Decimal('.01'):
            expense.reporting_rate=None
            expense.rate_source='legacy_review'
            return
        expense.reporting_rate=1
        expense.rate_source='GHS'
        expense.rate_date=expense.date or datetime.utcnow()
        return
    if original=='GHS' and original_amount is not None and amount:
        expense.reporting_rate=abs(original_amount/amount)
        expense.rate_source='transaction_conversion'
        expense.rate_date=expense.date or datetime.utcnow()
        return
    cache=session.info.setdefault('finance_fx_cache',{})
    if currency not in cache:
        direct=session.connection().execute(select(ExchangeRate.__table__).where(ExchangeRate.from_currency==currency,ExchangeRate.to_currency=='GHS',ExchangeRate.rate>0).order_by(ExchangeRate.date.desc()).limit(1)).mappings().first()
        inverse=None if direct else session.connection().execute(select(ExchangeRate.__table__).where(ExchangeRate.from_currency=='GHS',ExchangeRate.to_currency==currency,ExchangeRate.rate>0).order_by(ExchangeRate.date.desc()).limit(1)).mappings().first()
        cache[currency]=(Decimal(str(direct['rate'])),direct['date']) if direct else ((1/Decimal(str(inverse['rate'])),inverse['date']) if inverse else (None,None))
    rate,rate_date=cache[currency]
    expense.reporting_rate=rate
    expense.rate_date=rate_date
    expense.rate_source='cached_quote' if rate is not None else 'rate_needed'


def value_wallet(user_id,wallet_id,manual_rate=None):
    wallet=Wallet.query.filter_by(id=wallet_id,user_id=user_id).with_for_update().populate_existing().first_or_404()
    now=datetime.utcnow()
    if manual_rate is not None:
        try:
            rate=Decimal(str(manual_rate))
        except InvalidOperation:
            raise ValueError('Enter a valid rate.')
        rate_date=now
    elif wallet.currency=='GHS':
        rate=Decimal(1)
        rate_date=now
    else:
        value=get_exchange_rate(wallet.currency,'GHS')
        quote=ExchangeRate.query.filter_by(from_currency=wallet.currency,to_currency='GHS').order_by(ExchangeRate.date.desc()).first()
        if quote is None:
            raise ValueError('No recorded currency quote is available. Enter a verified manual rate.')
        rate=Decimal(str(value))
        rate_date=quote.date
    if not rate.is_finite() or rate<=0 or rate>Decimal('10000000000'):
        raise ValueError('Enter a positive, finite exchange rate.')
    snapshot=WalletValuation(user_id=user_id,wallet_id=wallet.id,units=wallet.balance,currency=wallet.currency,rate=rate,rate_date=rate_date,
        recorded_at=now,reporting_value=money(Decimal(str(wallet.balance))*rate))
    db.session.add(snapshot)
    db.session.flush()
    record_audit(user_id,'revalue','wallet_valuation',snapshot.id,after={'units':str(snapshot.units),'rate':str(rate),'value':str(snapshot.reporting_value)})
    return snapshot


def currency_report(user_id):
    from .finance import reporting_amount
    realized=[]
    rates={}
    for payment in TradePayment.query.filter_by(user_id=user_id):
        cash=reporting_amount(payment.expense,rates=rates)
        booked=float(payment.amount*payment.document.reporting_rate)
        gain=(cash-booked)*(1 if payment.document.kind=='invoice' else -1)
        realized.append(dict(payment_id=payment.id,document_id=payment.document_id,number=payment.document.number,date=payment.date.isoformat(),
            cash_value=cash,booked_value=booked,gain=gain,historical_rate=payment.expense.reporting_rate is not None))
    valuations=[]
    for wallet in Wallet.query.filter_by(user_id=user_id):
        snapshots=WalletValuation.query.filter_by(user_id=user_id,wallet_id=wallet.id).order_by(WalletValuation.recorded_at.desc(),WalletValuation.id.desc()).limit(2).all()
        if not snapshots:
            continue
        current=snapshots[0]
        row=dict(wallet=wallet.name,currency=current.currency,date=current.recorded_at.isoformat(),units=float(current.units),rate=float(current.rate),value=float(current.reporting_value),gain=None,unexplained_units=None,quality='Two snapshots are needed.')
        if len(snapshots)==2:
            previous=snapshots[1]
            movements=Expense.query.filter(Expense.user_id==user_id,Expense.wallet_id==wallet.id,Expense.date>previous.recorded_at,Expense.date<=current.recorded_at).all()
            unit_flows=sum(wallet_balance_delta(t.transaction_type,t.amount) for t in movements)
            reporting_flows=sum(wallet_balance_delta(t.transaction_type,reporting_amount(t,rates=rates)) for t in movements)
            unexplained=float(current.units-previous.units)-unit_flows
            missing_rates=any(t.reporting_rate is None for t in movements)
            row['unexplained_units']=unexplained
            if current.currency!=previous.currency:
                row['quality']='Wallet currency changed; establish a new baseline.'
            elif abs(unexplained)>.01:
                row['quality']='Reconcile wallet balance changes before calculating currency effects.'
            elif missing_rates:
                row['quality']='Some movements lack historical rates; revaluation remains unverified.'
            else:
                row['gain']=float(current.reporting_value-previous.reporting_value)-reporting_flows
                row['quality']='Reconciled against recorded wallet movements.'
        valuations.append(row)
    return dict(currency='GHS',realized=realized,realized_total=sum(r['gain'] for r in realized if r['historical_rate']),provisional_total=sum(r['gain'] for r in realized if not r['historical_rate']),valuations=valuations,
                policy='Payment currency differences compare settlement value with the original document rate. Wallet revaluations subtract historical cash movements; unexplained changes prevent a gain/loss calculation.')
