from flask import Blueprint,abort,redirect,render_template,request,url_for,jsonify
from flask_login import current_user,login_required
from werkzeug.datastructures import MultiDict
from . import db
from .finance_reporting import report_request,REPORT_FILTER_KEYS
from .models import Project,SavedFinancialReport,Wallet,Category
from .currencies import CURRENCIES
from .routes_financial_controls import csrf_token,verify_csrf
from .finance_household import household_report
from datetime import datetime

finance_reports_bp=Blueprint('finance_reports',__name__)


@finance_reports_bp.get('/finance/household')
@login_required
def household():
    try:
        start=datetime.strptime(request.args['start'],'%Y-%m-%d') if request.args.get('start') else None
        end=datetime.strptime(request.args['end'],'%Y-%m-%d') if request.args.get('end') else None
    except ValueError:
        abort(400,'Dates must use YYYY-MM-DD.')
    if start and end and end<=start:
        abort(400,'End date must follow start date.')
    report=household_report(current_user.id,request.args.get('scope'),start,end)
    if request.args.get('format')=='json':
        return jsonify(report)
    return render_template('finance_household.html',report=report)


@finance_reports_bp.get('/finance/reports')
@login_required
def centre():
    result=report_request(current_user.id,request.args)
    return render_template('finance_report_centre.html',result=result,
        filters={key:request.args[key] for key in REPORT_FILTER_KEYS if request.args.get(key)},
        wallets=Wallet.query.filter_by(user_id=current_user.id).order_by(Wallet.name).all(),
        categories=Category.query.filter_by(user_id=current_user.id).order_by(Category.name).all(),currencies=CURRENCIES,
        saved=SavedFinancialReport.query.filter_by(user_id=current_user.id).order_by(SavedFinancialReport.name).all(),
        projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),csrf_token=csrf_token())


@finance_reports_bp.post('/finance/reports/save')
@login_required
def save_report():
    verify_csrf()
    name=request.form.get('name','').strip()
    if not name or len(name)>150:
        abort(400,'Choose a report name up to 150 characters.')
    filters={key:request.form[key] for key in REPORT_FILTER_KEYS if request.form.get(key)}
    report_request(current_user.id,MultiDict(filters))
    saved=SavedFinancialReport(user_id=current_user.id,name=name,filters=filters)
    db.session.add(saved)
    db.session.commit()
    return redirect(url_for('finance_reports.centre',**filters))


@finance_reports_bp.post('/finance/reports/<int:report_id>/delete')
@login_required
def delete_report(report_id):
    verify_csrf()
    saved=SavedFinancialReport.query.filter_by(id=report_id,user_id=current_user.id).first_or_404()
    db.session.delete(saved)
    db.session.commit()
    return redirect(url_for('finance_reports.centre'))
