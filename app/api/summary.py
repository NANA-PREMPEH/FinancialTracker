"""Canonical scoped API summary in GHS reporting currency."""
from collections import defaultdict
from datetime import datetime
from flask import jsonify,g,request
from . import api_bp,require_api_key
from ..finance import normalize_scope
from ..finance_reporting import report_request
from ..models import Wallet,Goal,Creditor,NetWorthSnapshot
from ..utils import get_exchange_rate


@api_bp.route('/summary',methods=['GET'])
@require_api_key('read')
def dashboard_summary():
    uid=g.api_user_id
    scope=normalize_scope(request.args.get('scope'))
    now=datetime.utcnow()
    total=report_request(uid,request.args)
    monthly_rows=[row for row in total.expense_transactions if row.date>=datetime(now.year,now.month,1)]
    monthly_expense=sum(total.converted_amounts[row.id] for row in monthly_rows)
    yearly_expense=sum(total.converted_amounts[row.id] for row in total.expense_transactions if row.date>=datetime(now.year,1,1))
    rates={}
    def base(amount,currency):
        currency=currency or 'GHS'
        if currency not in rates:
            rates[currency]=1 if currency=='GHS' else get_exchange_rate(currency,'GHS')
        return float(amount or 0)*rates[currency]
    wallet_balance=sum(base(w.balance,w.currency) for w in Wallet.query.filter_by(user_id=uid))
    total_debt=sum(base(c.amount,c.currency) for c in Creditor.query.filter(Creditor.user_id==uid,Creditor.amount>0))
    goals=Goal.query.filter_by(user_id=uid).all()
    categories=defaultdict(float)
    for row in monthly_rows:
        categories[row.category.name]+=total.converted_amounts[row.id]
    snapshot=NetWorthSnapshot.query.filter_by(user_id=uid).order_by(NetWorthSnapshot.date.desc()).first()
    return jsonify(data=dict(scope=scope,currency='GHS',total_income=total.income,total_expense=total.expenses,
        monthly_expense=monthly_expense,yearly_expense=yearly_expense,operating_result=total.result,
        wallet_balance=wallet_balance,total_debt=total_debt,liquid_net_worth=wallet_balance-total_debt,
        net_worth=float(snapshot.net_worth) if snapshot else wallet_balance-total_debt,
        net_worth_basis='Latest recorded net-worth snapshot' if snapshot else 'Wallet balances minus recorded debt; other assets excluded',
        goals_total=len(goals),goals_completed=sum((goal.current_amount or 0)>=goal.target_amount for goal in goals),
        category_spending=[dict(category=name,amount=amount) for name,amount in sorted(categories.items(),key=lambda item:item[1],reverse=True)[:10]],
        transaction_count=len(total.income_transactions)+len(total.expense_transactions)+len(total.excluded_transactions)))
