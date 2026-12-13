from datetime import datetime
from flask import Blueprint, Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from . import db
from .auditing import record_audit
from .finance_planning import cash_plan, money, move_bucket
from .models import BucketMovement, Category, MoneyBucket, PlanningPreference, Project, Wallet
from .routes_financial_controls import csrf_token, verify_csrf
from .finance_forecasting import forecast, debt_schedule
from .models import Creditor
from .utils import get_exchange_rate
from .finance_insights import goal_feasibility, financial_health, variance_report
from .finance import normalize_scope
from dateutil.relativedelta import relativedelta

planning_bp = Blueprint('planning', __name__)


@planning_bp.get('/finance/insights')
@login_required
def insights():
    try:
        goals=goal_feasibility(current_user.id,request.args.get('contribution'))
        start=datetime.strptime(request.args.get('month',datetime.utcnow().strftime('%Y-%m')),'%Y-%m')
    except ValueError as error:
        abort(400,str(error))
    health=financial_health(current_user.id)
    scope=normalize_scope(request.args.get('scope'))
    try:
        variance=variance_report(current_user.id,scope,start,start+relativedelta(months=1),request.args.get('materiality',0))
    except ValueError as error:
        abort(400,str(error))
    if request.args.get('format')=='json':
        return jsonify(goals=goals,health=health,variance=variance)
    return render_template('finance_insights.html',goals=goals,health=health,variance=variance,month=start.strftime('%Y-%m'),scope=scope)


@planning_bp.get('/finance/forecast')
@login_required
def forecast_page():
    try:
        days = int(request.args.get('days',90))
        scenario = {key:request.args.get(key,0) for key in ('income_change_percent','income_delay_days','one_time_expense','retained_asset_value','loan_amount','loan_annual_rate','additional_monthly_expense','monthly_savings_transfer')}
        scenario['loan_months']=request.args.get('loan_months',12)
        baseline = forecast(current_user.id,days)
        modeled = forecast(current_user.id,days,scenario=scenario)
        modeled['cash_change']=modeled['closing']-baseline['closing']
        modeled['net_worth_change']=modeled['cash_change']+modeled['scenario_savings_assets']+modeled['scenario_retained_asset']-modeled['scenario_loan_balance']
    except (ValueError,OverflowError) as error:
        abort(400,str(error))
    if request.args.get('format')=='json':
        return jsonify(baseline=baseline,scenario=modeled)
    return render_template('finance_forecast.html',baseline=baseline,modeled=modeled,scenario=scenario,days=days)


@planning_bp.get('/finance/debt-plan')
@login_required
def debt_plan():
    strategy=request.args.get('strategy','avalanche')
    extra=request.args.get('extra',0)
    debts=[]
    for debt in Creditor.query.filter(Creditor.user_id==current_user.id,Creditor.amount>0,Creditor.status!='paid_off'):
        rate=1 if debt.currency=='GHS' else get_exchange_rate(debt.currency or 'GHS','GHS')
        debts.append(dict(id=debt.id,name=debt.name,balance=float(debt.amount)*rate,minimum=float(debt.minimum_payment or 0)*rate,rate=debt.interest_rate or 0,priority=debt.priority or 3))
    try:
        result=debt_schedule(debts,extra,strategy)
        baseline=debt_schedule(debts,0,strategy)
    except ValueError as error:
        abort(400,str(error))
    for plan in (result,baseline):
        plan['payoff_date']=(datetime.utcnow().date()+relativedelta(months=plan['months'])).isoformat() if plan['paid_off'] else None
        for row in plan['schedule']:
            row['date']=(datetime.utcnow().date()+relativedelta(months=row['month'])).isoformat()
    if request.args.get('format')=='csv':
        import csv,io
        output=io.StringIO()
        writer=csv.writer(output)
        writer.writerow(['Month','Estimated date','Payment (GHS)','Interest (GHS)','Remaining (GHS)','Strategy'])
        for row in result['schedule']:
            writer.writerow([row['month'],row['date'],row['payment'],row['interest'],row['remaining'],strategy])
        return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=debt_schedule.csv'})
    if request.args.get('format')=='json':
        return jsonify(result=result,baseline=baseline,debts=debts)
    comparisons = {
        name: result if name == strategy else debt_schedule(debts, extra, name)
        for name in ('snowball', 'avalanche')
    }
    return render_template('finance_debt_plan.html',result=result,baseline=baseline,debts=debts,strategy=strategy,extra=extra,comparisons=comparisons)


@planning_bp.get('/finance/planning')
@login_required
def overview():
    plan = cash_plan(current_user.id)
    if request.args.get('format') == 'json':
        return jsonify(plan)
    return render_template('finance_planning.html', plan=plan, csrf_token=csrf_token(),
        wallets=Wallet.query.filter_by(user_id=current_user.id).all(),
        categories=Category.query.filter_by(user_id=current_user.id).order_by(Category.name).all(),
        projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),
        preferences=PlanningPreference.query.filter_by(user_id=current_user.id).first(),
        movements=BucketMovement.query.filter_by(user_id=current_user.id).order_by(BucketMovement.created_at.desc()).limit(50).all())


@planning_bp.post('/finance/buckets')
@login_required
def create_bucket():
    verify_csrf()
    wallet = Wallet.query.filter_by(id=request.form.get('wallet_id',type=int),user_id=current_user.id).first_or_404()
    project_id = request.form.get('project_id',type=int)
    if project_id:
        Project.query.filter_by(id=project_id,user_id=current_user.id).first_or_404()
    name = (request.form.get('name') or '').strip()
    purpose = request.form.get('purpose','custom')
    frequency=request.form.get('contribution_frequency','monthly')
    if frequency not in ('weekly','monthly','yearly'):
        abort(400,'Choose a weekly, monthly, or yearly contribution frequency.')
    if not name or len(name)>150 or purpose not in ('custom','emergency','sinking','tax','project'):
        abort(400,'Choose a name and valid bucket purpose.')
    try:
        target = money(request.form.get('target_amount','0'))
        due_date = datetime.strptime(request.form['due_date'],'%Y-%m-%d').date() if request.form.get('due_date') else None
        if target < 0:
            raise ValueError('Target cannot be negative.')
    except ValueError as error:
        abort(400,str(error))
    bucket = MoneyBucket(user_id=current_user.id,wallet_id=wallet.id,project_id=project_id,name=name,purpose=purpose,target_amount=target,due_date=due_date,contribution_frequency=frequency)
    db.session.add(bucket)
    db.session.flush()
    record_audit(current_user.id,'create','money_bucket',bucket.id,after={'name':name,'target':str(target)})
    db.session.commit()
    return redirect(url_for('planning.overview'))


@planning_bp.post('/finance/buckets/<int:bucket_id>/edit')
@login_required
def edit_bucket(bucket_id):
    verify_csrf()
    bucket=MoneyBucket.query.filter_by(id=bucket_id,user_id=current_user.id,archived=False).with_for_update().first_or_404()
    name=request.form.get('name','').strip()
    frequency=request.form.get('contribution_frequency','monthly')
    if not name or len(name)>150 or frequency not in ('weekly','monthly','yearly'):
        abort(400,'Enter a valid name and contribution frequency.')
    try:
        target=money(request.form.get('target_amount'))
        due=datetime.strptime(request.form['due_date'],'%Y-%m-%d').date() if request.form.get('due_date') else None
        if target<0:
            raise ValueError('Target cannot be negative.')
    except ValueError as error:
        abort(400,str(error))
    before=dict(name=bucket.name,target=str(bucket.target_amount),due=str(bucket.due_date),frequency=bucket.contribution_frequency)
    bucket.name,bucket.target_amount,bucket.due_date,bucket.contribution_frequency=name,target,due,frequency
    record_audit(current_user.id,'update','money_bucket',bucket.id,before,dict(name=name,target=str(target),due=str(due),frequency=frequency))
    db.session.commit()
    return redirect(url_for('planning.overview'))


@planning_bp.post('/finance/buckets/<int:bucket_id>/move')
@login_required
def allocate(bucket_id):
    verify_csrf()
    try:
        move_bucket(current_user.id,bucket_id,request.form.get('amount'),request.form.get('reason',''))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        flash(str(error),'error')
    return redirect(url_for('planning.overview'))


@planning_bp.post('/finance/buckets/<int:bucket_id>/archive')
@login_required
def archive(bucket_id):
    verify_csrf()
    bucket = MoneyBucket.query.filter_by(id=bucket_id,user_id=current_user.id).with_for_update().first_or_404()
    if bucket.allocated_amount:
        abort(400,'Release all allocated money before archiving.')
    bucket.archived = True
    record_audit(current_user.id,'archive','money_bucket',bucket.id)
    db.session.commit()
    return redirect(url_for('planning.overview'))


@planning_bp.post('/finance/planning/preferences')
@login_required
def preferences():
    verify_csrf()
    wallets = request.form.getlist('wallet_ids',type=int)
    categories = request.form.getlist('essential_category_ids',type=int)
    if set(wallets) - {w.id for w in Wallet.query.filter_by(user_id=current_user.id)}:
        abort(400,'Invalid wallet selection.')
    if set(categories) - {c.id for c in Category.query.filter_by(user_id=current_user.id)}:
        abort(400,'Invalid category selection.')
    prefs = PlanningPreference.query.filter_by(user_id=current_user.id).first() or PlanningPreference(user_id=current_user.id)
    prefs.eligible_wallet_ids = wallets
    prefs.essential_category_ids = categories
    db.session.add(prefs)
    db.session.commit()
    return redirect(url_for('planning.overview'))
