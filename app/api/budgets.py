from flask import jsonify, request, g
from . import api_bp, require_api_key
from ..models import Budget, Category, Expense
from .. import db
from datetime import datetime, timedelta
from sqlalchemy import func
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def serialize_budget(b):
    # Calculate spent amount
    now = datetime.utcnow()
    if b.period == 'weekly':
        start = now - timedelta(days=now.weekday())
    elif b.period == 'yearly':
        start = datetime(now.year, 1, 1)
    else:
        start = datetime(now.year, now.month, 1)

    spent = b.spent

    return {
        'id': b.id,
        'category': b.category.name if b.category else None,
        'category_id': b.category_id,
        'amount': b.amount,
        'period': b.period,
        'spent': float(spent),
        'remaining': b.amount - float(spent),
        'percent_used': round((float(spent) / b.amount * 100), 1) if b.amount > 0 else 0,
    }


@api_bp.route('/budgets', methods=['GET'])
@require_api_key('read')
def list_budgets():
    budgets = Budget.query.filter_by(user_id=g.api_user_id).all()
    return jsonify({'data': [serialize_budget(b) for b in budgets]})


@api_bp.route('/budgets', methods=['POST'])
@require_api_key('write_budgets')
def create_budget():
    data = request.get_json()
    if not isinstance(data,dict) or not data:
        return jsonify({'error': 'JSON body required'}), 400

    try:
        category_id = int(data.get('category_id', 0))
        amount = Decimal(str(data.get('amount', '')))
        if not amount.is_finite() or amount <= 0:
            raise ValueError()
        amount = amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
        if amount <= 0:
            raise ValueError()
    except (ValueError, TypeError, InvalidOperation):
        return jsonify({'error': 'A valid category and positive finite amount are required.'}), 400
    if not Category.query.filter_by(id=category_id, user_id=g.api_user_id).first():
        return jsonify({'error': 'Category not found.'}), 404
    period = data.get('period', 'monthly')
    if period not in ('weekly', 'monthly', 'yearly'):
        return jsonify({'error': 'Period must be weekly, monthly, or yearly.'}), 400
    b = Budget(
        user_id=g.api_user_id,
        category_id=category_id,
        amount=float(amount),
        period=period,
    )
    db.session.add(b)
    db.session.commit()
    return jsonify({'data': serialize_budget(b)}), 201
