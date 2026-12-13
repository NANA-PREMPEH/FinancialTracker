from datetime import datetime
from app.finance_findings import findings
from app.models import Expense,FinancialFindingState,SavedFinancialReport
from test_finance_scopes import _seed


def test_duplicate_findings_and_review_preserve_financial_records(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        row=rows[1]
        row.date=datetime.utcnow()
        duplicate=Expense(user_id=uid,wallet_id=row.wallet_id,category_id=row.category_id,amount=row.amount,description=row.description,date=row.date,transaction_type='expense')
        db.session.add(duplicate)
        db.session.commit()
        count=Expense.query.count()
        result=findings(uid)
        finding=next(f for f in result if f['key'].startswith('duplicate:'))
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/findings').status_code==200
        with client.session_transaction() as session:
            token=session['finance_csrf']
        assert client.post('/finance/findings',data={'csrf_token':token,'key':finding['key'],'status':'dismissed','reason':'Two legitimate purchases'}).status_code==302
        assert not any(f['key']==finding['key'] for f in findings(uid))
        assert Expense.query.count()==count
        assert FinancialFindingState.query.one().reason=='Two legitimate purchases'


def test_saved_report_filters_render_and_validate_ownership(app,db):
    with app.app_context():
        uid,_=_seed(db)
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/reports').status_code==200
        with client.session_transaction() as session:
            token=session['finance_csrf']
        response=client.post('/finance/reports/save',data={'csrf_token':token,'name':'Personal January','scope':'personal','start':'2026-01-01','end':'2026-02-01'})
        assert response.status_code==302
        assert client.get(response.location).status_code==200
        report=SavedFinancialReport.query.one()
        assert report.filters['scope']=='personal'
        assert client.post('/finance/reports/save',data={'csrf_token':token,'name':'Foreign','scope':'projects','project_id':'9999'}).status_code==404


def test_reminders_respect_preferences_and_do_not_repeat(app,db):
    from app.finance_findings import refresh_reminders
    from app.models import Notification,NotificationPreference
    with app.app_context():
        uid,rows=_seed(db)
        rows[0].wallet.balance=-100
        db.session.commit()
        first=refresh_reminders(uid)
        db.session.commit()
        assert first>=1
        assert refresh_reminders(uid)==0
        db.session.commit()
        db.session.add(NotificationPreference(user_id=uid,notification_type='cash_flow_warning',enabled=False))
        db.session.commit()
        assert not any(f['key'].startswith('cash-shortfall') for f in findings(uid))
        assert Notification.query.count()==first


def test_uniform_spending_has_no_amount_or_category_false_positives(app,db):
    from datetime import timedelta
    with app.app_context():
        uid,rows=_seed(db)
        today=datetime(2026,11,1)
        for index in range(6):
            db.session.add(Expense(user_id=uid,wallet_id=rows[0].wallet_id,category_id=rows[1].category_id,description='Regular service',amount=10+index%2,transaction_type='expense',date=today-timedelta(days=60-index*10)))
        db.session.commit()
        assert not any(f['key'].split(':')[0] in ('amount','category','recurring-increase') for f in findings(uid,today))
        db.session.add(Expense(user_id=uid,wallet_id=rows[0].wallet_id,category_id=rows[1].category_id,description='Regular service',amount=1000,transaction_type='expense',date=today))
        db.session.commit()
        assert any(f['key'].startswith('amount:') for f in findings(uid,today))
