from datetime import date
from decimal import Decimal
import pytest
from app.finance_planning import cash_plan, funding_schedule, money, move_bucket
from app.models import BucketMovement, MoneyBucket, PlanningPreference, Wallet
from test_finance_scopes import _seed


def test_bucket_allocations_preserve_cash_and_reject_overallocation(app, db):
    with app.app_context():
        uid, rows = _seed(db)
        wallet = rows[0].wallet
        wallet.balance = 1000
        bucket = MoneyBucket(user_id=uid,wallet_id=wallet.id,name='Emergency',purpose='emergency',target_amount=600)
        db.session.add(bucket)
        db.session.commit()
        bucket_id = bucket.id
        move_bucket(uid,bucket_id,400,'Reserve for emergencies')
        db.session.commit()
        assert wallet.balance == 1000
        assert bucket.allocated_amount == 400
        with pytest.raises(ValueError,match='unallocated'):
            move_bucket(uid,bucket_id,601,'Too much')
        db.session.rollback()
        with pytest.raises(ValueError,match='release'):
            move_bucket(uid,bucket_id,-401,'Too much')
        db.session.rollback()
        move_bucket(uid,bucket_id,-100,'Release cash')
        db.session.commit()
        assert BucketMovement.query.filter_by(bucket_id=bucket_id).count() == 2
        plan = cash_plan(uid,today=date(2026,1,31))
        assert plan['cash'] == 1000
        assert plan['reserved'] == 300
        assert plan['project_reserve'] == 300
        assert plan['available'] == 400
        assert plan['emergency'] == 300


def test_project_reservations_are_not_deducted_twice(app, db):
    with app.app_context():
        uid, rows = _seed(db)
        wallet = rows[0].wallet
        wallet.balance = 1000
        bucket = MoneyBucket(user_id=uid,wallet_id=wallet.id,project_id=rows[2].project_id,name='Materials',purpose='project',allocated_amount=200)
        db.session.add(bucket)
        db.session.commit()
        plan = cash_plan(uid,today=date(2026,1,31))
        assert plan['available'] == 700
        assert plan['project_reserve'] == 100


def test_sinking_fund_schedule_and_invalid_amounts():
    assert funding_schedule(1200,200,date(2026,3,2),date(2026,1,1))['monthly_required'] == 500
    assert funding_schedule(100,100,date(2026,1,1),date(2026,1,2))['status'] == 'funded'
    assert funding_schedule(100,0,date(2026,1,1),date(2026,1,2))['status'] == 'overdue'
    for value in ('nan','Infinity','-Infinity','abc'):
        with pytest.raises(ValueError):
            money(value)
    schedule=funding_schedule(140,0,date(2026,1,15),date(2026,1,1),'weekly')
    assert schedule['periodic_required']==70
    assert funding_schedule(100,0,date(2026,2,1),date(2026,1,20),'monthly',date(2026,1,1))['status']=='behind'


def test_planning_page_and_preferences(app, db):
    with app.app_context():
        uid, rows = _seed(db)
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        assert client.get('/finance/planning').status_code == 200
        with client.session_transaction() as session:
            token = session['finance_csrf']
        assert client.post('/finance/planning/preferences',data={'csrf_token':token,'wallet_ids':'9999'}).status_code == 400
        assert client.post('/finance/planning/preferences',data={'csrf_token':token}).status_code == 302
        assert client.get('/finance/planning?format=json').json['cash'] == 0


def test_personal_bucket_cannot_use_project_money_and_project_bills_are_separate(app,db):
    from app.finance_trade import issue_document
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=300
        bucket=MoneyBucket(user_id=uid,wallet_id=wallet.id,name='Personal savings',purpose='custom')
        db.session.add(bucket)
        db.session.commit()
        with pytest.raises(ValueError,match='scope'):
            move_bucket(uid,bucket.id,1,'Cannot spend the project reserve')
        db.session.rollback()
        project_id=rows[2].project_id
        issue_document(uid,dict(kind='bill',counterparty='Project supplier',currency='GHS',project_id=project_id,issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Materials',quantity=1,unit_price=100)])
        db.session.commit()
        plan=cash_plan(uid,date(2026,1,1))
        assert plan['project_reserve']==300
        assert plan['payables']==0
        assert plan['available']==0


def test_unclassified_income_is_not_personal_spendable_money(app,db):
    from app.models import Expense,TransactionClassification
    from datetime import datetime
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=1000
        row=Expense(user_id=uid,wallet_id=wallet.id,category_id=rows[4].category_id,description='Unknown project receipt',amount=100,transaction_type='income',date=datetime(2026,1,1))
        db.session.add(row)
        db.session.commit()
        assert cash_plan(uid)['unclassified_reserve']==100
        assert cash_plan(uid)['available']==600
        row.scope_decision=TransactionClassification(user_id=uid,scope='personal')
        db.session.commit()
        assert cash_plan(uid)['unclassified_reserve']==0
        assert cash_plan(uid)['available']==700
