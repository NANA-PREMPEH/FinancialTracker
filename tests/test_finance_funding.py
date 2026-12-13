from decimal import Decimal
import pytest
from app.finance import summarize
from app.finance_funding import record_funding,reverse_funding
from app.finance_planning import cash_plan
from app.models import Creditor,EquityCapital,ProjectCategory,ProjectFundingFlow,Wallet
from test_finance_scopes import _seed


def payload(project,wallet,kind='owner_contribution',mode='ownership',amount=200,reference='one'):
    return dict(project_id=project,wallet_id=wallet,kind=kind,mode=mode,amount=amount,description='Recorded funding',date='2026-01-10',reference_key=reference,counterparty='Investor')


def test_ownership_funding_equity_and_reversal_do_not_change_cash(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=1000
        category=ProjectCategory(user_id=uid,name='Business')
        db.session.add(category)
        db.session.flush()
        project=rows[2].project
        project.category_id=category.id
        db.session.commit()
        data=payload(project.id,wallet.id)
        flow=record_funding(uid,data)
        db.session.commit()
        flow_id=flow.id
        assert wallet.balance==1000
        assert cash_plan(uid)['project_reserve']==500
        assert cash_plan(uid)['available']==500
        assert summarize(uid,'projects').result==300
        equity=EquityCapital.query.filter_by(user_id=uid).one()
        assert equity.contributed_capital==200
        assert equity.retained_earnings==300
        assert record_funding(uid,data).id==flow_id
        db.session.commit()
        assert ProjectFundingFlow.query.count()==1
        reverse_funding(uid,flow_id,'2026-01-11','Correction')
        db.session.commit()
        assert wallet.balance==1000
        assert equity.contributed_capital==0
        assert cash_plan(uid)['available']==700
        reverse_funding(uid,flow_id,'2026-01-11','Retry')
        db.session.commit()
        assert ProjectFundingFlow.query.count()==2


def test_project_loans_repayments_and_reversals_are_not_operating_income(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=1000
        db.session.commit()
        loan=record_funding(uid,payload(rows[2].project_id,wallet.id,'project_loan','external',400,'loan'))
        db.session.commit()
        loan_id=loan.id
        creditor_id=loan.creditor_id
        assert wallet.balance==1400
        assert cash_plan(uid)['available']==700
        repayment=payload(rows[2].project_id,wallet.id,'loan_repayment','external',100,'repay')
        repayment['creditor_id']=creditor_id
        paid=record_funding(uid,repayment)
        db.session.commit()
        paid_id=paid.id
        assert wallet.balance==1300
        assert db.session.get(Creditor,creditor_id).amount==300
        assert summarize(uid,'combined').result==375
        with pytest.raises(ValueError):
            reverse_funding(uid,loan_id,'2026-01-12','Incorrect order')
        db.session.rollback()
        assert wallet.balance==1300
        reverse_funding(uid,paid_id,'2026-01-12','Correct repayment')
        db.session.commit()
        reverse_funding(uid,loan_id,'2026-01-13','Correct loan')
        db.session.commit()
        assert wallet.balance==1000
        assert db.session.get(Creditor,creditor_id).amount==0
        assert cash_plan(uid)['available']==700


def test_cross_wallet_transfer_and_ownership_limit(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=1000
        other=Wallet(user_id=uid,name='Personal',currency='GHS',balance=500)
        db.session.add(other)
        db.session.commit()
        data=payload(rows[2].project_id,wallet.id,mode='transfer')
        data['counter_wallet_id']=other.id
        flow=record_funding(uid,data)
        db.session.commit()
        assert wallet.balance==1200 and other.balance==300
        assert summarize(uid,'personal').income==100
        with pytest.raises(ValueError,match='unallocated'):
            record_funding(uid,payload(rows[2].project_id,wallet.id,amount=701,reference='too-large'))
        db.session.rollback()
        reverse_funding(uid,flow.id,'2026-01-11','Undo transfer')
        db.session.commit()
        assert wallet.balance==1000 and other.balance==500
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/funding').status_code==200


def test_project_owned_currency_appreciation_stays_project_owned(app,db):
    from datetime import datetime,timedelta
    from app.models import ExchangeRate
    with app.app_context():
        uid,rows=_seed(db)
        wallet=Wallet(user_id=uid,name='Foreign',currency='USD',balance=100)
        db.session.add(wallet)
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=12,date=datetime.utcnow()))
        db.session.commit()
        record_funding(uid,payload(rows[2].project_id,wallet.id,amount=50,reference='foreign'))
        db.session.commit()
        first=next(w for w in cash_plan(uid)['wallets'] if w['id']==wallet.id)
        assert first['project_reserve']==600
        assert first['unallocated']==600
        db.session.add(ExchangeRate(from_currency='USD',to_currency='GHS',rate=15,date=datetime.utcnow()+timedelta(seconds=1)))
        db.session.commit()
        second=next(w for w in cash_plan(uid)['wallets'] if w['id']==wallet.id)
        assert second['project_reserve']==750
        assert second['unallocated']==750
