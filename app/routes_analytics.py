from flask import render_template, request, redirect, url_for, flash, send_file, Response, session
from flask_login import login_required, current_user
from . import db
from .models import Expense, Category, FinancialSummary, Project, ProjectItem, ProjectItemPayment, DebtorPayment, ContractPayment
from .utils import get_exchange_rate
from .finance import VALID_SCOPES, normalize_scope, scope_filter, summarize, analytics_projection, scoped_transactions
from .finance_reporting import report_request, export_rows, spreadsheet_text
from types import SimpleNamespace
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload
import io
import csv


def _normalize_currency(code, fallback='GHS'):
    fallback_currency = (fallback or 'GHS').upper().strip()[:10] or 'GHS'
    normalized_currency = (code or fallback_currency).upper().strip()[:10]
    return normalized_currency or fallback_currency


def register_routes(main):
    def _get_transfer_filter():
        transfer_cat = Category.query.filter_by(name='Transfer', user_id=current_user.id).first()
        transfer_id = transfer_cat.id if transfer_cat else -1
        transfer_types = ('transfer', 'transfer_out', 'transfer_in')
        
        # Robust Transfer Filter (Handles NULLs)
        transfer_filter = or_(
            Expense.transaction_type.in_(transfer_types),
            func.coalesce(Expense.tags, '').ilike('%transfer%'),
            func.coalesce(Expense.description, '').ilike('Transfer %')
        )
        if transfer_id != -1:
            transfer_filter = or_(transfer_filter, Expense.category_id == transfer_id)
        return transfer_filter

    def _build_currency_converter(target_currency='GHS'):
        normalized_target = _normalize_currency(target_currency)
        rate_cache = {}

        def convert_amount(amount, from_currency):
            numeric_amount = float(amount or 0)
            normalized_source = _normalize_currency(from_currency, fallback=normalized_target)
            if normalized_source == normalized_target:
                return numeric_amount

            cache_key = (normalized_source, normalized_target)
            if cache_key not in rate_cache:
                rate_cache[cache_key] = get_exchange_rate(normalized_source, normalized_target)

            return numeric_amount * rate_cache[cache_key]

        return convert_amount

    def _expense_amount_in_ghs(expense, convert_to_ghs):
        wallet_currency = _normalize_currency(expense.wallet.currency if expense.wallet else None, fallback='GHS')
        original_currency = _normalize_currency(expense.original_currency, fallback=wallet_currency)
        stored_amount = float(expense.amount or 0)
        original_amount = float(expense.original_amount) if expense.original_amount is not None else None

        # If the wallet itself is already in GHS, trust the stored amount unless the
        # record still looks like an unconverted foreign-currency legacy entry.
        if wallet_currency == 'GHS':
            if original_amount is not None and original_currency != 'GHS' and abs(stored_amount - original_amount) < 0.01:
                return convert_to_ghs(original_amount, original_currency)
            return stored_amount

        # Non-GHS wallets store amounts in the wallet currency, so convert them into
        # a single GHS analytics base before aggregating.
        return convert_to_ghs(stored_amount, wallet_currency)

    def _load_live_expenses(*filters):
        active_scope = normalize_scope(request.args.get('scope'))
        query = Expense.query.options(
            joinedload(Expense.wallet),
            joinedload(Expense.category)
        ).filter(
            Expense.user_id == current_user.id,
            scope_filter(current_user.id, active_scope),
            *filters
        )
        selected_project_id = request.args.get('project_id', type=int)
        if selected_project_id:
            query = query.filter(Expense.project_id == selected_project_id)
        return query.all()

    def _sum_live_expenses_in_ghs(convert_to_ghs, *filters):
        return sum(_expense_amount_in_ghs(expense, convert_to_ghs) for expense in _load_live_expenses(*filters))


    @main.route('/analytics')
    @login_required
    def analytics():
        preference_key = f'financial_scope_{current_user.id}'
        active_scope = normalize_scope(request.args.get('scope', session.get(preference_key)))
        session[preference_key] = active_scope
        selected_project_id = request.args.get('project_id', type=int)
        if selected_project_id:
            Project.query.filter_by(id=selected_project_id, user_id=current_user.id).first_or_404()
        if active_scope != 'projects':
            selected_project_id = None

        report = analytics_projection(current_user.id, active_scope, selected_project_id)
        scoped_trends = request.args.get('trends') == 'scoped' or (
            request.args.get('trends') != 'account' and ('scope' in request.args or selected_project_id is not None)
        )
        trend_months = report['yearly_data'] if scoped_trends else report['monthly_breakdown']
        return render_template('analytics.html', **report,
                             trend_months=trend_months, scoped_trends=scoped_trends,
                             active_scope=active_scope,
                             financial_scopes=VALID_SCOPES,
                             unclassified_count=scoped_transactions(current_user.id,'unclassified').count(),
                             selected_project_id=selected_project_id,
                             projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all())

    @main.route('/analytics/drilldown')
    @login_required
    def analytics_drilldown():
        scope = normalize_scope(request.args.get('scope'))
        project_id = request.args.get('project_id', type=int)
        if project_id:
            Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
        try:
            start = datetime.strptime(request.args['start'], '%Y-%m-%d') if request.args.get('start') else None
            end = datetime.strptime(request.args['end'], '%Y-%m-%d') if request.args.get('end') else None
        except ValueError:
            return {'error': 'Dates must use YYYY-MM-DD.'}, 400
        if start and end and end <= start:
            return {'error': 'End date must be after start date.'}, 400
        if request.args.get('metric') == 'project_profit':
            result = summarize(current_user.id, 'project_profit', start, end, project_id).as_dict(True)
            result['scope'] = 'projects'
        else:
            result = report_request(current_user.id,request.args).as_dict(include_transactions=True)
        if request.args.get('format') == 'html':
            return render_template('finance_drilldown.html', result=result, start=start, end=end)
        return result

    # ===== EXPORT =====
    @main.route('/export/csv')
    @login_required
    def export_csv():
        result = report_request(current_user.id, request.args)
        expenses = export_rows(result)

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['Date', 'Description', 'Category', 'Wallet', 'Amount (GHS)', 'Type', 'Tags', 'Notes', 'Scope', 'Project', 'Original amount', 'Original currency', 'Excluded from operations', 'Transaction ID', 'Accounting basis', 'Captured reporting rate', 'Rate date', 'Rate evidence', 'Reconciliation status', 'Statement ID'])

        for expense in expenses:
            writer.writerow([
                expense.date.strftime('%Y-%m-%d'),
                spreadsheet_text(expense.description),
                spreadsheet_text(expense.category.name),
                spreadsheet_text(expense.wallet.name),
                expense.amount,
                expense.transaction_type,
                spreadsheet_text(expense.tags),
                spreadsheet_text(expense.notes),
                expense.scope, spreadsheet_text(expense.project_name), expense.original_amount,
                spreadsheet_text(expense.original_currency), expense.excluded, expense.id, 'Cash', expense.reporting_rate, expense.rate_date, expense.rate_source,expense.reconciliation_status,expense.statement_id
            ])

        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype='text/csv',
            headers={'Content-Disposition': f'attachment; filename={result.scope}_transactions.csv'}
        )

    @main.route('/export/pdf')
    @login_required
    def export_pdf():
        from .export import generate_pdf
        result = report_request(current_user.id, request.args)
        expenses = export_rows(result)
        buffer = generate_pdf(expenses, SimpleNamespace(name=current_user.name, default_currency='GHS'),title=f'{result.scope.title()} transactions (Cash basis, GHS)')
        return send_file(buffer, mimetype='application/pdf', as_attachment=True,
                         download_name=f'transactions_{datetime.utcnow().strftime("%Y%m%d")}.pdf')

    @main.route('/export/excel')
    @login_required
    def export_excel():
        from .export import generate_excel
        result = report_request(current_user.id, request.args)
        expenses = export_rows(result)
        buffer = generate_excel(expenses, SimpleNamespace(name=current_user.name, default_currency='GHS'),title=f'{result.scope.title()} cash GHS')
        return send_file(buffer, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                         as_attachment=True,
                         download_name=f'transactions_{datetime.utcnow().strftime("%Y%m%d")}.xlsx')

    # ===== REPORTS =====
    @main.route('/reports')
    @login_required
    def reports():
        return redirect(url_for('finance_reports.centre', **request.args.to_dict()))
