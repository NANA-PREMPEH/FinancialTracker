import json
from flask import Blueprint,abort,redirect,render_template,request,url_for
from flask_login import current_user,login_required
from . import db
from .auditing import record_audit
from .finance import transaction_scope
from .models import AuditLog,Category,Expense,Project,TransactionClassification
from .routes_financial_controls import csrf_token,verify_csrf

rule_review_bp=Blueprint('rule_review',__name__)


def current_values(expense):
    return dict(category_id=expense.category_id,project_id=expense.project_id,tags=expense.tags,scope=transaction_scope(expense))


def assign_values(expense,changes):
    if 'category_id' in changes:
        Category.query.filter_by(id=changes['category_id'],user_id=current_user.id).first_or_404()
        expense.category_id=changes['category_id']
    if changes.get('project_id'):
        Project.query.filter_by(id=changes['project_id'],user_id=current_user.id).first_or_404()
    for key in ('project_id','tags'):
        if key in changes:
            setattr(expense,key,changes[key])
    if changes.get('scope')=='unclassified':
        expense.scope_decision=None
    elif 'project_id' in changes:
        expense.scope_decision=expense.scope_decision or TransactionClassification(user_id=current_user.id)
        expense.scope_decision.scope='projects' if expense.project_id else 'personal'


@rule_review_bp.get('/finance/rule-review')
@login_required
def overview():
    suggestions=AuditLog.query.filter_by(user_id=current_user.id,action='automation_suggestion').order_by(AuditLog.created_at.desc()).limit(100).all()
    reviewed={a.record_id for a in AuditLog.query.filter_by(user_id=current_user.id,action='rule_review',table_name='automation_suggestion')}
    applied=AuditLog.query.filter_by(user_id=current_user.id,action='rule_review',table_name='automation_suggestion').order_by(AuditLog.created_at.desc()).limit(50).all()
    rows=[]
    for suggestion in suggestions:
        if suggestion.id in reviewed:
            continue
        details=json.loads(suggestion.details or '{}')
        expense=Expense.query.filter_by(id=suggestion.record_id,user_id=current_user.id).first()
        if expense:
            rows.append(dict(id=suggestion.id,expense=expense,changes=details.get('after',{}).get('changes',{}),conflict=details.get('after',{}).get('conflict')))
    return render_template('finance_rule_review.html',suggestions=rows,applied=applied,csrf_token=csrf_token())


@rule_review_bp.post('/finance/rule-review/<int:suggestion_id>')
@login_required
def review(suggestion_id):
    verify_csrf()
    review_one(suggestion_id, request.form.get('action'))
    db.session.commit()
    return redirect(url_for('rule_review.overview'))


@rule_review_bp.post('/finance/rule-review/bulk')
@login_required
def bulk_review():
    verify_csrf()
    try:
        selected = sorted({int(value) for value in request.form.getlist('suggestion_id')})
    except ValueError:
        abort(400, 'Invalid suggestion.')
    if not 1 <= len(selected) <= 100:
        abort(400, 'Select between one and 100 suggestions.')
    for suggestion_id in selected:
        review_one(suggestion_id, 'apply')
    db.session.commit()
    return redirect(url_for('rule_review.overview'))


def review_one(suggestion_id, action):
    suggestion = AuditLog.query.filter_by(id=suggestion_id, user_id=current_user.id,
                                          action='automation_suggestion').with_for_update().first_or_404()
    if AuditLog.query.filter_by(user_id=current_user.id,action='rule_review',table_name='automation_suggestion',record_id=suggestion.id).with_for_update().first():
        return
    expense=Expense.query.filter_by(id=suggestion.record_id,user_id=current_user.id).with_for_update().first_or_404()
    if action not in ('apply','dismiss'):
        abort(400,'Choose apply or dismiss.')
    before=current_values(expense)
    if action=='apply':
        changes=json.loads(suggestion.details or '{}').get('after',{}).get('changes',{})
        assign_values(expense,changes)
    after=current_values(expense)
    record_audit(current_user.id,'rule_review','automation_suggestion',suggestion.id,before,after,metadata={'action':action,'expense_id':expense.id})


@rule_review_bp.post('/finance/rule-review/<int:review_id>/undo')
@login_required
def undo(review_id):
    verify_csrf()
    log=AuditLog.query.filter_by(id=review_id,user_id=current_user.id,action='rule_review',table_name='automation_suggestion').first_or_404()
    details=json.loads(log.details or '{}')
    if details.get('metadata',{}).get('action')!='apply':
        abort(400,'Only applied suggestions can be undone.')
    if AuditLog.query.filter_by(user_id=current_user.id,action='rule_undo',record_id=log.id).first():
        return redirect(url_for('rule_review.overview'))
    expense=Expense.query.filter_by(id=details['metadata']['expense_id'],user_id=current_user.id).with_for_update().first_or_404()
    if current_values(expense)!=details['after']:
        abort(409,'The classification has changed since this suggestion was applied. Review the transaction directly.')
    assign_values(expense,details['before'])
    record_audit(current_user.id,'rule_undo','automation_suggestion',log.id,details['after'],details['before'])
    db.session.commit()
    return redirect(url_for('rule_review.overview'))
