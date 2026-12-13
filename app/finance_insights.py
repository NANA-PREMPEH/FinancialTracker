"""Explainable personal planning and period comparisons."""
from datetime import datetime, timedelta
import math
from dateutil.relativedelta import relativedelta
from .finance import summarize
from .finance_planning import cash_plan, funding_schedule
from .models import Budget, Goal, NetWorthSnapshot


def goal_feasibility(user_id, contribution=None, today=None):
    today = today or datetime.utcnow()
    history = summarize(user_id,'personal',today-relativedelta(months=3),today)
    monthly_capacity = max(history.result/3,0) if contribution is None else float(contribution)
    if not math.isfinite(monthly_capacity) or monthly_capacity<0:
        raise ValueError('Contribution must be finite and nonnegative.')
    available = cash_plan(user_id,today.date())['available']
    goals=[]
    for goal in Goal.query.filter_by(user_id=user_id,is_completed=False).order_by(Goal.priority,Goal.id):
        schedule=funding_schedule(goal.target_amount,goal.current_amount or 0,goal.deadline.date() if goal.deadline else None,today.date())
        months=math.ceil(schedule['shortfall']/monthly_capacity) if monthly_capacity else None
        goals.append(dict(id=goal.id,name=goal.name,contribution=monthly_capacity,
            completion=(today+relativedelta(months=months)).date().isoformat() if months is not None and months<=1200 else None,
            available_after_contribution=available-monthly_capacity,**schedule))
    return dict(currency='GHS',monthly_capacity=monthly_capacity,available=available,goals=goals,
                assumption='Each goal is modeled independently using the same monthly capacity; contributions across goals must share that capacity.')


def financial_health(user_id,today=None):
    today=today or datetime.utcnow()
    history=summarize(user_id,'personal',today-relativedelta(months=3),today)
    plan=cash_plan(user_id,today.date())
    monthly_income=history.income/3
    monthly_spending=history.expenses/3
    components=[]
    def component(name,value,explanation):
        components.append(dict(name=name,score=round(max(0,min(100,value)),1) if value is not None else None,explanation=explanation))
    savings=history.result/history.income if history.income else None
    component('Savings',savings/.2*100 if savings is not None else None,'A 20% personal savings rate reaches 100; negative savings scores 0.')
    debt_ratio=plan['debt_payments']/monthly_income if monthly_income else None
    component('Debt payments',(1-debt_ratio/.4)*100 if debt_ratio is not None else None,'Monthly minimum payments at 40% or more of income score 0; no payments scores 100.')
    component('Liquidity',max(plan['available'],0)/(monthly_spending*3)*100 if monthly_spending else None,'Three months of operating spending in available cash reaches 100.')
    component('Emergency coverage',plan['emergency_months']/6*100 if plan['emergency_months'] is not None else None,'Six months of essential spending in emergency buckets reaches 100.')
    budgets=Budget.query.filter_by(user_id=user_id,is_active=True).all()
    budget_scores=[]
    for budget in budgets:
        if budget.amount<=0 or budget.start_date>today:
            continue
        spent=budget.spent
        budget_scores.append(max(0,100-max(spent/float(budget.amount)-1,0)*100))
    component('Budget adherence',sum(budget_scores)/len(budget_scores) if budget_scores else None,'Within-budget periods score 100; overspending reduces the score proportionally.')
    snapshots=NetWorthSnapshot.query.filter_by(user_id=user_id).order_by(NetWorthSnapshot.date.desc()).limit(2).all()
    trend=None
    if len(snapshots)==2:
        difference=float(snapshots[0].net_worth)-float(snapshots[1].net_worth)
        trend=100 if difference>0 else (50 if difference==0 else 0)
    component('Net-worth trend',trend,'Increasing net worth scores 100, unchanged 50, decreasing 0; two snapshots are required.')
    scores=[c['score'] for c in components if c['score'] is not None]
    return dict(score=round(sum(scores)/len(scores),1) if scores else None,components=components,coverage=f'{len(scores)} of 6 components available',method='Equal weight across available components; missing data is excluded.')


def variance_report(user_id,scope,start,end,materiality=0):
    materiality=float(materiality)
    if not math.isfinite(materiality) or materiality<0:
        raise ValueError('Materiality must be finite and nonnegative.')
    previous_start=start-relativedelta(months=1)
    previous_end=end-relativedelta(months=1)
    current=summarize(user_id,scope,start,end)
    previous=summarize(user_id,scope,previous_start,previous_end)
    prior_year=summarize(user_id,scope,start-relativedelta(years=1),end-relativedelta(years=1))
    categories={}
    for summary,key in ((current,'current'),(previous,'previous'),(prior_year,'prior_year')):
        for row in summary.expense_transactions:
            category=categories.setdefault(row.category_id,dict(id=row.category_id,name=row.category.name,current=0.,previous=0.,prior_year=0.,transactions=[]))
            category[key]+=summary.converted_amounts[row.id]
            if key=='current':
                category['transactions'].append(dict(id=row.id,description=row.description,amount=summary.converted_amounts[row.id]))
    budget_rows=[]
    if scope!='projects' and scope!='unclassified':
        personal=current if scope=='personal' else summarize(user_id,'personal',start,end)
        days=(end-start).days
        for budget in Budget.query.filter_by(user_id=user_id,is_active=True):
            if budget.start_date>=end:
                continue
            if budget.period=='weekly':
                expected=float(budget.amount)*days/7
            elif budget.period=='yearly':
                year_start=datetime(start.year,1,1)
                expected=float(budget.amount)*days/(datetime(start.year+1,1,1)-year_start).days
            else:
                expected=float(budget.amount)
            actual=sum(personal.converted_amounts[row.id] for row in personal.expense_transactions if row.category_id==budget.category_id)
            budget_rows.append(dict(id=budget.id,category=budget.category.name,period=budget.period,budget=round(expected,2),actual=actual,variance=round(expected-actual,2)))
    return dict(current=current.as_dict(),previous=previous.as_dict(),prior_year=prior_year.as_dict(),
                budgets=budget_rows,
                materiality=materiality,categories=[dict(c,change=c['current']-c['previous'],year_change=c['current']-c['prior_year']) for c in categories.values() if max(abs(c['current']-c['previous']),abs(c['current']-c['prior_year']))>=materiality])
