from datetime import datetime
import pytest
from app.finance_reconciliation import stage_statement,match_line,reconciliation_status
from app.models import Expense,StatementImport
from test_finance_scopes import _seed


def test_staging_dedup_matching_and_balances(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=100
        content=b'Date,Description,Amount\n2026-01-01,Salary,100\n2026-01-02,Lunch,-25\n'
        statement=stage_statement(uid,wallet.id,'test.csv',content,25,100,'2026-01-01','2026-01-02')
        db.session.commit()
        assert wallet.balance==100
        assert stage_statement(uid,wallet.id,'test.csv',content,25,100,'2026-01-01','2026-01-02').id==statement.id
        assert StatementImport.query.count()==1
        match_line(uid,statement.lines[0].id,[rows[0].id])
        match_line(uid,statement.lines[1].id,[rows[1].id])
        db.session.commit()
        # Later project and transfer records belong to this fixture's wallet;
        # set its current balance to the actual end balance plus later activity.
        wallet.balance=340  # +500 -200 -10 -50 after Jan 2.
        db.session.commit()
        status=reconciliation_status(statement)
        assert status['can_close']
        assert status['ledger_balance']==100
        assert status['statement_difference']==0
        with pytest.raises(ValueError):
            match_line(uid,statement.lines[0].id,[rows[0].id])


def test_split_match_rejects_wrong_totals_and_foreign_transactions(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        statement=stage_statement(uid,rows[0].wallet_id,'split.csv',b'Date,Description,Amount\n2026-01-02,Combined expenses,-35\n',100,65,'2026-01-01','2026-01-31')
        db.session.commit()
        with pytest.raises(ValueError,match='total'):
            match_line(uid,statement.lines[0].id,[rows[1].id])
        db.session.rollback()
        match_line(uid,statement.lines[0].id,[rows[1].id,rows[4].id])
        db.session.commit()
        assert len(statement.lines[0].matches)==2
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/reconciliation').status_code==200
        assert client.get(f'/finance/reconciliation/{statement.id}').status_code==200


def test_invalid_statement_fails_before_writing(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        with pytest.raises(ValueError):
            stage_statement(uid,rows[0].wallet_id,'bad.csv',b'Date,Description,Amount\n2026-01-01,Invalid,nan\n',0,0,'2026-01-01','2026-01-31')
        assert StatementImport.query.count()==0
