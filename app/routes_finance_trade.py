from datetime import datetime
import secrets
from flask import Blueprint,Response,abort,flash,jsonify,redirect,render_template,request,url_for,send_file,current_app
from flask_login import current_user,login_required
from . import db
from .finance_trade import issue_document,pay_document,aging_report,accrual_report,credit_document,reverse_payment
from .finance_reporting import report_request
from .models import Project,TradeDocument,Wallet,Category
from .routes_financial_controls import csrf_token,verify_csrf
from .auditing import record_audit
from .financial_controls import assert_period_open
from .currencies import CURRENCIES

trade_bp=Blueprint('trade',__name__)


@trade_bp.get('/finance/documents')
@login_required
def documents():
    kind=request.args.get('kind','invoice')
    if kind not in ('invoice','bill'):
        abort(400,'Invalid document type.')
    aging=aging_report(current_user.id,kind)
    if request.args.get('format')=='csv':
        import csv,io
        from .finance_reporting import spreadsheet_text
        output=io.StringIO()
        writer=csv.writer(output)
        writer.writerow(['Document','Counterparty','Due date','Days overdue','Aging band','Outstanding','Original currency','Outstanding GHS','Accounting basis'])
        for row in aging['documents']:
            writer.writerow([spreadsheet_text(row['number']),spreadsheet_text(row['counterparty']),row['due_date'],row['days_overdue'],row['band'],row['outstanding'],row['currency'],row['reporting_amount'],'Accrual outstanding'])
        return Response(output.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename={kind}_aging.csv'})
    if request.args.get('format')=='json':
        return jsonify(aging)
    return render_template('finance_documents.html',kind=kind,aging=aging,
        documents=TradeDocument.query.filter_by(user_id=current_user.id,kind=kind).order_by(TradeDocument.issue_date.desc(),TradeDocument.id.desc()).limit(200).all(),
        projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),
        categories=Category.query.filter_by(user_id=current_user.id).order_by(Category.name).all(),
        currencies=CURRENCIES,csrf_token=csrf_token(),today=datetime.utcnow().strftime('%Y-%m-%d'))


@trade_bp.post('/finance/documents')
@login_required
def create_document():
    verify_csrf()
    descriptions=request.form.getlist('description')
    quantities=request.form.getlist('quantity')
    prices=request.form.getlist('unit_price')
    if not len(descriptions)==len(quantities)==len(prices):
        abort(400,'Line item fields must have matching lengths.')
    try:
        document=issue_document(current_user.id,request.form,[dict(description=d,quantity=q,unit_price=p) for d,q,p in zip(descriptions,quantities,prices) if d.strip()])
        db.session.commit()
    except (ValueError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('trade.document_detail',document_id=document.id))


@trade_bp.get('/finance/documents/<int:document_id>')
@login_required
def document_detail(document_id):
    document=TradeDocument.query.filter_by(id=document_id,user_id=current_user.id).first_or_404()
    return render_template('finance_document_detail.html',document=document,
        wallets=Wallet.query.filter_by(user_id=current_user.id).all(),csrf_token=csrf_token(),
        payment_key=secrets.token_urlsafe(24),today=datetime.utcnow().strftime('%Y-%m-%d'))


@trade_bp.post('/finance/documents/<int:document_id>/attachment')
@login_required
def attach(document_id):
    from pathlib import Path
    from hashlib import sha256
    from werkzeug.utils import secure_filename
    verify_csrf()
    document=TradeDocument.query.filter_by(id=document_id,user_id=current_user.id).first_or_404()
    upload=request.files.get('file')
    if not upload:
        abort(400,'Choose a PDF, PNG, or JPEG attachment.')
    content=upload.read(10*1024*1024+1)
    if not content or len(content)>10*1024*1024:
        abort(400,'Attachments must be between 1 byte and 10 MB.')
    extension='.pdf' if content.startswith(b'%PDF-') else ('.png' if content.startswith(b'\x89PNG\r\n\x1a\n') else ('.jpg' if content.startswith(b'\xff\xd8\xff') else None))
    if extension is None:
        abort(400,'The attachment must be a PDF, PNG, or JPEG file.')
    root=(Path(current_app.instance_path)/'financial_documents').resolve()
    root.mkdir(parents=True,exist_ok=True)
    name=secrets.token_hex(24)+extension
    target=root/name
    with target.open('xb') as stream:
        stream.write(content)
    try:
        before={'path':document.attachment_path,'sha256':document.attachment_sha256}
        document.attachment_path=name
        document.attachment_name=(Path(secure_filename(upload.filename or 'attachment')).stem[:130] or 'attachment')+extension
        document.attachment_sha256=sha256(content).hexdigest()
        record_audit(current_user.id,'attach','trade_document',document.id,before,{'path':name,'sha256':document.attachment_sha256})
        db.session.commit()
    except Exception:
        db.session.rollback()
        target.unlink(missing_ok=True)
        raise
    return redirect(url_for('trade.document_detail',document_id=document.id))


@trade_bp.get('/finance/documents/<int:document_id>/attachment')
@login_required
def download_attachment(document_id):
    from pathlib import Path
    document=TradeDocument.query.filter_by(id=document_id,user_id=current_user.id).first_or_404()
    if not document.attachment_path:
        abort(404)
    root=(Path(current_app.instance_path)/'financial_documents').resolve()
    target=(root/document.attachment_path).resolve()
    if target.parent!=root or not target.is_file():
        abort(404)
    return send_file(target,as_attachment=True,download_name=document.attachment_name)


@trade_bp.post('/finance/documents/<int:document_id>/pay')
@login_required
def payment(document_id):
    verify_csrf()
    try:
        pay_document(current_user.id,document_id,request.form.get('wallet_id',type=int),request.form.get('amount'),request.form.get('date',''),
            request.form.get('payment_key'),request.form.get('existing_expense_id',type=int))
        db.session.commit()
    except (ValueError,TypeError) as error:
        db.session.rollback()
        abort(400,str(error))
    flash('Payment recorded and linked to its wallet transaction.','success')
    return redirect(url_for('trade.document_detail',document_id=document_id))


@trade_bp.post('/finance/documents/<int:document_id>/cancel')
@login_required
def cancel(document_id):
    verify_csrf()
    document=TradeDocument.query.filter_by(id=document_id,user_id=current_user.id).with_for_update().first_or_404()
    reason=(request.form.get('reason') or '').strip()
    if document.payments or not reason:
        abort(400,'Only unpaid documents can be cancelled; a reason is required.')
    assert_period_open(db.session,current_user.id,[datetime.combine(document.issue_date,datetime.min.time())])
    document.status='cancelled'
    record_audit(current_user.id,'cancel','trade_document',document.id,reason=reason)
    db.session.commit()
    return redirect(url_for('trade.document_detail',document_id=document_id))


@trade_bp.post('/finance/documents/<int:document_id>/credit')
@login_required
def credit(document_id):
    verify_csrf()
    try:
        credit_document(current_user.id,document_id,request.form.get('amount'),request.form.get('reason',''))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('trade.document_detail',document_id=document_id))


@trade_bp.post('/finance/payments/<int:payment_id>/reverse')
@login_required
def reverse(payment_id):
    verify_csrf()
    try:
        payment=reverse_payment(current_user.id,payment_id,request.form.get('date',''),request.form.get('reason',''))
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        abort(400,str(error))
    return redirect(url_for('trade.document_detail',document_id=payment.document_id))


@trade_bp.get('/finance/basis-report')
@login_required
def basis_report():
    cash=report_request(current_user.id,request.args)
    try:
        start=datetime.strptime(request.args['start'],'%Y-%m-%d') if request.args.get('start') else None
        end=datetime.strptime(request.args['end'],'%Y-%m-%d') if request.args.get('end') else None
    except ValueError:
        abort(400,'Invalid date.')
    accrual=accrual_report(current_user.id,cash.scope,start,end,request.args.get('project_id',type=int))
    if request.args.get('format')=='json':
        return jsonify(cash=cash.as_dict(),accrual=accrual)
    return render_template('finance_basis_report.html',cash=cash.as_dict(),accrual=accrual)
