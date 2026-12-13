from flask import Blueprint,abort,redirect,render_template,request,url_for,flash
from flask_login import current_user,login_required
from . import db
from .auditing import record_audit
from .finance_findings import findings,refresh_reminders
from .models import FinancialFindingState,CashFlowAlert
from .finance_planning import money
from .routes_financial_controls import csrf_token,verify_csrf

findings_bp=Blueprint('financial_findings',__name__)


@findings_bp.get('/finance/findings')
@login_required
def overview():
    return render_template('finance_findings.html',findings=findings(current_user.id,include_dismissed=request.args.get('dismissed')=='1'),csrf_token=csrf_token())


@findings_bp.post('/finance/findings')
@login_required
def review():
    verify_csrf()
    key=request.form.get('key','')
    status=request.form.get('status')
    reason=request.form.get('reason','').strip()
    if status not in ('confirmed','dismissed','review') or not reason or len(reason)>500:
        abort(400,'Choose a review status and provide a reason up to 500 characters.')
    available={f['key'] for f in findings(current_user.id,include_dismissed=True)}
    if key not in available:
        abort(404)
    state=FinancialFindingState.query.filter_by(user_id=current_user.id,finding_key=key).first() or FinancialFindingState(user_id=current_user.id,finding_key=key)
    state.status=status
    state.reason=reason
    db.session.add(state)
    record_audit(current_user.id,'review','financial_finding',None,after={'key':key,'status':status},reason=reason)
    db.session.commit()
    return redirect(url_for('financial_findings.overview'))


@findings_bp.post('/finance/findings/reminders')
@login_required
def reminders():
    verify_csrf()
    count=refresh_reminders(current_user.id)
    db.session.commit()
    flash(f'{count} new in-app financial reminders created.','success')
    return redirect(url_for('financial_findings.overview'))


@findings_bp.post('/finance/findings/materiality')
@login_required
def materiality():
    verify_csrf()
    try:
        threshold=float(money(request.form.get('threshold')))
        if threshold<0:
            raise ValueError('Threshold cannot be negative.')
    except ValueError as error:
        abort(400,str(error))
    setting=CashFlowAlert.query.filter_by(user_id=current_user.id,alert_type='spending_spike').first() or CashFlowAlert(user_id=current_user.id,alert_type='spending_spike')
    setting.threshold=threshold
    setting.is_active=True
    db.session.add(setting)
    db.session.commit()
    return redirect(url_for('financial_findings.overview'))
