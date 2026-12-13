from flask import Blueprint,abort,jsonify,redirect,render_template,request,url_for
from flask_login import current_user,login_required
from . import db
from .finance_currency import currency_report,value_wallet
from .finance import summarize
from .models import Wallet
from .routes_financial_controls import csrf_token,verify_csrf

currency_finance_bp=Blueprint('currency_finance',__name__)


@currency_finance_bp.get('/finance/currency')
@login_required
def overview():
    result=currency_report(current_user.id)
    cash=summarize(current_user.id,'combined')
    result['combined_cash_result']=cash.result
    result['operating_result_before_verified_fx']=cash.result-result['realized_total']
    if request.args.get('format')=='json':
        return jsonify(result)
    return render_template('finance_currency.html',result=result,wallets=Wallet.query.filter_by(user_id=current_user.id).all(),csrf_token=csrf_token())


@currency_finance_bp.post('/finance/currency/valuation')
@login_required
def valuation():
    verify_csrf()
    try:
        value_wallet(current_user.id,request.form.get('wallet_id',type=int),request.form.get('manual_rate') or None)
        db.session.commit()
    except (ValueError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('currency_finance.overview'))
