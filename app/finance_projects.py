"""Project cash performance, estimates, budgets, and funding traceability."""
from .finance import summarize
from .models import CapitalAllocation,Project,ProjectBudgetLine,TradeDocument
from .utils import get_exchange_rate


def project_performance(user_id,project_id):
    project=Project.query.filter_by(id=project_id,user_id=user_id).first_or_404()
    cash=summarize(user_id,'projects',project_id=project.id)
    budgets=ProjectBudgetLine.query.filter_by(user_id=user_id,project_id=project.id).all()
    overhead_categories={b.category_id for b in budgets if b.is_overhead}
    overhead=sum(cash.converted_amounts[e.id] for e in cash.expense_transactions if e.category_id in overhead_categories)
    direct=cash.expenses-overhead
    currency=project.wallet.currency if project.wallet else 'GHS'
    rate=1 if currency=='GHS' else get_exchange_rate(currency,'GHS')
    expected_income=float(project.total_income)*rate
    expected_cost=float(project.total_cost)*rate
    invoices=TradeDocument.query.filter_by(user_id=user_id,project_id=project.id,kind='invoice',status='issued').all()
    billed=sum(float(d.total*d.reporting_rate) for d in invoices)
    receivable=sum(float(d.outstanding*d.reporting_rate) for d in invoices)
    allocations=CapitalAllocation.query.filter_by(user_id=user_id,project_id=project.id).all()
    capital=sum(float(a.amount) for a in allocations)
    categories=[]
    bills=TradeDocument.query.filter_by(user_id=user_id,project_id=project.id,kind='bill',status='issued').all()
    for budget in budgets:
        rows=[e for e in cash.expense_transactions if e.category_id==budget.category_id]
        spent=sum(cash.converted_amounts[e.id] for e in rows)
        category_bills=[bill for bill in bills if bill.category_id==budget.category_id]
        paid_bill_ids={payment.expense_id for bill in category_bills for payment in bill.payments}
        incurred=sum(cash.converted_amounts[row.id] for row in rows if row.id not in paid_bill_ids)+sum(float(bill.total*bill.reporting_rate) for bill in category_bills)
        committed=sum(float(bill.outstanding*bill.reporting_rate) for bill in category_bills)
        exposure=max(spent,incurred)
        percent=exposure/float(budget.amount)*100 if budget.amount else (100 if exposure else 0)
        categories.append(dict(id=budget.id,category=budget.category.name,category_id=budget.category_id,budget=float(budget.amount),spent=spent,
            variance=float(budget.amount)-spent,incurred=incurred,committed=committed,percent=percent,warning=percent>=budget.warning_percent,overhead=budget.is_overhead,
            transactions=[dict(id=e.id,description=e.description,amount=cash.converted_amounts[e.id]) for e in rows]))
    return dict(id=project.id,name=project.name,currency='GHS',expected_income=expected_income,expected_cost=expected_cost,expected_profit=expected_income-expected_cost,
        income_received=cash.income,direct_costs=direct,overheads=overhead,realized_profit=cash.result,
        income_variance=cash.income-expected_income,cost_variance=cash.expenses-expected_cost,profit_variance=cash.result-(expected_income-expected_cost),
        margin=cash.result/cash.income*100 if cash.income else None,return_on_capital=cash.result/capital*100 if capital>0 else None,
        invoices=billed,outstanding=receivable,capital=capital,budgets=categories,
        legacy_payment_income=float(project.paid_income)*rate,legacy_payment_expenses=float(project.paid_expense)*rate,
        allocations=[dict(id=a.id,amount=float(a.amount),source=a.funding_source,date=a.date.isoformat(),equity_transaction_id=a.equity_transaction_id,expense_id=a.expense_id) for a in allocations])
