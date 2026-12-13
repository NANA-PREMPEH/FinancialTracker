from datetime import date, datetime
from copy import deepcopy
import pytest
from app.finance_forecasting import debt_schedule, forecast, occurrence_dates
from app.models import RecurringTransaction
from test_finance_scopes import _seed


def test_month_end_recurrence_keeps_anchor():
    assert list(occurrence_dates(date(2026,1,31),'monthly',date(2026,4,30))) == [date(2026,1,31),date(2026,2,28),date(2026,3,31),date(2026,4,30)]


def test_debt_payoff_exact_zero_interest_and_no_mutation():
    debts=[dict(id=1,name='Loan',balance=1000,minimum=100,rate=0)]
    original=deepcopy(debts)
    assert debt_schedule(debts)['months']==10
    assert debt_schedule(debts,extra=100)['months']==5
    assert debt_schedule(debts,extra=100)['schedule'][-1]['remaining']==0
    assert debts==original


def test_avalanche_saves_interest_and_infeasible_payments_are_visible():
    debts=[dict(id=1,balance=1000,minimum=30,rate=30),dict(id=2,balance=500,minimum=30,rate=5)]
    avalanche=debt_schedule(debts,100,'avalanche')
    snowball=debt_schedule(debts,100,'snowball')
    assert avalanche['paid_off'] and snowball['paid_off']
    assert avalanche['interest'] < snowball['interest']
    assert not debt_schedule([dict(balance=1000,minimum=1,rate=30)])['paid_off']
    with pytest.raises(ValueError):
        debt_schedule(debts,-100)


def test_scenario_does_not_modify_cash_or_recurring_records(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        wallet=rows[0].wallet
        wallet.balance=100
        recurring=RecurringTransaction(user_id=uid,wallet_id=wallet.id,category_id=rows[0].category_id,
            amount=1000,description='Salary',transaction_type='income',frequency='monthly',start_date=datetime(2026,1,31))
        db.session.add(recurring)
        db.session.commit()
        baseline=forecast(uid,30,today=date(2026,1,30))
        scenario=forecast(uid,30,today=date(2026,1,30),scenario=dict(one_time_expense=200,income_change_percent=-50,income_delay_days=2))
        assert baseline['closing']==2100
        assert scenario['closing']==400  # Feb 28 receipt moves beyond the horizon.
        assert scenario['first_shortfall']=='2026-01-30'
        assert wallet.balance==100 and recurring.amount==1000
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        assert client.get('/finance/forecast').status_code==200
        assert client.get('/finance/debt-plan').status_code==200
        assert client.get('/finance/forecast?days=999999').status_code==400


def test_loan_and_savings_scenario_net_worth_effect(app,db):
    with app.app_context():
        uid,_=_seed(db)
        baseline=forecast(uid,30,today=date(2026,1,31))
        modeled=forecast(uid,30,today=date(2026,1,31),scenario=dict(loan_amount=1200,loan_annual_rate=0,loan_months=12,monthly_savings_transfer=100,additional_monthly_expense=50))
        assert modeled['scenario_loan_balance']==1100
        assert modeled['scenario_savings_assets']==100
        delta=modeled['closing']-baseline['closing']+modeled['scenario_savings_assets']-modeled['scenario_loan_balance']
        assert delta==-50
        assert modeled['scenario_interest']==0


def test_equipment_retained_value_and_debt_export(app,db):
    with app.app_context():
        uid,_=_seed(db)
        modeled=forecast(uid,30,today=date(2026,1,1),scenario=dict(one_time_expense=1000,retained_asset_value=800))
        assert modeled['closing']==-1000
        assert modeled['scenario_retained_asset']==800
        with pytest.raises(ValueError,match='Retained'):
            forecast(uid,30,scenario=dict(one_time_expense=100,retained_asset_value=101))
        client=app.test_client()
        with client.session_transaction() as session:
            session['_user_id']=str(uid)
        exported=client.get('/finance/debt-plan?format=csv')
        assert exported.status_code==200
        assert b'Estimated date' in exported.data


def test_projected_personal_availability_excludes_project_receipts(app,db):
    from app.finance_trade import issue_document
    with app.app_context():
        uid,rows=_seed(db)
        rows[0].wallet.balance=1000
        issue_document(uid,dict(kind='invoice',counterparty='Project customer',currency='GHS',project_id=rows[2].project_id,issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Work',quantity=1,unit_price=500)])
        db.session.commit()
        result=forecast(uid,30,today=date(2026,1,1))
        assert result['closing']==1500
        assert result['personal_available_closing']==700
        modeled=forecast(uid,30,today=date(2026,1,1),scenario=dict(one_time_expense=100))
        assert modeled['personal_available_closing']==600
