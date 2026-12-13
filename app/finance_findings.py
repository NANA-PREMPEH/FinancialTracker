"""Evidence-backed financial findings. Detection never mutates financial records."""
from collections import defaultdict,Counter
from datetime import datetime,timedelta
from statistics import median
import hashlib
from sqlalchemy.orm import joinedload
from .finance import reporting_amount,transaction_scope
from .finance_forecasting import forecast
from .finance_planning import cash_plan
from .finance_trade import aging_report
from .models import Expense,FinancialFindingState,StatementImport
from .models import Project
from .finance_projects import project_performance
from .finance_insights import goal_feasibility
from .models import Budget,CashFlowAlert,NotificationPreference


def findings(user_id,today=None,include_dismissed=False):
    today=today or datetime.utcnow()
    rows=Expense.query.options(joinedload(Expense.wallet),joinedload(Expense.category),joinedload(Expense.scope_decision)).filter(Expense.user_id==user_id,Expense.date>=today-timedelta(days=120),Expense.date<=today).order_by(Expense.date,Expense.id).all()
    states={s.finding_key:s for s in FinancialFindingState.query.filter_by(user_id=user_id)}
    preferences={p.notification_type:p.enabled for p in NotificationPreference.query.filter_by(user_id=user_id)}
    threshold_setting=CashFlowAlert.query.filter_by(user_id=user_id,alert_type='spending_spike',is_active=True).first()
    materiality=max(float(threshold_setting.threshold or 100),0) if threshold_setting else 100
    results=[]
    groups=defaultdict(list)
    history=defaultdict(list)
    rates={}
    def add(key,title,evidence,route,**params):
        prefix=key.split(':',1)[0]
        notification_type={'duplicate':'spending_alert','amount':'spending_alert','recurring-increase':'spending_alert','overdue':'bill_reminder','cash-shortfall':'cash_flow_warning','bucket':'goal_milestone','goal':'goal_milestone','project-budget':'budget_alert','budget':'budget_alert'}.get(prefix,'info')
        if not preferences.get(notification_type,True):
            return
        state=states.get(key)
        if state and state.status=='dismissed' and not include_dismissed:
            return
        results.append(dict(key=key,title=title,evidence=evidence,endpoint=route,params=params,status=state.status if state else 'review',reason=state.reason if state else '',notification_type=notification_type))
    for row in rows:
        signature=(row.wallet_id,row.date.date(),row.transaction_type,round(float(row.amount),2),' '.join(row.description.lower().split()))
        groups[signature].append(row)
        if transaction_scope(row)=='unclassified':
            add(f'scope:{row.id}','Project classification needs review',f'Transaction #{row.id}: {row.description}','finance_controls.review')
        if row.transaction_type!='expense':
            continue
        amount=reporting_amount(row,rates=rates)
        key=(transaction_scope(row),row.category_id)
        previous=[a for d,a in history[key] if d>=row.date-timedelta(days=90)]
        if len(previous)>=5 and amount>max(3*median(previous),materiality) and row.date>=today-timedelta(days=30):
            add(f'amount:{row.id}','Unusual expense',f'{row.description}: GHS {amount:.2f}; prior-category median GHS {median(previous):.2f} from {len(previous)} records.','main.edit_expense',id=row.id)
        history[key].append((row.date,amount))
    for signature,duplicates in groups.items():
        if len(duplicates)>1:
            ids=','.join(str(row.id) for row in duplicates)
            digest=hashlib.sha256(ids.encode()).hexdigest()[:24]
            add('duplicate:'+digest,'Possible duplicate transactions',f'IDs {ids}: same date, wallet, type, amount, and normalized description.','main.edit_expense',id=duplicates[-1].id)
    by_description=defaultdict(list)
    for row in rows:
        if row.transaction_type=='expense':
            by_description[(row.wallet_id,' '.join(row.description.lower().split()))].append(row)
    for matches in by_description.values():
        if len(matches)<2:
            continue
        current=matches[-1]
        usual=Counter(row.category_id for row in matches[:-1])
        if len(matches)>=6:
            category_id,count=usual.most_common(1)[0]
            if current.category_id!=category_id and count/len(matches[:-1])>=.8 and current.date>=today-timedelta(days=30):
                add(f'category:{current.id}','Category differs from previous matching descriptions',f'{current.description}: current category {current.category.name}; {count} of {len(matches)-1} earlier matching descriptions used category #{category_id}. Review before changing.','main.edit_expense',id=current.id)
        prior=next((row for row in reversed(matches[:-1]) if 20<=(current.date-row.date).days<=40),None)
        if prior and current.date>=today-timedelta(days=30) and current.amount>prior.amount*1.2:
            add(f'recurring-increase:{current.id}','Recurring expense may have increased',f'{current.description}: {prior.amount:.2f} → {current.amount:.2f} {current.wallet.currency}; dates {prior.date.date()} and {current.date.date()}.','main.edit_expense',id=current.id)
    for kind in ('invoice','bill'):
        for document in aging_report(user_id,kind,today.date())['documents']:
            if document['days_overdue']:
                add(f'overdue:{document["id"]}',f'Overdue {kind}: {document["number"]}',f'{document["days_overdue"]} days overdue; {document["currency"]} {document["outstanding"]:.2f} outstanding.','trade.document_detail',document_id=document['id'])
    projection=forecast(user_id,30,today.date())
    if projection['first_shortfall']:
        add('cash-shortfall:'+projection['first_shortfall'],'Predicted cash shortfall',f'First projected negative balance: {projection["first_shortfall"]}; lowest GHS {projection["minimum_balance"]:.2f}.','planning.forecast_page')
    for bucket in cash_plan(user_id,today.date())['buckets']:
        if bucket['status'] in ('overdue','behind'):
            add(f'bucket:{bucket["id"]}','Sinking fund is short of its target',f'{bucket["name"]}: {bucket["currency"]} {bucket["shortfall"]:.2f} remaining; status {bucket["status"]}; due {bucket["due_date"]}.','planning.overview')
    for statement in StatementImport.query.filter_by(user_id=user_id,status='review'):
        count=sum(line.status=='unmatched' for line in statement.lines)
        if count:
            add(f'statement:{statement.id}','Statement reconciliation incomplete',f'{statement.wallet.name}, statement #{statement.id}: {count} unmatched lines.','reconciliation.detail',statement_id=statement.id)
    for project in Project.query.filter_by(user_id=user_id):
        for budget in project_performance(user_id,project.id)['budgets']:
            if budget['warning']:
                add(f'project-budget:{budget["id"]}','Project budget threshold reached',f'{project.name}, {budget["category"]}: GHS {budget["spent"]:.2f} paid; GHS {budget["incurred"]:.2f} incurred; GHS {budget["committed"]:.2f} unpaid commitments against GHS {budget["budget"]:.2f} budget.','project_finance.overview',project_id=project.id)
    for budget in Budget.query.filter_by(user_id=user_id,is_active=True):
        if budget.amount>0 and budget.start_date<=today:
            spent=budget.spent
            if spent>=budget.amount*.9:
                add(f'budget:{budget.id}','Personal budget threshold reached',f'{budget.category.name}: GHS {spent:.2f} spent against GHS {budget.amount:.2f} budget.','main.budgets')
    goals=goal_feasibility(user_id,today=today)
    for goal in goals['goals']:
        if goal['monthly_required'] is not None and goal['monthly_required']>goals['monthly_capacity']:
            add(f'goal:{goal["id"]}','Goal contribution shortfall',f'{goal["name"]}: GHS {goal["monthly_required"]:.2f} monthly required; estimated monthly capacity GHS {goals["monthly_capacity"]:.2f}.','planning.insights')
    return results


def refresh_reminders(user_id,today=None):
    """Generate deduplicated in-app reminders; never sends email or webhooks."""
    import json
    from flask import current_app
    from . import db
    from .auditing import record_audit
    from .models import AuditLog,Notification
    today=today or datetime.utcnow()
    day=today.replace(hour=0,minute=0,second=0,microsecond=0)
    sent=set()
    for log in AuditLog.query.filter(AuditLog.user_id==user_id,AuditLog.action=='financial_reminder',AuditLog.created_at>=day):
        sent.add(json.loads(log.details or '{}').get('after',{}).get('key'))
    count=0
    for finding in findings(user_id,today):
        if finding['key'] in sent:
            continue
        url=current_app.url_map.bind('').build(finding['endpoint'],finding['params'])
        db.session.add(Notification(user_id=user_id,title=finding['title'][:150],message=(finding['evidence']+'\nReview: '+url)[:1000],notification_type=finding['notification_type']))
        record_audit(user_id,'financial_reminder','financial_finding',None,after={'key':finding['key'],'url':url})
        count+=1
    return count
