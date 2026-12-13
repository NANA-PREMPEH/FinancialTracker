from datetime import datetime
from flask import Blueprint,abort,flash,redirect,render_template,request,url_for
from flask_login import current_user,login_required
from . import db
from .auditing import record_audit
from .finance_reconciliation import stage_statement,suggestions,match_line,reconciliation_status
from .models import BankReconciliation,Category,Expense,Project,StatementImport,StatementLine,StatementMatch,TransactionClassification,Wallet
from .routes_financial_controls import csrf_token,verify_csrf
from .utils import apply_transaction_to_wallet

reconciliation_bp=Blueprint('reconciliation',__name__)


@reconciliation_bp.get('/finance/reconciliation')
@login_required
def overview():
    return render_template('finance_reconciliation.html',wallets=Wallet.query.filter_by(user_id=current_user.id).all(),
        statements=StatementImport.query.filter_by(user_id=current_user.id).order_by(StatementImport.created_at.desc()).limit(100).all(),csrf_token=csrf_token())


@reconciliation_bp.post('/finance/reconciliation')
@login_required
def upload():
    verify_csrf()
    file=request.files.get('file')
    if not file or not file.filename.lower().endswith('.csv'):
        abort(400,'Upload a CSV statement.')
    try:
        statement=stage_statement(current_user.id,request.form.get('wallet_id',type=int),file.filename,file.read(5*1024*1024+1),
            request.form.get('opening_balance'),request.form.get('closing_balance'),request.form.get('start_date',''),request.form.get('end_date',''))
        db.session.commit()
    except (ValueError,UnicodeError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('reconciliation.detail',statement_id=statement.id))


@reconciliation_bp.get('/finance/reconciliation/<int:statement_id>')
@login_required
def detail(statement_id):
    statement=StatementImport.query.filter_by(id=statement_id,user_id=current_user.id).first_or_404()
    return render_template('finance_statement.html',statement=statement,result=reconciliation_status(statement),
        suggestions={line.id:suggestions(current_user.id,line) for line in statement.lines if line.status=='unmatched'},
        categories=Category.query.filter_by(user_id=current_user.id).all(),projects=Project.query.filter_by(user_id=current_user.id).all(),csrf_token=csrf_token())


@reconciliation_bp.post('/finance/reconciliation/lines/<int:line_id>')
@login_required
def line_action(line_id):
    verify_csrf()
    line=StatementLine.query.join(StatementImport).filter(StatementLine.id==line_id,StatementImport.user_id==current_user.id).with_for_update().first_or_404()
    if line.statement.status!='review':
        abort(409,'Reopen the statement before changing its lines.')
    action=request.form.get('action')
    try:
        if action=='match':
            ids=[int(value.strip()) for value in request.form.get('expense_ids','').split(',') if value.strip()]
            match_line(current_user.id,line_id,ids)
        elif action=='unmatch':
            for match in list(line.matches):
                db.session.delete(match)
            line.status='unmatched'
            record_audit(current_user.id,'unmatch','statement_line',line.id)
        elif action=='duplicate':
            if line.matches or not request.form.get('reason','').strip():
                raise ValueError('Unmatch first and provide a reason for excluding a duplicate.')
            line.status='duplicate'
            record_audit(current_user.id,'duplicate','statement_line',line.id,reason=request.form['reason'])
        elif action=='create':
            if line.matches or line.status!='unmatched':
                raise ValueError('Only unmatched lines can create missing transactions.')
            category=Category.query.filter_by(id=request.form.get('category_id',type=int),user_id=current_user.id).first_or_404()
            project_id=request.form.get('project_id',type=int)
            if project_id:
                Project.query.filter_by(id=project_id,user_id=current_user.id).first_or_404()
            wallet=Wallet.query.filter_by(id=line.statement.wallet_id,user_id=current_user.id).with_for_update().populate_existing().one()
            expense=Expense(user_id=current_user.id,wallet_id=wallet.id,category_id=category.id,project_id=project_id,
                amount=abs(float(line.amount)),description=line.description,date=datetime.combine(line.date,datetime.min.time()),
                transaction_type='income' if line.amount>0 else 'expense',tags='statement_import',original_amount=abs(float(line.amount)),original_currency=wallet.currency)
            if not project_id:
                expense.scope_decision=TransactionClassification(user_id=current_user.id,scope='personal')
            db.session.add(expense)
            apply_transaction_to_wallet(wallet,expense.transaction_type,expense.amount)
            db.session.flush()
            match_line(current_user.id,line.id,[expense.id])
        else:
            raise ValueError('Unknown statement action.')
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('reconciliation.detail',statement_id=line.statement_id))


@reconciliation_bp.post('/finance/reconciliation/<int:statement_id>/status')
@login_required
def statement_status(statement_id):
    verify_csrf()
    statement=StatementImport.query.filter_by(id=statement_id,user_id=current_user.id).with_for_update().first_or_404()
    action=request.form.get('action')
    reason=request.form.get('reason','').strip()
    if not reason or action not in ('close','reopen'):
        abort(400,'An action and reason are required.')
    if action=='close':
        if statement.status=='reconciled':
            return redirect(url_for('reconciliation.detail',statement_id=statement_id))
        result=reconciliation_status(statement)
        if not result['can_close']:
            abort(409,'Match all lines and resolve both statement and ledger differences before reconciling.')
        statement.status='reconciled'
        db.session.add(BankReconciliation(user_id=current_user.id,wallet_id=statement.wallet_id,date=datetime.combine(statement.end_date,datetime.min.time()),
            statement_balance=float(statement.closing_balance),reconciled_balance=result['ledger_balance'],status='reconciled',notes=f'Statement #{statement.id}: {reason}'[:500]))
    else:
        statement.status='review'
    record_audit(current_user.id,action,'statement_import',statement.id,reason=reason)
    db.session.commit()
    return redirect(url_for('reconciliation.detail',statement_id=statement_id))
