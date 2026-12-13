from flask import Blueprint,abort,jsonify,redirect,render_template,request,url_for
from flask_login import current_user,login_required
from . import db
from .auditing import record_audit
from .finance_planning import money
from .finance_projects import project_performance
from .models import Category,Project,ProjectBudgetLine
from .routes_financial_controls import csrf_token,verify_csrf

project_finance_bp=Blueprint('project_finance',__name__)


@project_finance_bp.get('/finance/projects')
@login_required
def overview():
    projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all()
    selected=request.args.get('project_id',type=int)
    if selected:
        Project.query.filter_by(id=selected,user_id=current_user.id).first_or_404()
        projects=[p for p in projects if p.id==selected]
    results=[project_performance(current_user.id,p.id) for p in projects]
    if request.args.get('format')=='json':
        return jsonify(results=results)
    return render_template('finance_projects.html',results=results,projects=projects,
        categories=Category.query.filter_by(user_id=current_user.id).order_by(Category.name).all(),csrf_token=csrf_token())


@project_finance_bp.post('/finance/projects/<int:project_id>/budget')
@login_required
def budget(project_id):
    verify_csrf()
    Project.query.filter_by(id=project_id,user_id=current_user.id).first_or_404()
    category=Category.query.filter_by(id=request.form.get('category_id',type=int),user_id=current_user.id).first_or_404()
    try:
        amount=money(request.form.get('amount'))
        warning=int(request.form.get('warning_percent',90))
        if amount<0 or not 1<=warning<=100:
            raise ValueError('Budget must be nonnegative; warning threshold must be 1–100%.')
    except (ValueError,TypeError) as error:
        abort(400,str(error))
    line=ProjectBudgetLine.query.filter_by(user_id=current_user.id,project_id=project_id,category_id=category.id).first()
    before={'amount':str(line.amount)} if line else None
    if not line:
        line=ProjectBudgetLine(user_id=current_user.id,project_id=project_id,category_id=category.id)
        db.session.add(line)
    line.amount=amount
    line.warning_percent=warning
    line.is_overhead=request.form.get('is_overhead')=='yes'
    db.session.flush()
    record_audit(current_user.id,'budget','project_budget_line',line.id,before,{'amount':str(amount),'warning_percent':warning})
    db.session.commit()
    return redirect(url_for('project_finance.overview',project_id=project_id))
