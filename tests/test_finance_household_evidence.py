from io import BytesIO
from datetime import datetime
import pytest
from app.models import User, Wallet, WalletShare, Category, Expense
from app.finance_household import household_report
from app.finance_trade import issue_document
from test_finance_scopes import _seed


def test_household_requires_accepted_share_and_revocation_is_immediate(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        other=User(name='Household member',email='member@example.com',password_hash='unused')
        db.session.add(other)
        db.session.flush()
        wallet=Wallet(user_id=other.id,name='Shared groceries',currency='GHS',balance=500)
        private=Wallet(user_id=other.id,name='Private cash',currency='GHS',balance=900)
        category=Category(user_id=other.id,name='Groceries')
        db.session.add_all([wallet,private,category])
        db.session.flush()
        for w in (wallet,private):
            db.session.add(Expense(user_id=other.id,wallet_id=w.id,category_id=category.id,description=w.name,amount=40,transaction_type='expense',date=datetime(2026,1,1)))
        share=WalletShare(wallet_id=wallet.id,owner_id=other.id,shared_with_id=uid,permission='view',accepted=False)
        db.session.add(share)
        db.session.commit()
        assert all(not w['shared'] for w in household_report(uid)['wallets'])
        share.accepted=True
        db.session.commit()
        report=household_report(uid)
        assert sum(w['shared'] for w in report['wallets'])==1
        assert [r['description'] for r in report['transactions'] if r['shared']]==['Shared groceries']
        assert 'Private cash' not in str(report)
        db.session.delete(share)
        db.session.commit()
        assert all(not w['shared'] for w in household_report(uid)['wallets'])


def test_private_document_attachment_validation_and_ownership(app,db,tmp_path,monkeypatch):
    monkeypatch.setattr(app,'instance_path',str(tmp_path))
    with app.app_context():
        uid,_=_seed(db)
        document=issue_document(uid,dict(kind='bill',counterparty='Supplier',currency='GHS',issue_date='2026-01-01',due_date='2026-01-02'),[dict(description='Equipment',quantity=1,unit_price=200)])
        db.session.commit()
        path=f'/finance/documents/{document.id}/attachment'
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
            session['finance_csrf']='evidence-test-token'
        assert client.post(path,data={'csrf_token':'evidence-test-token','file':(BytesIO(b'<script>bad</script>'),'fake.pdf')}).status_code==400
        content=b'%PDF-1.4\nprivate supplier evidence'
        assert client.post(path,data={'csrf_token':'evidence-test-token','file':(BytesIO(content),'supplier.pdf')}).status_code==302
        response=client.get(path)
        assert response.status_code==200 and response.data==content
        assert 'attachment' in response.headers['Content-Disposition']
        response.close()
        other=User(name='Other',email='other-evidence@example.com',password_hash='unused')
        db.session.add(other)
        db.session.commit()
        with client.session_transaction() as session:
            session['_user_id']=str(other.id)
        from flask import g
        g.pop('_login_user',None)  # The surrounding test app context survives requests.
        assert client.get(path).status_code==404
        assert client.post(path,data={'csrf_token':'evidence-test-token','file':(BytesIO(content),'replacement.pdf')}).status_code==404


def test_missing_exchange_quote_fails_explicitly(app,db,monkeypatch):
    from app.utils import get_exchange_rate,MissingExchangeRateError
    import requests
    def offline(*args,**kwargs):
        raise requests.ConnectionError('offline')
    monkeypatch.setattr(requests,'get',offline)
    with app.app_context(),pytest.raises(MissingExchangeRateError):
        get_exchange_rate('USD','GHS')


def test_invoice_rounding_sums_displayed_lines(app,db):
    with app.app_context():
        uid,_=_seed(db)
        document=issue_document(uid,dict(kind='invoice',counterparty='Customer',currency='GHS',issue_date='2026-01-01',due_date='2026-01-02'),[dict(description='Fractional',quantity=1,unit_price='0.335')]*3)
        assert float(document.total)==1.02


def test_financial_archive_is_owned_and_legacy_restore_preserves_evidence(app,db):
    from app.finance_archive import financial_archive,assert_legacy_restore_safe
    from app.models import MoneyBucket
    with app.app_context():
        uid,rows=_seed(db)
        db.session.add(MoneyBucket(user_id=uid,wallet_id=rows[0].wallet_id,name='Protected reserve'))
        db.session.commit()
        archive=financial_archive(uid)
        assert len(archive['money_bucket'])==1
        assert len(archive['transaction_evidence'])==len(rows)
        with pytest.raises(ValueError,match='advanced financial records'):
            assert_legacy_restore_safe(uid,{})
        assert MoneyBucket.query.count()==1


def test_budget_api_rejects_nonfinite_amounts_and_foreign_categories(app,db):
    from app.models import ApiKey,Budget
    with app.app_context():
        uid,rows=_seed(db)
        key=ApiKey(user_id=uid,name='Budget validation',permissions='read,write_budgets',is_active=True)
        key.set_key('budget-validation-key')
        db.session.add(key)
        db.session.commit()
        client=app.test_client()
        headers={'X-API-Key':'budget-validation-key'}
        for amount in ('nan','Infinity','-1','0','invalid'):
            assert client.post('/api/v1/budgets',json={'category_id':rows[0].category_id,'amount':amount},headers=headers).status_code==400
        assert client.post('/api/v1/budgets',json={'category_id':99999,'amount':100},headers=headers).status_code==404
        assert client.post('/api/v1/budgets',json={'category_id':rows[0].category_id,'amount':100,'period':'daily'},headers=headers).status_code==400
        assert Budget.query.count()==0
        assert client.post('/api/v1/budgets',json={'category_id':rows[0].category_id,'amount':'100.005'},headers=headers).status_code==201
        assert Budget.query.one().amount==100.01


def test_variance_materiality_hides_immaterial_changes(app,db):
    from app.finance_insights import variance_report
    with app.app_context():
        uid,_=_seed(db)
        result=variance_report(uid,'personal',datetime(2026,1,1),datetime(2026,2,1),materiality=26)
        assert result['categories']==[]
        with pytest.raises(ValueError):
            variance_report(uid,'personal',datetime(2026,1,1),datetime(2026,2,1),materiality='nan')
