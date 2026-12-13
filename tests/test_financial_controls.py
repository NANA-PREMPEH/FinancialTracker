from datetime import datetime
import pytest

from app.financial_controls import ClosedPeriodError
from app.models import AuditLog, Expense, FinancialPeriod, TransactionClassification
from app.finance import summarize
from test_finance_scopes import _seed


def test_closed_period_prevents_edit_delete_and_backdating(app, db):
    with app.app_context():
        uid, rows = _seed(db)
        row_id = rows[0].id
        db.session.add(FinancialPeriod(user_id=uid, year=2026, month=1, status='closed'))
        db.session.commit()
        row = db.session.get(Expense, row_id)
        row.amount = 999
        with pytest.raises(ClosedPeriodError):
            db.session.commit()
        db.session.rollback()
        row = db.session.get(Expense, row_id)
        assert row.amount == 100
        row.date = datetime(2026, 2, 1)
        with pytest.raises(ClosedPeriodError):
            db.session.commit()
        db.session.rollback()
        db.session.delete(db.session.get(Expense, row_id))
        with pytest.raises(ClosedPeriodError):
            db.session.commit()
        db.session.rollback()


def test_review_classification_preserves_cash_and_records_audit(app, db):
    with app.app_context():
        uid, rows = _seed(db)
        legacy_id = rows[4].id
        balance = rows[4].wallet.balance
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        assert client.get('/finance/review').status_code == 200
        with client.session_transaction() as session:
            token = session['finance_csrf']
        assert client.post(f'/finance/review/{legacy_id}', data={'scope': 'personal'}).status_code == 400
        response = client.post(f'/finance/review/{legacy_id}', data={'scope': 'personal', 'csrf_token': token})
        assert response.status_code == 302
        assert summarize(uid, 'personal').expenses == 35
        assert summarize(uid, 'unclassified').expenses == 0
        assert db.session.get(Expense, legacy_id).wallet.balance == balance
        assert AuditLog.query.filter_by(action='classify', record_id=legacy_id).count() == 1


def test_reopen_requires_reason_and_is_audited(app, db):
    with app.app_context():
        uid, _ = _seed(db)
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        client.get('/finance/review')
        with client.session_transaction() as session:
            token = session['finance_csrf']
        data = dict(month='2026-01', action='close', reason='Reconciled', csrf_token=token)
        assert client.post('/finance/periods', data=data).status_code == 409
        db.session.add(FinancialPeriod(user_id=uid,year=2026,month=1,status='closed'))
        db.session.commit()
        assert FinancialPeriod.query.filter_by(user_id=uid).one().status == 'closed'
        data.update(action='reopen', reason='')
        assert client.post('/finance/periods', data=data).status_code == 400
        data['reason'] = 'Correct misclassification'
        assert client.post('/finance/periods', data=data).status_code == 302
        assert FinancialPeriod.query.filter_by(user_id=uid).one().status == 'open'
        assert AuditLog.query.filter_by(action='reopen').count() == 1


def test_deleted_transaction_restoration_reapplies_wallet_effect_once(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet_id=rows[0].wallet_id
        expense_id=rows[1].id
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.post(f'/delete/{expense_id}').status_code==302
        from app.models import Wallet
        assert db.session.get(Wallet,wallet_id).balance==25
        audit=AuditLog.query.filter_by(user_id=uid,action='delete',table_name='expense',record_id=expense_id).one()
        assert client.get('/finance/review').status_code==200
        with client.session_transaction() as session:
            token=session['finance_csrf']
        assert client.post(f'/finance/restore/{audit.id}',data={'csrf_token':token,'reason':'Accidental deletion'}).status_code==302
        assert db.session.get(Wallet,wallet_id).balance==0
        assert client.post(f'/finance/restore/{audit.id}',data={'csrf_token':token}).status_code==302
        assert db.session.get(Wallet,wallet_id).balance==0
