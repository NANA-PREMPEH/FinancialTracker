"""Filter and serialize financial reports consistently across export formats."""
from datetime import datetime
from types import SimpleNamespace
from flask import abort
from .finance import normalize_scope, summarize, transaction_scope
from .models import Project,Wallet,Category
from .currencies import CURRENCIES
from sqlalchemy.orm import joinedload
from .models import Expense, StatementMatch, StatementLine
REPORT_FILTER_KEYS=('scope','start','end','project_id','category_id','wallet_id','currency')


def report_request(user_id, arguments):
    scope = normalize_scope(arguments.get('scope'))
    project_id = arguments.get('project_id',type=int)
    if project_id:
        Project.query.filter_by(id=project_id,user_id=user_id).first_or_404()
    try:
        start = datetime.strptime(arguments['start'],'%Y-%m-%d') if arguments.get('start') else None
        end = datetime.strptime(arguments['end'],'%Y-%m-%d') if arguments.get('end') else None
    except ValueError:
        abort(400,'Dates must use YYYY-MM-DD.')
    if start and end and end <= start:
        abort(400,'End date must be after start date.')
    result = summarize(user_id,scope,start,end,project_id)
    categories = arguments.get('category_id',type=int)
    wallet_id=arguments.get('wallet_id',type=int)
    currency=(arguments.get('currency') or '').strip().upper()
    if categories:
        Category.query.filter_by(id=categories,user_id=user_id).first_or_404()
    if wallet_id:
        Wallet.query.filter_by(id=wallet_id,user_id=user_id).first_or_404()
    if currency and currency not in CURRENCIES:
        abort(400,'Choose a supported wallet currency.')
    if categories or wallet_id or currency:
        def included(row):
            return (not categories or row.category_id==categories) and (not wallet_id or row.wallet_id==wallet_id) and (not currency or row.wallet.currency==currency)
        result.income_transactions = [row for row in result.income_transactions if included(row)]
        result.expense_transactions = [row for row in result.expense_transactions if included(row)]
        result.excluded_transactions = [row for row in result.excluded_transactions if included(row)]
        result.income = sum(result.converted_amounts[row.id] for row in result.income_transactions)
        result.expenses = sum(result.converted_amounts[row.id] for row in result.expense_transactions)
        result.excluded = sum(result.converted_amounts[row.id] for row in result.excluded_transactions)
    return result


def export_rows(result):
    rows=[]
    all_rows=result.income_transactions+result.expense_transactions+result.excluded_transactions
    matches={match.expense_id:match for match in StatementMatch.query.options(joinedload(StatementMatch.line).joinedload(StatementLine.statement)).filter(StatementMatch.expense_id.in_([row.id for row in all_rows])).all()} if all_rows else {}
    for collection,excluded in ((result.income_transactions,False),(result.expense_transactions,False),(result.excluded_transactions,True)):
        for row in collection:
            rows.append(SimpleNamespace(
                id=row.id,date=row.date,description=row.description,category=row.category,wallet=row.wallet,
                amount=result.converted_amounts[row.id],currency='GHS',
                transaction_type='excluded' if excluded else row.transaction_type,
                source_type=row.transaction_type,scope=transaction_scope(row),
                project_name=row.project.name if row.project else '',
                original_currency=row.original_currency or row.wallet.currency,
                reporting_rate=float(row.reporting_rate) if row.reporting_rate is not None else None,
                rate_date=row.rate_date.isoformat() if row.rate_date else '',rate_source=row.rate_source or 'dynamic_legacy',
                original_amount=row.original_amount if row.original_amount is not None else row.amount,
                reconciliation_status=matches[row.id].line.statement.status if row.id in matches else 'unmatched',
                statement_id=matches[row.id].line.statement_id if row.id in matches else None,
                tags=row.tags,notes=row.notes,excluded=excluded))
    return sorted(rows,key=lambda row:(row.date,row.id),reverse=True)


def spreadsheet_text(value):
    text=str(value or '')
    return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
