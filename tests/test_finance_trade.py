from datetime import date,datetime
from decimal import Decimal
import pytest
from app.finance_trade import issue_document,pay_document,aging_report,accrual_report
from app.finance import summarize
from app.models import Expense,TradePayment,TradeDocument
from test_finance_scopes import _seed


def invoice(uid,project_id=None,kind='invoice'):
    return issue_document(uid,dict(kind=kind,counterparty='Customer',currency='GHS',issue_date='2026-01-01',due_date='2026-01-15',project_id=project_id),
                          [dict(description='Services',quantity=2,unit_price=500)])


def test_partial_payment_idempotency_accrual_and_aging(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=100
        doc=invoice(uid,rows[2].project_id)
        db.session.commit()
        doc_id=doc.id
        payment=pay_document(uid,doc_id,wallet.id,400,'2026-01-10','payment-one')
        db.session.commit()
        assert wallet.balance==500
        assert db.session.get(TradeDocument,doc_id).outstanding==600
        assert summarize(uid,'projects').income==900
        report=accrual_report(uid,'projects',datetime(2026,1,1),datetime(2026,2,1))
        assert report['income']==1500  # Original project receipt + full invoice; receipt allocation excluded.
        duplicate=pay_document(uid,doc_id,wallet.id,400,'2026-01-10','payment-one')
        db.session.commit()
        assert duplicate.id==payment.id
        assert TradePayment.query.count()==1
        assert wallet.balance==500
        aging=aging_report(uid,'invoice',date(2026,2,1))
        assert aging['totals']['1–30']==600
        with pytest.raises(ValueError,match='outstanding'):
            pay_document(uid,doc_id,wallet.id,601,'2026-01-10','payment-two')
        db.session.rollback()


def test_supplier_bill_and_existing_transaction_match(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        doc=invoice(uid,kind='bill')
        wallet=rows[0].wallet
        wallet.balance=1000
        db.session.commit()
        pay_document(uid,doc.id,wallet.id,200,'2026-01-04','bill-payment')
        db.session.commit()
        assert wallet.balance==800
        assert accrual_report(uid,'personal')['expenses']==1025
        receipt=rows[0]
        doc2=invoice(uid)
        db.session.commit()
        pay_document(uid,doc2.id,None,100,'2026-01-01','matched-payment',receipt.id)
        db.session.commit()
        assert wallet.balance==800
        assert TradePayment.query.count()==2


def test_document_pages_and_invalid_lines(app,db):
    with app.app_context():
        uid,_=_seed(db)
        doc=invoice(uid)
        db.session.commit()
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        for path in ('/finance/documents','/finance/documents?kind=bill',f'/finance/documents/{doc.id}','/finance/basis-report'):
            assert client.get(path).status_code==200
        assert client.get('/finance/documents?kind=bad').status_code==400
        with pytest.raises(ValueError):
            issue_document(uid,dict(kind='invoice',counterparty='Name',issue_date='2026-01-01',due_date='2026-01-02'),[dict(description='x',quantity='nan',unit_price=10)])


def test_credits_and_reversals_are_audited_and_preserve_accrual_total(app,db):
    from app.finance_trade import credit_document,reverse_payment
    from app.financial_controls import LinkedFinancialRecordError
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=100
        doc=invoice(uid)
        db.session.commit()
        doc_id=doc.id
        payment=pay_document(uid,doc_id,wallet.id,400,'2026-01-10','original-payment')
        db.session.commit()
        payment_id=payment.id
        expense_id=payment.expense_id
        credit_document(uid,doc_id,100,'Agreed discount')
        db.session.commit()
        assert db.session.get(TradeDocument,doc_id).outstanding==500
        reverse_payment(uid,payment_id,'2026-01-11','Incorrect payment')
        db.session.commit()
        assert wallet.balance==100
        assert db.session.get(TradeDocument,doc_id).outstanding==900
        assert accrual_report(uid,'personal')['income']==1000  # Salary 100 + invoice 900.
        reverse_payment(uid,payment_id,'2026-01-11','Retry')
        db.session.commit()
        assert wallet.balance==100
        db.session.get(Expense,expense_id).amount=999
        with pytest.raises(LinkedFinancialRecordError):
            db.session.commit()
        db.session.rollback()
