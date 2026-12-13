from app.models import User,MoneyBucket,Expense,TradeDocument
from app.finance_trade import issue_document,pay_document
from test_finance_scopes import _seed


def test_account_erasure_removes_financial_extension_dependencies(app,db):
    from app.routes_backup import _delete_all_user_data
    with app.app_context():
        uid,rows=_seed(db)
        document=issue_document(uid,dict(kind='invoice',counterparty='Customer',currency='GHS',issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Work',quantity=1,unit_price=100)])
        db.session.commit()
        pay_document(uid,document.id,rows[0].wallet_id,25,'2026-01-03','erase-test')
        db.session.add(MoneyBucket(user_id=uid,wallet_id=rows[0].wallet_id,name='Reserve'))
        db.session.commit()
        _delete_all_user_data(uid)
        User.query.filter_by(id=uid).delete(synchronize_session=False)
        db.session.commit()
        assert User.query.count()==Expense.query.count()==TradeDocument.query.count()==MoneyBucket.query.count()==0


def test_project_budget_incurred_cost_includes_unpaid_bills_once(app,db):
    from app.models import ProjectBudgetLine
    from app.finance_projects import project_performance
    with app.app_context():
        uid,rows=_seed(db)
        project_id=rows[2].project_id
        category_id=rows[3].category_id
        db.session.add(ProjectBudgetLine(user_id=uid,project_id=project_id,category_id=category_id,amount=250,warning_percent=90))
        document=issue_document(uid,dict(kind='bill',counterparty='Supplier',currency='GHS',project_id=project_id,category_id=category_id,issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Materials',quantity=1,unit_price=100)])
        db.session.commit()
        pay_document(uid,document.id,rows[0].wallet_id,40,'2026-01-03','budget-bill-payment')
        db.session.commit()
        budget=project_performance(uid,project_id)['budgets'][0]
        assert budget['spent']==240
        assert budget['incurred']==300
        assert budget['committed']==60
        assert budget['warning']
