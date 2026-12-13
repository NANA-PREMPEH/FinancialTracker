import json
from app.automation_engine import execute_rules
from app.models import AuditLog,AutomationRule,Expense,Notification
from test_finance_scopes import _seed


def test_suggestion_apply_undo_and_automatic_tags(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        db.session.add_all([
            AutomationRule(user_id=uid,name='Tag',trigger_type='transaction_created',condition="description contains 'rule test'",action_type='add_tags',action_params=json.dumps({'tags':'reviewed','mode':'auto'})),
            AutomationRule(user_id=uid,name='Project',trigger_type='transaction_created',condition="description contains 'rule test'",action_type='assign_project',action_params=json.dumps({'project_id':rows[2].project_id,'mode':'suggest'}))])
        db.session.commit()
        expense=Expense(user_id=uid,wallet_id=rows[0].wallet_id,category_id=rows[0].category_id,amount=10,description='Rule test',transaction_type='expense')
        db.session.add(expense)
        db.session.commit()
        assert expense.tags=='reviewed'
        assert expense.project_id is None
        suggestion=AuditLog.query.filter_by(user_id=uid,record_id=expense.id,action='automation_suggestion').one()
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/rule-review').status_code==200
        with client.session_transaction() as session:
            token=session['finance_csrf']
        assert client.post(f'/finance/rule-review/{suggestion.id}',data={'csrf_token':token,'action':'apply'}).status_code==302
        db.session.refresh(expense)
        assert expense.project_id==rows[2].project_id
        review=AuditLog.query.filter_by(user_id=uid,action='rule_review',record_id=suggestion.id).one()
        assert client.post(f'/finance/rule-review/{review.id}/undo',data={'csrf_token':token}).status_code==302
        db.session.refresh(expense)
        assert expense.project_id is None
        assert expense.tags=='reviewed'


def test_rule_test_never_sends_external_requests_or_notifications(app,db,monkeypatch):
    with app.app_context():
        uid,_=_seed(db)
        db.session.add(AutomationRule(user_id=uid,name='Notify',trigger_type='transaction_created',condition='any',action_type='send_notification',action_params='{}'))
        db.session.add(AutomationRule(user_id=uid,name='Webhook',trigger_type='transaction_created',condition='any',action_type='call_webhook',action_params='{}'))
        db.session.commit()
        calls=[]
        monkeypatch.setattr('app.automation_engine.http_requests.post',lambda *a,**kw:calls.append(kw))
        with app.test_request_context('/automation/test'):
            result=execute_rules('transaction_created',{'amount':100},uid,dry_run=True)
        assert len(result)==2
        assert all(row['result'].startswith('Would execute') for row in result)
        assert not calls
        assert Notification.query.count()==0


def test_automatic_project_rule_preserves_explicit_personal_choice(app,db):
    from app.models import TransactionClassification
    with app.app_context():
        uid,rows=_seed(db)
        rule=AutomationRule(user_id=uid,name='Project default',trigger_type='transaction_created',condition='any',action_type='assign_project',action_params=json.dumps({'project_id':rows[2].project_id,'mode':'auto'}))
        db.session.add(rule)
        db.session.commit()
        expense=Expense(user_id=uid,wallet_id=rows[0].wallet_id,category_id=rows[1].category_id,description='Explicit personal expense',amount=5,transaction_type='expense')
        expense.scope_decision=TransactionClassification(user_id=uid,scope='personal')
        db.session.add(expense)
        db.session.commit()
        assert expense.project_id is None
        assert AuditLog.query.filter_by(action='automation_suggestion',record_id=expense.id).count()==1


def test_bulk_review_applies_selected_suggestions_once(app, db):
    with app.app_context():
        uid, expenses = _seed(db)
        suggestions = [AuditLog(user_id=uid, record_id=row.id, table_name='expense',
                                action='automation_suggestion',
                                details=json.dumps({'after': {'changes': {'tags': 'reviewed'}}}))
                       for row in expenses[:2]]
        db.session.add_all(suggestions)
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        assert b'Apply selected' in client.get('/finance/rule-review').data
        with client.session_transaction() as session:
            token = session['finance_csrf']
        data = {'csrf_token': token, 'suggestion_id': [str(item.id) for item in suggestions]}
        for _ in range(2):
            assert client.post('/finance/rule-review/bulk', data=data).status_code == 302
        assert AuditLog.query.filter_by(user_id=uid, action='rule_review').count() == 2
        assert all(row.tags == 'reviewed' for row in expenses[:2])
