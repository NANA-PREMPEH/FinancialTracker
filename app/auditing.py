"""Small, transaction-safe audit helpers."""
import json

from . import db
from .models import AuditLog


def snapshot_transaction(transaction):
    return {
        'amount': float(transaction.amount or 0),
        'description': transaction.description,
        'date': transaction.date.isoformat() if transaction.date else None,
        'category_id': transaction.category_id,
        'wallet_id': transaction.wallet_id,
        'transaction_type': transaction.transaction_type,
        'project_id': transaction.project_id,
        'tags': transaction.tags,
        'original_amount': transaction.original_amount,
        'original_currency': transaction.original_currency,
        'reporting_rate': str(transaction.reporting_rate) if transaction.reporting_rate is not None else None,
        'wallet_exchange_rate': str(transaction.wallet_exchange_rate) if transaction.wallet_exchange_rate is not None else None,
        'rate_date': transaction.rate_date.isoformat() if transaction.rate_date else None,
        'rate_source': transaction.rate_source,
    }


def record_audit(user_id, action, table_name, record_id, before=None, after=None,
                 reason=None, metadata=None):
    if table_name == 'expense' and action in ('create','update','delete'):
        if reason:
            db.session.info.setdefault('finance_audit_reasons',{})[(table_name,record_id)]=reason
        return None  # Transaction auditing is enforced by the session listeners.
    details = {'before': before, 'after': after}
    if reason:
        details['reason'] = reason
    if metadata:
        details['metadata'] = metadata
    log = AuditLog(
        user_id=user_id,
        action=action,
        table_name=table_name,
        record_id=record_id,
        details=json.dumps(details, ensure_ascii=False, sort_keys=True, default=str),
    )
    db.session.add(log)
    return log
