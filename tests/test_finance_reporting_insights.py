from datetime import datetime
from io import BytesIO, StringIO
import csv
import pytest
from openpyxl import load_workbook
from app.finance_insights import goal_feasibility, financial_health, variance_report
from app.models import ApiKey, Goal, User, Wallet, Expense, AuditLog
from test_finance_scopes import _seed


def test_wallet_currency_filters_match_exports_api_and_saved_reports(app,db):
    from app.models import Expense,SavedFinancialReport
    with app.app_context():
        uid,rows=_seed(db)
        extra=Wallet(user_id=uid,name='Separate cash',currency='GHS',balance=1000)
        db.session.add(extra)
        db.session.flush()
        db.session.add(Expense(user_id=uid,wallet_id=extra.id,category_id=rows[1].category_id,amount=999,description='Other wallet spending',transaction_type='expense',date=datetime(2026,1,1)))
        key=ApiKey(user_id=uid,name='Report filters',permissions='read',is_active=True)
        key.set_key('report-filter-test')
        db.session.add(key)
        db.session.commit()
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        query=f'wallet_id={rows[0].wallet_id}&currency=GHS&scope=personal'
        assert client.get('/finance/reports?'+query).status_code==200
        csv=client.get('/export/csv?'+query)
        assert b'Other wallet spending' not in csv.data
        summary=client.get('/api/v1/summary?'+query,headers={'X-API-Key':'report-filter-test'}).json['data']
        assert summary['total_income']==100 and summary['total_expense']==25
        assert client.get('/export/csv?wallet_id=99999').status_code==404
        assert client.get('/export/csv?currency=invalid').status_code==400
        with client.session_transaction() as session:
            token=session['finance_csrf']
        assert client.post('/finance/reports/save',data=dict(csrf_token=token,name='One wallet',wallet_id=rows[0].wallet_id,currency='GHS')).status_code==302
        assert SavedFinancialReport.query.one().filters['currency']=='GHS'


def test_export_summary_matches_analytics_and_filters(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        rows[0].description='=UNTRUSTED()'
        db.session.commit()
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        response=client.get('/export/csv?scope=personal')
        assert response.status_code==200
        exported=list(csv.DictReader(StringIO(response.data.decode())))
        assert len(exported)==3
        assert next(r for r in exported if r['Type']=='income')['Description'].startswith("'=")
        assert sum(float(r['Amount (GHS)']) for r in exported if r['Type']=='expense')==25
        response=client.get('/export/excel?scope=projects')
        assert response.status_code==200
        book=load_workbook(BytesIO(response.data),data_only=True)
        assert book['Summary']['B3'].value==500
        assert book['Summary']['B4'].value==200
        assert client.get('/export/pdf?scope=personal').data.startswith(b'%PDF')
        assert client.get('/export/csv?start=invalid').status_code==400
        assert client.get('/analytics?scope=personal').status_code==200
        assert client.get('/').status_code==200


def test_goal_estimate_missing_health_data_and_variance(app,db):
    with app.app_context():
        uid,_=_seed(db)
        db.session.add(Goal(user_id=uid,name='Equipment',target_amount=1200,current_amount=200,deadline=datetime(2026,3,2)))
        db.session.commit()
        goals=goal_feasibility(uid,500,datetime(2026,1,1))
        assert goals['goals'][0]['completion']=='2026-03-01'
        assert goals['goals'][0]['shortfall']==1000
        with pytest.raises(ValueError):
            goal_feasibility(uid,'nan')
        health=financial_health(uid,datetime(2026,2,1))
        assert all(c['score'] is None or 0<=c['score']<=100 for c in health['components'])
        assert next(c for c in health['components'] if c['name']=='Net-worth trend')['score'] is None
        report=variance_report(uid,'personal',datetime(2026,1,1),datetime(2026,2,1))
        assert report['current']['expenses']==25
        assert report['categories'][0]['change']==25
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/insights').status_code==200


def test_api_rejects_foreign_wallet_and_requires_project(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        other=User(email='foreign@example.com',name='Foreign',password_hash='unused')
        db.session.add(other)
        db.session.flush()
        foreign=Wallet(user_id=other.id,name='Foreign wallet',currency='GHS',balance=100)
        key=ApiKey(user_id=uid,name='Test',permissions='read,write_transactions',is_active=True)
        key.set_key('financial-api-test')
        db.session.add_all([foreign,key])
        db.session.commit()
        client=app.test_client()
        headers={'X-API-Key':'financial-api-test'}
        payload=dict(amount=10,wallet_id=foreign.id,category_id=rows[0].category_id,description='Attempt')
        assert client.post('/api/v1/transactions',json=payload,headers=headers).status_code==400
        payload.update(wallet_id=rows[0].wallet_id,financial_scope='projects')
        assert client.post('/api/v1/transactions',json=payload,headers=headers).status_code==400
        payload['project_id']=rows[2].project_id
        response=client.post('/api/v1/transactions',json=payload,headers=headers)
        assert response.status_code==201
        assert response.json['data']['financial_scope']=='projects'
        transaction_id=response.json['data']['id']
        assert AuditLog.query.filter_by(record_id=transaction_id,action='create').count()==1
        assert db.session.get(Wallet,foreign.id).balance==100
