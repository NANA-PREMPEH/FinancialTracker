"""Calculator contract tests for the current JSON endpoint and shared debt model."""
import pytest
from app.routes_calculator import calc_compound_interest,calc_loan_amortization,calc_savings_goal


def test_public_calculator_page_and_authenticated_computation(client):
    assert client.get('/calculator').status_code==200
    assert client.post('/calculator/compute',json={'type':'loan','principal':1000,'rate':0,'years':1}).status_code==302


@pytest.mark.parametrize('principal,rate,years,expected',[(1200,0,1,100),(2400,0,2,100),(200000,5,30,1073.64)])
def test_loan_payment_calculation(authenticated_client,principal,rate,years,expected):
    response=authenticated_client.post('/calculator/compute',json=dict(type='loan',principal=principal,rate=rate,years=years))
    assert response.status_code==200
    assert response.json['monthly_payment']==pytest.approx(expected,abs=.01)
    assert response.json['schedule'][-1]['balance']==0


@pytest.mark.parametrize('principal,monthly,rate,years,expected',[(1000,0,0,10,1000),(1000,100,0,2,3400),(1000,0,12,1,1126.83)])
def test_compound_growth(principal,monthly,rate,years,expected):
    result=calc_compound_interest(principal,monthly,rate,years)
    assert result['future_value']==pytest.approx(expected,abs=.01)


def test_savings_goal_uses_shortfall_and_deadline(authenticated_client):
    response=authenticated_client.post('/calculator/compute',json=dict(type='savings',target=12000,current=0,rate=0,years=1))
    assert response.status_code==200
    assert response.json['monthly_needed']==1000
    assert calc_savings_goal(1000,1000,0,1)['monthly_needed']==0


@pytest.mark.parametrize('changes',[{'principal':-1},{'principal':'nan'},{'rate':'Infinity'},{'rate':-5},{'years':0},{'years':1000000}])
def test_invalid_calculator_inputs_are_rejected(authenticated_client,changes):
    data=dict(type='compound',principal=1000,rate=5,years=10)
    data.update(changes)
    assert authenticated_client.post('/calculator/compute',json=data).status_code==400


def test_zero_principal_loan_is_invalid(authenticated_client):
    assert authenticated_client.post('/calculator/compute',json=dict(type='loan',principal=0,rate=5,years=1)).status_code==400


def test_calculator_unknown_type_and_invalid_body(authenticated_client):
    assert authenticated_client.post('/calculator/compute',json={'type':'unknown','years':1}).status_code==400
    assert authenticated_client.post('/calculator/compute',json=[]).status_code==400
