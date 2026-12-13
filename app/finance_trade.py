"""Receivable/payable lifecycle and cash/accrual reporting."""
from datetime import datetime,date
from decimal import Decimal,InvalidOperation
import secrets
from . import db
from .auditing import record_audit,snapshot_transaction
from .finance import summarize,normalize_scope
from .finance_planning import money
from .financial_controls import assert_period_open
from .models import Category,Expense,Project,TradeDocument,TradeLine,TradePayment,TransactionClassification,Wallet
from .utils import get_exchange_rate,apply_transaction_to_wallet


def issue_document(user_id,data,lines):
    kind=data.get('kind')
    if kind not in ('invoice','bill'):
        raise ValueError('Choose an invoice or supplier bill.')
    counterparty=str(data.get('counterparty') or '').strip()
    if not counterparty or len(counterparty)>200:
        raise ValueError('Enter a counterparty name of up to 200 characters.')
    currency=str(data.get('currency') or 'GHS').upper()
    from .currencies import CURRENCIES
    if currency not in CURRENCIES:
        raise ValueError('Choose a supported currency.')
    project_id=data.get('project_id')
    category_id=data.get('category_id')
    category=None
    if category_id:
        category=Category.query.filter_by(id=int(category_id),user_id=user_id).first()
        if not category:
            raise ValueError('Category not found.')
    project=None
    if project_id:
        project=Project.query.filter_by(id=int(project_id),user_id=user_id).first()
        if not project:
            raise ValueError('Project not found.')
    issue=datetime.strptime(data.get('issue_date',''),'%Y-%m-%d').date()
    due=datetime.strptime(data.get('due_date',''),'%Y-%m-%d').date()
    if due<issue:
        raise ValueError('Due date cannot precede issue date.')
    assert_period_open(db.session,user_id,[datetime.combine(issue,datetime.min.time())])
    if not lines or len(lines)>100:
        raise ValueError('Provide between 1 and 100 line items.')
    validated=[]
    for line in lines:
        try:
            quantity=Decimal(str(line.get('quantity',1)))
        except InvalidOperation:
            raise ValueError('Invalid quantity.')
        price=money(line.get('unit_price',0))
        description=str(line.get('description','')).strip()
        if not quantity.is_finite() or quantity<=0 or quantity>Decimal('100000000000') or quantity.as_tuple().exponent < -4 or price<0 or not description or len(description)>300:
            raise ValueError('Line items require a description, positive quantity, and nonnegative price.')
        validated.append(TradeLine(description=description,quantity=quantity,unit_price=price))
    document=TradeDocument(user_id=user_id,project_id=project.id if project else None,category_id=category.id if category else None,kind=kind,
        number=('INV' if kind=='invoice' else 'BILL')+'-'+datetime.utcnow().strftime('%Y%m%d')+'-'+secrets.token_hex(4).upper(),
        counterparty=counterparty,currency=currency,reporting_rate=1 if currency=='GHS' else get_exchange_rate(currency,'GHS'),
        issue_date=issue,due_date=due,status='issued',notes=str(data.get('notes',''))[:5000],lines=validated)
    if document.total<=0:
        raise ValueError('The document total must be positive.')
    db.session.add(document)
    db.session.flush()
    record_audit(user_id,'issue','trade_document',document.id,after={'number':document.number,'total':str(document.total),'currency':currency})
    return document


def pay_document(user_id,document_id,wallet_id,amount,payment_date,idempotency_key,existing_expense_id=None):
    if not idempotency_key or len(idempotency_key)>64:
        raise ValueError('A payment reference is required.')
    document=TradeDocument.query.filter_by(id=document_id,user_id=user_id).with_for_update().populate_existing().first_or_404()
    previous=TradePayment.query.filter_by(user_id=user_id,idempotency_key=idempotency_key).first()
    if previous:
        if previous.document_id!=document_id:
            raise ValueError('Payment reference already used for another document.')
        return previous
    amount=money(amount)
    if document.status!='issued' or amount<=0 or amount>document.outstanding:
        raise ValueError('Payment must be positive and cannot exceed the outstanding balance.')
    day=datetime.strptime(payment_date,'%Y-%m-%d')
    if day.date()<document.issue_date:
        raise ValueError('Payment date cannot precede the document issue date.')
    assert_period_open(db.session,user_id,[day])
    tx_type='income' if document.kind=='invoice' else 'expense'
    if existing_expense_id:
        expense=Expense.query.filter_by(id=existing_expense_id,user_id=user_id).with_for_update().first_or_404()
        if expense.trade_payment or expense.transaction_type!=tx_type or expense.project_id!=document.project_id:
            raise ValueError('Existing transaction is allocated or has a different type or project.')
        expected=float(amount)*(1 if document.currency==expense.wallet.currency else get_exchange_rate(document.currency,expense.wallet.currency))
        if abs(expected-float(expense.amount))>.01 or expense.date.date()!=day.date():
            raise ValueError('The existing transaction amount and date must match the payment.')
    else:
        wallet=Wallet.query.filter_by(id=wallet_id,user_id=user_id).with_for_update().populate_existing().first_or_404()
        conversion=1 if document.currency==wallet.currency else get_exchange_rate(document.currency,wallet.currency)
        category=Category.query.filter_by(user_id=user_id,id=document.category_id).first() if document.category_id else Category.query.filter_by(user_id=user_id,name='Invoices' if tx_type=='income' else 'Supplier Bills').first()
        if not category:
            category=Category(user_id=user_id,name='Invoices' if tx_type=='income' else 'Supplier Bills',icon='receipt')
            db.session.add(category)
            db.session.flush()
        expense=Expense(user_id=user_id,wallet_id=wallet.id,category_id=category.id,project_id=document.project_id,
            amount=float(money(float(amount)*conversion)),original_amount=float(amount),original_currency=document.currency,
            description=f'{document.number}: {document.counterparty}',transaction_type=tx_type,date=day,income_source=document.counterparty if tx_type=='income' else None)
        expense._classification_rules_applied=True
        if not document.project_id:
            expense.scope_decision=TransactionClassification(user_id=user_id,scope='personal')
        apply_transaction_to_wallet(wallet,tx_type,expense.amount)
        db.session.add(expense)
        db.session.flush()
        record_audit(user_id,'create','expense',expense.id,after=snapshot_transaction(expense))
    payment=TradePayment(user_id=user_id,document_id=document.id,expense_id=expense.id,amount=amount,date=day.date(),idempotency_key=idempotency_key)
    db.session.add(payment)
    db.session.flush()
    record_audit(user_id,'payment','trade_document',document.id,after={'amount':str(amount),'expense_id':expense.id})
    return payment


def aging_report(user_id,kind,today=None):
    today=today or date.today()
    totals={key:0. for key in ('current','1–30','31–60','61–90','90+')}
    rows=[]
    for document in TradeDocument.query.filter_by(user_id=user_id,kind=kind,status='issued'):
        if document.outstanding<=0:
            continue
        days=(today-document.due_date).days
        band='current' if days<=0 else ('1–30' if days<=30 else ('31–60' if days<=60 else ('61–90' if days<=90 else '90+')))
        amount=float(document.outstanding*document.reporting_rate)
        totals[band]+=amount
        rows.append(dict(id=document.id,number=document.number,counterparty=document.counterparty,due_date=document.due_date.isoformat(),days_overdue=max(days,0),band=band,outstanding=float(document.outstanding),currency=document.currency,reporting_amount=amount))
    return dict(currency='GHS',totals=totals,documents=rows)


def credit_document(user_id,document_id,amount,reason):
    document=TradeDocument.query.filter_by(id=document_id,user_id=user_id).with_for_update().populate_existing().first_or_404()
    amount=money(amount)
    if document.status!='issued' or amount<=0 or amount>document.outstanding or not reason.strip():
        raise ValueError('Credit must be positive, within the unpaid balance, and have a reason.')
    assert_period_open(db.session,user_id,[datetime.combine(document.issue_date,datetime.min.time())])
    before={'total':str(document.total)}
    document.lines.append(TradeLine(description='Credit: '+reason[:290],quantity=Decimal(1),unit_price=-amount))
    record_audit(user_id,'credit','trade_document',document.id,before,{'total':str(document.total)},reason)
    return document


def reverse_payment(user_id,payment_id,day,reason):
    original=TradePayment.query.filter_by(id=payment_id,user_id=user_id).with_for_update().first_or_404()
    document=TradeDocument.query.filter_by(id=original.document_id,user_id=user_id).with_for_update().one()
    key=f'reversal:{original.id}'
    previous=TradePayment.query.filter_by(user_id=user_id,idempotency_key=key).first()
    if previous:
        return previous
    if original.amount<=0 or not reason.strip():
        raise ValueError('Choose an original payment and provide a reason.')
    date_value=datetime.strptime(day,'%Y-%m-%d')
    if date_value.date()<original.date:
        raise ValueError('Reversal date cannot precede payment date.')
    assert_period_open(db.session,user_id,[date_value])
    source=original.expense
    wallet=Wallet.query.filter_by(id=source.wallet_id,user_id=user_id).with_for_update().populate_existing().one()
    reversal=Expense(user_id=user_id,wallet_id=wallet.id,category_id=source.category_id,project_id=source.project_id,
        amount=-source.amount,original_amount=-float(original.amount),original_currency=document.currency,
        description=f'Reversal of payment #{original.id}: {reason}'[:200],transaction_type=source.transaction_type,date=date_value,
        income_source=source.income_source,reporting_rate=source.reporting_rate,wallet_exchange_rate=source.wallet_exchange_rate,rate_date=source.rate_date,rate_source='reversal')
    db.session.add(reversal)
    apply_transaction_to_wallet(wallet,reversal.transaction_type,reversal.amount)
    db.session.flush()
    result=TradePayment(user_id=user_id,document_id=document.id,expense_id=reversal.id,amount=-original.amount,date=date_value.date(),idempotency_key=key)
    db.session.add(result)
    record_audit(user_id,'reverse_payment','trade_document',document.id,after={'original_payment':original.id,'reversal_expense':reversal.id},reason=reason)
    return result


def accrual_report(user_id,scope,start=None,end=None,project_id=None):
    cash=summarize(user_id,scope,start,end,project_id)
    linked_ids={p.expense_id for p in TradePayment.query.filter_by(user_id=user_id)}
    income=sum(cash.converted_amounts[t.id] for t in cash.income_transactions if t.id not in linked_ids)
    expenses=sum(cash.converted_amounts[t.id] for t in cash.expense_transactions if t.id not in linked_ids)
    documents=TradeDocument.query.filter_by(user_id=user_id,status='issued')
    scope=normalize_scope(scope)
    if scope=='personal':
        documents=documents.filter(TradeDocument.project_id.is_(None))
    elif scope=='projects':
        documents=documents.filter(TradeDocument.project_id.isnot(None))
    elif scope=='unclassified':
        documents=documents.filter(TradeDocument.id<0)
    if start:
        documents=documents.filter(TradeDocument.issue_date>=start.date())
    if end:
        documents=documents.filter(TradeDocument.issue_date<end.date())
    if project_id:
        documents=documents.filter_by(project_id=project_id)
    recognized=[]
    for document in documents:
        amount=float(document.total*document.reporting_rate)
        if document.kind=='invoice':
            income+=amount
        else:
            expenses+=amount
        recognized.append(dict(id=document.id,number=document.number,kind=document.kind,amount=amount))
    return dict(basis='accrual',currency='GHS',income=income,expenses=expenses,result=income-expenses,documents=recognized,
                recognition='Issued invoices and bills use their issue date; unlinked ordinary transactions retain their transaction date.')
