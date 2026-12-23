"""Shared financial classification and reporting primitives.

All dashboards and reports should use these helpers so project money, personal
money, transfers, and financing flows are treated consistently.
"""
from dataclasses import dataclass, field
from typing import Optional
from decimal import Decimal,ROUND_HALF_UP

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import joinedload

from .models import ContractPayment, DebtorPayment, Category, Expense, FinancialSummary, TransactionClassification
from .utils import get_exchange_rate


VALID_SCOPES = ('personal', 'projects', 'combined', 'unclassified')
TRANSFER_TYPES = ('transfer', 'transfer_in', 'transfer_out')
FINANCING_TYPES = (
    'liability', 'debt_recovery', 'owner_contribution', 'owner_withdrawal',
    'project_reimbursement', 'project_loan', 'profit_distribution',
    'capital_in','capital_out','ownership_in','ownership_out',
)
FINANCING_TAGS = (
    'transfer', 'loan_received', 'debt_lent', 'debt_payment',
    'owner_contribution', 'owner_withdrawal', 'project_reimbursement',
    'project_loan', 'profit_distribution',
    'project_funding',
)


def normalize_scope(value: Optional[str]) -> str:
    value = (value or 'personal').strip().lower()
    return value if value in VALID_SCOPES else 'personal'


def project_category_ids(user_id):
    """SQL subquery identifying legacy records that still need classification."""
    return Category.query.with_entities(Category.id).filter(
        Category.user_id == user_id,
        func.lower(Category.name).like('%project%'),
    )


def scope_filter(user_id, scope):
    """Return the canonical SQL condition for a requested financial scope."""
    if scope == "project_profit":
        return or_(scope_filter(user_id, "projects"), scope_filter(user_id, "unclassified"))
    scope = normalize_scope(scope)
    legacy = Expense.category_id.in_(project_category_ids(user_id))
    reviewed_personal = Expense.id.in_(TransactionClassification.query.with_entities(TransactionClassification.expense_id).filter_by(user_id=user_id, scope='personal'))
    unclassified = and_(Expense.project_id.is_(None), legacy, ~reviewed_personal)
    if scope == 'projects':
        return Expense.project_id.isnot(None)
    if scope == 'unclassified':
        return unclassified
    if scope == 'personal':
        return and_(Expense.project_id.is_(None), or_(~legacy, reviewed_personal))
    return ~unclassified  # combined contains classified personal + project only


def transfer_filter():
    tags = func.lower(func.coalesce(Expense.tags, ''))
    description = func.lower(func.coalesce(Expense.description, ''))
    return or_(
        Expense.transaction_type.in_(TRANSFER_TYPES),
        tags.like('%transfer%'),
        description.like('transfer %'),
    )


def financing_filter():
    tags = func.lower(func.coalesce(Expense.tags, ''))
    tag_filters = [tags.like(f'%{tag}%') for tag in FINANCING_TAGS]
    return or_(and_(Expense.capital_role.isnot(None), Expense.transaction_type != 'expense'), Expense.transaction_type.in_(FINANCING_TYPES), *tag_filters)


def operating_filter():
    """Exclude internal movements and balance-sheet financing from operations."""
    return and_(~transfer_filter(), ~financing_filter())


def scoped_transactions(user_id, scope='personal', start=None, end=None,
                        project_id=None, operating_only=False):
    query = Expense.query.filter(Expense.user_id == user_id, scope_filter(user_id, scope))
    if start is not None:
        query = query.filter(Expense.date >= start)
    if end is not None:
        query = query.filter(Expense.date < end)
    if project_id is not None:
        query = query.filter(Expense.project_id == project_id)
    if operating_only:
        query = query.filter(operating_filter())
    return query


def reporting_amount(row, currency='GHS', rates=None):
    """Match wallet storage semantics and convert each row before aggregation."""
    rates = rates if rates is not None else {}
    source = (row.wallet.currency if row.wallet else 'GHS') or 'GHS'
    source = source.upper().strip()
    original = (row.original_currency or source).upper().strip()
    amount = float(row.amount or 0)
    def rounded(value):
        return float(Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    if currency=='GHS' and row.reporting_rate is not None:
        return rounded(amount*float(row.reporting_rate))
    if source == 'GHS' and original != source and row.original_amount is not None and abs(amount - float(row.original_amount)) < .01:
        source = original
        amount = float(row.original_amount)
    if source != currency:
        key = (source, currency)
        if key not in rates:
            rates[key] = get_exchange_rate(*key)
        amount *= rates[key]
    return rounded(amount)


def transaction_scope(transaction) -> str:
    if transaction.project_id is not None:
        return 'projects'
    if transaction.scope_decision and transaction.scope_decision.scope == 'personal':
        return 'personal'
    category_name = (transaction.category.name if transaction.category else '').lower()
    return 'unclassified' if 'project' in category_name else 'personal'


def is_transfer(row):
    return (
        (row.transaction_type or '').lower() in TRANSFER_TYPES
        or 'transfer' in (row.tags or '').lower()
        or (row.description or '').lower().startswith('transfer ')
        or (row.category is not None and row.category.name.lower() == 'transfer')
    )


def operating_type(row):
    transaction_type = (row.transaction_type or 'expense').lower()
    tags = (row.tags or '').lower()
    category = (row.category.name if row.category else '').lower()
    if ((getattr(row, "capital_role", None) and transaction_type != "expense") or is_transfer(row) or transaction_type in FINANCING_TYPES
            or any(tag in tags for tag in FINANCING_TAGS)
            or category in ('money lent', 'debt payment', 'loan received')):
        return 'excluded'
    return transaction_type if transaction_type in ('income', 'expense') else 'excluded'


@dataclass
class FinancialSummaryResult:
    scope: str
    income: float = 0.0
    expenses: float = 0.0
    excluded: float = 0.0
    income_transactions: list = field(default_factory=list)
    expense_transactions: list = field(default_factory=list)
    excluded_transactions: list = field(default_factory=list)
    converted_amounts: dict = field(default_factory=dict)

    @property
    def result(self):
        return self.income - self.expenses

    def as_dict(self, include_transactions=False):
        data = {
            'scope': self.scope, 'income': self.income,
            'expenses': self.expenses, 'result': self.result,
            'excluded': self.excluded,
            'currency': 'GHS',
            'formula': 'operating income - operating expenses',
        }
        if include_transactions:
            for name in ('income_transactions', 'expense_transactions', 'excluded_transactions'):
                data[name] = [dict(_serialize(t), reporting_amount=self.converted_amounts[t.id]) for t in getattr(self, name)]
        return data


def summarize(user_id, scope='personal', start=None, end=None, project_id=None):
    """Calculate an explainable cash-basis operating result."""
    if scope != "project_profit":
        scope = normalize_scope(scope)
    rows = scoped_transactions(user_id, scope, start, end, project_id).options(joinedload(Expense.wallet), joinedload(Expense.category),joinedload(Expense.scope_decision),joinedload(Expense.project)).all()
    result = FinancialSummaryResult(scope=scope)
    rates = {}
    for row in rows:
        amount = reporting_amount(row, rates=rates)
        result.converted_amounts[row.id] = amount
        transaction_type = operating_type(row)
        if transaction_type=='excluded':
            result.excluded += amount
            result.excluded_transactions.append(row)
        elif transaction_type == 'income':
            result.income += amount
            result.income_transactions.append(row)
        elif transaction_type == 'expense':
            result.expenses += amount
            result.expense_transactions.append(row)
    return result


def _serialize(row):
    return {
        'id': row.id,
        'date': row.date.isoformat() if row.date else None,
        'description': row.description,
        'amount': float(row.amount or 0),
        'transaction_type': row.transaction_type,
        'category': row.category.name if row.category else None,
        'wallet': row.wallet.name if row.wallet else None,
        'project_id': row.project_id,
        'scope': transaction_scope(row),
    }


def analytics_projection(user_id, scope, project_id=None, today=None):
    """Build every chart from the same classified, converted transaction set."""
    from datetime import datetime
    from dateutil.relativedelta import relativedelta
    today = today or datetime.utcnow()
    summary = summarize(user_id, scope, project_id=project_id)
    months, categories = {}, {}

    def empty():
        return dict(income=0., actual_income=0., expense=0., actual_expense=0., project_profit=0.)

    for rows, kind in ((summary.income_transactions, 'income'), (summary.expense_transactions, 'expense')):
        for row in rows:
            amount = summary.converted_amounts[row.id]
            bucket = months.setdefault((row.date.year, row.date.month), empty())
            bucket[kind] += amount
            bucket['actual_' + kind] += amount
            if kind == 'expense' and row.category:
                entry = categories.setdefault(row.category_id, [row.category.name, row.category.icon, 0.])
                entry[2] += amount
    # Include scoped financing receipts and outflows in gross cash movement.
    for row in summary.excluded_transactions:
        entry_type = (row.transaction_type or 'expense').lower()
        if is_transfer(row) or entry_type not in ('income', 'expense', 'debt_recovery'):
            continue
        bucket = months.setdefault((row.date.year, row.date.month), empty())
        bucket['income' if entry_type == 'debt_recovery' else entry_type] += summary.converted_amounts[row.id]

    profit = summarize(user_id, 'project_profit', project_id=project_id)
    for rows, sign in ((profit.income_transactions, 1), (profit.expense_transactions, -1)):
        for row in rows:
            bucket = months.setdefault((row.date.year, row.date.month), empty())
            bucket['project_profit'] += sign * profit.converted_amounts[row.id]

    from flask import current_app
    from pathlib import Path
    import json

    # A historical report can use its own conversion basis without changing ledger rates.
    basis_path = Path(current_app.instance_path) / 'monthly_report_rates' / f'{user_id}.json'
    report_rates = json.loads(basis_path.read_text(encoding='utf8')) if basis_path.exists() else {}
    breakdown = {}
    # Annual Overview covers the whole account, including pending classifications.
    account_months = {}
    rates = {}
    transactions = Expense.query.filter_by(user_id=user_id).options(
        joinedload(Expense.wallet), joinedload(Expense.category), joinedload(Expense.scope_decision)
    )
    for row in transactions:
        kind = operating_type(row)
        period = (row.date.year, row.date.month)
        report = breakdown.setdefault(period, empty())
        entry_type = (row.transaction_type or 'expense').lower()
        if entry_type in ('income', 'expense') and not is_transfer(row):
            currency = row.wallet.currency if row.wallet else 'GHS'
            rate = report_rates.get(row.date.strftime('%Y-%m'), {}).get(currency)
            ledger_amount = summary.converted_amounts.get(row.id)
            if ledger_amount is None:
                ledger_amount = reporting_amount(row, rates=rates)
            amount = float(row.amount) * rate if rate is not None else ledger_amount
            report[entry_type] += amount
            if kind in ('income', 'expense'):
                report['actual_' + kind] += amount
                if transaction_scope(row) in ('projects', 'unclassified'):
                    report['project_profit'] += amount if kind == 'income' else -amount
            annual_month = account_months.setdefault(period, empty())
            annual_month[entry_type] += ledger_amount
            category = (row.category.name if row.category else '').lower()
            tags = (row.tags or '').lower()
            debt_outflow = entry_type == 'expense' and (
                category in ('money lent', 'debt payment') or 'debt_lent' in tags or 'debt_payment' in tags
            )
            if not debt_outflow:
                annual_month['actual_' + entry_type] += ledger_amount

    for model, date_column in ((DebtorPayment, DebtorPayment.date),
                               (ContractPayment, ContractPayment.payment_date)):
        payments = model.query.with_entities(date_column, model.amount).filter_by(user_id=user_id)
        for date, amount in payments:
            period = (date.year, date.month)
            breakdown.setdefault(period, empty())['income'] += amount
            account_months.setdefault(period, empty())['income'] += amount

    def historical_totals(record, debt_outflows):
        income = record.total_income or 0.
        expense = record.total_expense or 0.
        return dict(income=income, actual_income=income, expense=expense,
                    actual_expense=expense - debt_outflows)

    annual_summaries = {}
    historical_years = set()
    for record in FinancialSummary.query.filter_by(user_id=user_id):
        historical_years.add(record.year)
        if record.month is None:
            annual_summaries[record.year] = record
        else:
            period = (record.year, record.month)
            live = account_months.get(period, empty())
            account_months[period] = historical_totals(record, live['expense'] - live['actual_expense'])

    years = {}
    for (year, month), totals in account_months.items():
        annual = years.setdefault(year, empty())
        for field in ('income', 'expense', 'actual_income', 'actual_expense'):
            annual[field] += totals[field]

    for year, record in annual_summaries.items():
        live = years.get(year, empty())
        years[year] = historical_totals(record, live['expense'] - live['actual_expense'])
    for year, totals in years.items():
        totals['historical'] = year in historical_years

    monthly_breakdown = []
    yearly_data = []
    for offset in range(11, -1, -1):
        start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - relativedelta(months=offset)
        end = start + relativedelta(months=1)
        monthly_breakdown.append(dict(breakdown.get((start.year, start.month), empty()), month=start.strftime('%b %Y'), start=start.strftime('%Y-%m-%d'), end=end.strftime('%Y-%m-%d')))
        yearly_data.append(dict(months.get((start.year, start.month), empty()), month=start.strftime('%b %Y'), start=start.strftime('%Y-%m-%d'), end=end.strftime('%Y-%m-%d')))
    ordered_categories=sorted(categories.items(),key=lambda pair:pair[1][2],reverse=True)
    return dict(
        historical_report_rates=bool(report_rates), monthly_breakdown=monthly_breakdown, monthly_data=yearly_data[-6:], yearly_data=yearly_data,
        annual_data=[dict(years[year], year=year) for year in sorted(years, reverse=True)],
        category_data=[value for key,value in ordered_categories],category_ids=[key for key,value in ordered_categories],
    )
