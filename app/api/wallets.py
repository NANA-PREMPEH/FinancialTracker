from flask import jsonify, request, g
from . import api_bp, require_api_key, paginate_query
from ..models import Wallet
from .. import db
from ..finance_planning import money
from ..auditing import record_audit
from ..currencies import CURRENCIES


@api_bp.route('/wallets',methods=['POST'])
@require_api_key('write_transactions')
def create_wallet():
    data=request.get_json(silent=True)
    if not isinstance(data,dict):
        return jsonify(error='JSON object required'),400
    name=str(data.get('name','')).strip()
    currency=str(data.get('currency','GHS')).upper()
    wallet_type=data.get('wallet_type','cash')
    if not name or len(name)>100 or currency not in CURRENCIES or wallet_type not in ('cash','bank','crypto','ewallet'):
        return jsonify(error='Provide a valid name, currency, and wallet type.'),400
    try:
        balance=money(data.get('balance',0))
    except ValueError as error:
        return jsonify(error=str(error)),400
    wallet=Wallet(user_id=g.api_user_id,name=name,currency=currency,wallet_type=wallet_type,balance=balance)
    db.session.add(wallet)
    db.session.flush()
    record_audit(g.api_user_id,'create','wallet',wallet.id,after={'name':name,'currency':currency,'opening_balance':str(balance)})
    db.session.commit()
    return jsonify(data=serialize_wallet(wallet)),201


def serialize_wallet(w):
    return {
        'id': w.id,
        'name': w.name,
        'balance': w.balance,
        'currency': w.currency,
        'icon': w.icon,
        'wallet_type': w.wallet_type,
        'account_number': w.account_number,
        'is_shared': w.is_shared,
    }


@api_bp.route('/wallets', methods=['GET'])
@require_api_key('read')
def list_wallets():
    wallets = Wallet.query.filter_by(user_id=g.api_user_id).all()
    return jsonify({'data': [serialize_wallet(w) for w in wallets]})


@api_bp.route('/wallets/<int:id>', methods=['GET'])
@require_api_key('read')
def get_wallet(id):
    w = Wallet.query.filter_by(id=id, user_id=g.api_user_id).first()
    if not w:
        return jsonify({'error': 'Wallet not found'}), 404
    return jsonify({'data': serialize_wallet(w)})
