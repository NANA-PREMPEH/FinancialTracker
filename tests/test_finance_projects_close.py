from datetime import datetime
from decimal import Decimal
import pytest
from app.finance_close import close_preview
from app.finance_projects import project_performance
from app.financial_controls import LinkedFinancialRecordError
from app.models import AuditLog,BankReconciliation,ProjectBudgetLine,TransactionClassification,FinancialPeriod
from test_finance_scopes import _seed


def test_project_cost_budgets_and_realized_profit(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        project_id=rows[2].project_id
        db.session.add(ProjectBudgetLine(user_id=uid,project_id=project_id,category_id=rows[3].category_id,amount=150,warning_percent=90,is_overhead=True))
        db.session.commit()
        result=project_performance(uid,project_id)
        assert result['realized_profit']==300
        assert result['overheads']==200
        assert result['direct_costs']==0
        assert result['budgets'][0]['variance']==-50
        assert result['budgets'][0]['warning']
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/projects').status_code==200


def test_guided_close_requires_review_and_persists_evidence(app,db):
    import json
    with app.app_context():
        uid,rows=_seed(db)
        assert not close_preview(uid,'2026-01')['can_close']
        db.session.add(TransactionClassification(user_id=uid,expense_id=rows[4].id,scope='personal'))
        db.session.add(BankReconciliation(user_id=uid,wallet_id=rows[0].wallet_id,date=datetime(2026,1,31),statement_balance=0,reconciled_balance=0,status='reconciled'))
        db.session.commit()
        assert close_preview(uid,'2026-01')['can_close']
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/monthly-close?month=2026-01').status_code==200
        with client.session_transaction() as session:
            token=session['finance_csrf']
        data=dict(month='2026-01',guided='1',action='close',reason='Reviewed',csrf_token=token)
        assert client.post('/finance/periods',data=data).status_code==409
        data.update({key:'yes' for key in ('review_wallets','review_classifications','review_documents','review_projects','review_adjustments')})
        assert client.post('/finance/periods',data=data).status_code==302
        log=AuditLog.query.filter_by(table_name='financial_period',action='close').one()
        assert json.loads(log.details)['metadata']['month']=='2026-01'
        log.details='tampered'
        with pytest.raises(LinkedFinancialRecordError):
            db.session.commit()
        db.session.rollback()
