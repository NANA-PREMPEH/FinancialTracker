from datetime import datetime
import secrets
from flask import Blueprint,abort,redirect,render_template,request,url_for
from flask_login import current_user,login_required
from . import db
from .finance_funding import FUNDING_KINDS,record_funding,reverse_funding
from .models import Creditor,Project,ProjectFundingFlow,Wallet
from .routes_financial_controls import csrf_token,verify_csrf

funding_bp=Blueprint('funding',__name__)


@funding_bp.get('/finance/funding')
@login_required
def overview():
    flows=ProjectFundingFlow.query.filter_by(user_id=current_user.id).order_by(ProjectFundingFlow.date.desc(),ProjectFundingFlow.id.desc()).all()
    balances={}
    for flow in flows:
        key=(f'#{flow.project_id} {flow.project.name}',flow.counterparty or 'Owner')
        balances[key]=balances.get(key,0)+float(flow.amount*flow.reporting_rate)*(1 if flow.is_inflow else -1)
    return render_template('finance_funding.html',flows=flows,balances=balances,kinds=FUNDING_KINDS,
        projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),wallets=Wallet.query.filter_by(user_id=current_user.id).all(),
        loans=Creditor.query.filter_by(user_id=current_user.id,debt_type='Project Loan').all(),reference_key=secrets.token_urlsafe(24),csrf_token=csrf_token(),today=datetime.utcnow().strftime('%Y-%m-%d'))


@funding_bp.post('/finance/funding')
@login_required
def add():
    verify_csrf()
    try:
        record_funding(current_user.id,request.form)
        db.session.commit()
    except (ValueError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('funding.overview'))


@funding_bp.post('/finance/funding/<int:flow_id>/reverse')
@login_required
def reverse(flow_id):
    verify_csrf()
    try:
        reverse_funding(current_user.id,flow_id,request.form.get('date',''),request.form.get('reason',''))
        db.session.commit()
    except (ValueError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('funding.overview'))
