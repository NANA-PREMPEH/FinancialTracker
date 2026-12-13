from datetime import datetime,timedelta
from decimal import Decimal
import pytest
from app.finance import reporting_amount
from app.finance_currency import currency_report
from app.finance_trade import issue_document,pay_document
from app.models import ExchangeRate,Expense,Wallet,WalletValuation
from test_finance_scopes import _seed


def test_captured_rate_does_not_drift_after_new_quotes(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=Wallet(user_id=uid,name='Dollars',currency='USD',balance=100)
        db.session.add(wallet)
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=12,date=datetime.utcnow()))
        db.session.commit()
        expense=Expense(user_id=uid,wallet_id=wallet.id,category_id=rows[0].category_id,amount=10,description='USD purchase',transaction_type='expense',date=datetime.utcnow())
        db.session.add(expense)
        db.session.commit()
        assert reporting_amount(expense)==120
        assert expense.rate_source=='cached_quote'
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=15,date=datetime.utcnow()+timedelta(seconds=1)))
        db.session.commit()
        assert reporting_amount(expense)==120
        expense.description='Corrected description'
        db.session.commit()
        assert reporting_amount(expense)==120


def test_invoice_realized_fx_and_wallet_unrealized_gain(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=12,date=datetime.utcnow()))
        db.session.commit()
        document=issue_document(uid,dict(kind='invoice',counterparty='Client',currency='USD',issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Work',quantity=1,unit_price=100)])
        db.session.commit()
        assert float(document.reporting_rate)==12
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=15,date=datetime.utcnow()+timedelta(seconds=1)))
        db.session.commit()
        pay_document(uid,document.id,rows[0].wallet_id,100,'2026-01-15','fx-payment')
        db.session.commit()
        assert currency_report(uid)['realized_total']==300
        foreign=Wallet(user_id=uid,name='Savings USD',currency='USD',balance=100)
        db.session.add(foreign)
        db.session.flush()
        db.session.add_all([
            WalletValuation(user_id=uid,wallet_id=foreign.id,recorded_at=datetime(2026,1,1),units=100,currency='USD',rate=12,rate_date=datetime(2026,1,1),reporting_value=1200),
            WalletValuation(user_id=uid,wallet_id=foreign.id,recorded_at=datetime(2026,2,1),units=100,currency='USD',rate=15,rate_date=datetime(2026,2,1),reporting_value=1500)])
        db.session.commit()
        result=currency_report(uid)
        assert result['valuations'][0]['gain']==300
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/currency').status_code==200
