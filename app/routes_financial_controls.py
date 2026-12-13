from datetime import datetime
import secrets

from flask import Blueprint, abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from . import db
from .auditing import record_audit, snapshot_transaction
from .finance import scoped_transactions
from .financial_controls import assert_period_open
from .models import Expense, FinancialPeriod, Project, TransactionClassification, AuditLog, Wallet, Category
from .utils import apply_transaction_to_wallet
import json
from .finance_close import close_preview

finance_controls_bp = Blueprint('finance_controls', __name__)


@finance_controls_bp.get('/finance/monthly-close')
@login_required
def monthly_close():
    try:
        preview=close_preview(current_user.id,request.args.get('month',datetime.utcnow().strftime('%Y-%m')))
    except ValueError:
        abort(400,'Choose a valid month.')
    if request.args.get('format')=='json':
        return preview
    return render_template('finance_monthly_close.html',preview=preview,csrf_token=csrf_token())


def csrf_token():
    if 'finance_csrf' not in session:
        session['finance_csrf'] = secrets.token_urlsafe(32)
    return session['finance_csrf']


def verify_csrf():
    if not secrets.compare_digest(request.form.get('csrf_token', ''), session.get('finance_csrf', 'missing')):
        abort(400, 'The form expired. Refresh the page and try again.')


@finance_controls_bp.route('/finance/review')
@login_required
def review():
    rows = scoped_transactions(current_user.id, 'unclassified').order_by(Expense.date.desc()).limit(200).all()
    restored={log.record_id for log in AuditLog.query.filter_by(user_id=current_user.id,action='restore',table_name='audit_log')}
    deleted=[]
    for log in AuditLog.query.filter_by(user_id=current_user.id,action='delete',table_name='expense').order_by(AuditLog.created_at.desc()).limit(50):
        before=json.loads(log.details or '{}').get('before') or {}
        if before.get('restore_allowed') and log.id not in restored:
            deleted.append(dict(id=log.id,description=before.get('description'),date=before.get('date'),amount=before.get('amount')))
    return render_template('finance_review.html', rows=rows,
        deleted_transactions=deleted,
        projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),
        periods=FinancialPeriod.query.filter_by(user_id=current_user.id).order_by(FinancialPeriod.year.desc(), FinancialPeriod.month.desc()).all(),
        csrf_token=csrf_token())


@finance_controls_bp.post('/finance/restore/<int:audit_id>')
@login_required
def restore_transaction(audit_id):
    verify_csrf()
    audit=AuditLog.query.filter_by(id=audit_id,user_id=current_user.id,action='delete',table_name='expense').with_for_update().first_or_404()
    if AuditLog.query.filter_by(user_id=current_user.id,action='restore',table_name='audit_log',record_id=audit.id).first():
        return redirect(url_for('finance_controls.review'))
    data=json.loads(audit.details or '{}').get('before') or {}
    if not data.get('restore_allowed'):
        abort(409,'Linked debt, equity, invoice, and transfer records require their own correction workflow.')
    wallet=Wallet.query.filter_by(id=data.get('wallet_id'),user_id=current_user.id).with_for_update().populate_existing().first_or_404()
    Category.query.filter_by(id=data.get('category_id'),user_id=current_user.id).first_or_404()
    if data.get('project_id'):
        Project.query.filter_by(id=data['project_id'],user_id=current_user.id).first_or_404()
    date_value=datetime.fromisoformat(data['date'])
    assert_period_open(db.session,current_user.id,[date_value])
    fields={column.name for column in Expense.__table__.columns}-{'id','user_id'}
    values={key:value for key,value in data.items() if key in fields}
    values['date']=date_value
    if values.get('rate_date'):
        values['rate_date']=datetime.fromisoformat(values['rate_date'])
    if values.get('reporting_rate') is not None:
        values['rate_source']='restoration'
    restored=Expense(user_id=current_user.id,**values)
    restored._classification_rules_applied=True
    restored._classification_rules_applied=True
    if data.get('financial_scope')=='personal':
        restored.scope_decision=TransactionClassification(user_id=current_user.id,scope='personal')
    db.session.add(restored)
    apply_transaction_to_wallet(wallet,restored.transaction_type,restored.amount)
    db.session.flush()
    record_audit(current_user.id,'restore','audit_log',audit.id,after={'new_transaction_id':restored.id},reason=(request.form.get('reason') or 'Restore deleted transaction'))
    db.session.commit()
    return redirect(url_for('main.edit_expense',id=restored.id))


@finance_controls_bp.post('/finance/review/<int:expense_id>')
@login_required
def classify(expense_id):
    verify_csrf()
    row = Expense.query.filter_by(id=expense_id, user_id=current_user.id).first_or_404()
    scope = request.form.get('scope')
    if scope not in ('personal', 'projects'):
        abort(400, 'Choose Personal or Projects.')
    project = None
    if scope == 'projects':
        project = Project.query.filter_by(id=request.form.get('project_id', type=int), user_id=current_user.id).first_or_404()
    assert_period_open(db.session, current_user.id, [row.date])
    before = snapshot_transaction(row)
    decision = row.scope_decision or TransactionClassification(user_id=current_user.id, expense=row)
    decision.scope = scope
    decision.reviewed_at = datetime.utcnow()
    row.project_id = project.id if project else None
    db.session.add(decision)
    record_audit(current_user.id, 'classify', 'expense', row.id, before, snapshot_transaction(row), reason=request.form.get('reason'))
    db.session.commit()
    flash('Classification saved. Wallet balances are unchanged.', 'success')
    return redirect(url_for('finance_controls.review'))


@finance_controls_bp.post('/finance/periods')
@login_required
def period_action():
    verify_csrf()
    try:
        date = datetime.strptime(request.form.get('month', ''), '%Y-%m')
    except ValueError:
        abort(400, 'Choose a valid month.')
    action = request.form.get('action')
    reason = (request.form.get('reason') or '').strip()
    if action not in ('close', 'reopen') or not reason:
        abort(400, 'An action and reason are required.')
    close_report=None
    if action=='close':
        close_report=close_preview(current_user.id,date.strftime('%Y-%m'))
        required=('review_wallets','review_classifications','review_documents','review_projects','review_adjustments')
        if not close_report['can_close'] or any(request.form.get(field)!='yes' for field in required):
            abort(409,'Resolve the close checklist and confirm all reviews first.')
    period = FinancialPeriod.query.filter_by(user_id=current_user.id, year=date.year, month=date.month).first()
    if not period:
        period = FinancialPeriod(user_id=current_user.id, year=date.year, month=date.month, status='open')
        db.session.add(period)
    before = {'status': period.status}
    period.status = 'closed' if action == 'close' else 'open'
    period.closed_at = datetime.utcnow() if action == 'close' else None
    period.reason = reason
    db.session.flush()
    record_audit(current_user.id, action, 'financial_period', period.id, before, {'status': period.status}, reason,metadata=close_report)
    db.session.commit()
    flash('Financial period updated.', 'success')
    return redirect(url_for('finance_controls.review'))
