"""Review-first statement imports with explicit matching and balance checks."""
import csv
import hashlib
import io
from datetime import datetime,timedelta
from . import db
from .auditing import record_audit
from .finance_planning import money
from .models import Expense,StatementImport,StatementLine,StatementMatch,Wallet
from .utils import wallet_balance_delta


def stage_statement(user_id,wallet_id,filename,content,opening,closing,start,end):
    Wallet.query.filter_by(id=wallet_id,user_id=user_id).first_or_404()
    if len(content)>5*1024*1024:
        raise ValueError('Statement limit is 5 MB.')
    digest=hashlib.sha256(content).hexdigest()
    existing=StatementImport.query.filter_by(user_id=user_id,wallet_id=wallet_id,file_hash=digest).first()
    if existing:
        return existing
    start=datetime.strptime(start,'%Y-%m-%d').date()
    end=datetime.strptime(end,'%Y-%m-%d').date()
    if end<start:
        raise ValueError('Statement end date cannot precede start date.')
    statement=StatementImport(user_id=user_id,wallet_id=wallet_id,filename=filename[:200],file_hash=digest,
        opening_balance=money(opening),closing_balance=money(closing),start_date=start,end_date=end,status='review')
    reader=csv.DictReader(io.StringIO(content.decode('utf-8-sig')))
    if not reader.fieldnames or not {'date','description','amount'} <= {x.strip().lower() for x in reader.fieldnames}:
        raise ValueError('CSV must contain Date, Description, Amount. Amounts use signed wallet currency (income positive).')
    for index,raw in enumerate(reader):
        if index>=5000:
            raise ValueError('Statements are limited to 5,000 lines.')
        row={k.strip().lower():v for k,v in raw.items() if k}
        day=datetime.strptime(row['date'].strip(),'%Y-%m-%d').date()
        amount=money(row['amount'].replace(',',''))
        if not start<=day<=end or not amount:
            raise ValueError(f'Row {index+2}: date must be inside the statement period and amount nonzero.')
        statement.lines.append(StatementLine(date=day,description=row['description'][:300],amount=amount,status='unmatched'))
    if not statement.lines:
        raise ValueError('No statement lines were found.')
    db.session.add(statement)
    db.session.flush()
    record_audit(user_id,'stage','statement_import',statement.id,after={'file_hash':digest,'lines':len(statement.lines)})
    return statement


def suggestions(user_id,line):
    start=datetime.combine(line.date,datetime.min.time())
    candidates=Expense.query.filter(Expense.user_id==user_id,Expense.wallet_id==line.statement.wallet_id,
        Expense.date>=start,Expense.date<start+timedelta(days=1)).all()
    return [dict(id=e.id,description=e.description,amount=wallet_balance_delta(e.transaction_type,e.amount),already_matched=bool(e.statement_match))
            for e in candidates if money(wallet_balance_delta(e.transaction_type,e.amount))==line.amount]


def match_line(user_id,line_id,expense_ids):
    line=StatementLine.query.join(StatementImport).filter(StatementLine.id==line_id,StatementImport.user_id==user_id).with_for_update().first_or_404()
    if line.statement.status!='review' or line.matches:
        raise ValueError('Reopen or unmatch this line before changing its matches.')
    ids=set(expense_ids)
    if not ids or len(ids)>100:
        raise ValueError('Select between 1 and 100 transactions.')
    expenses=Expense.query.filter(Expense.user_id==user_id,Expense.wallet_id==line.statement.wallet_id,Expense.id.in_(ids)).with_for_update().all()
    if len(expenses)!=len(ids) or any(e.statement_match for e in expenses):
        raise ValueError('Transactions must belong to this wallet and must be unmatched.')
    total=sum(money(wallet_balance_delta(e.transaction_type,e.amount)) for e in expenses)
    if total!=line.amount:
        raise ValueError('The selected transactions must total the signed statement amount.')
    if any(not line.statement.start_date<=e.date.date()<=line.statement.end_date for e in expenses):
        raise ValueError('Transactions must fall within the statement period.')
    for expense in expenses:
        line.matches.append(StatementMatch(expense_id=expense.id))
    line.status='matched'
    record_audit(user_id,'match','statement_line',line.id,after={'expense_ids':sorted(ids)})
    return line


def reconciliation_status(statement):
    transaction_sum=sum((line.amount for line in statement.lines if line.status!='duplicate'),money(0))
    calculated=statement.opening_balance+transaction_sum
    # Derive the ledger balance at statement end, excluding later wallet activity.
    after=datetime.combine(statement.end_date+timedelta(days=1),datetime.min.time())
    later=Expense.query.filter(Expense.user_id==statement.user_id,Expense.wallet_id==statement.wallet_id,Expense.date>=after).all()
    ledger=money(statement.wallet.balance)-sum((money(wallet_balance_delta(e.transaction_type,e.amount)) for e in later),money(0))
    unmatched=[line.id for line in statement.lines if line.status not in ('matched','duplicate')]
    matches_valid=all(sum((money(wallet_balance_delta(m.expense.transaction_type,m.expense.amount)) for m in line.matches),money(0))==line.amount for line in statement.lines if line.status=='matched')
    return dict(statement_balance=float(statement.closing_balance),calculated_balance=float(calculated),ledger_balance=float(ledger),
                statement_difference=float(calculated-statement.closing_balance),ledger_difference=float(ledger-statement.closing_balance),
                unmatched=unmatched,can_close=not unmatched and matches_valid and calculated==statement.closing_balance and ledger==statement.closing_balance)
