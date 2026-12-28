from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, Response
from flask_login import login_required, current_user
from . import db
from .models import (
    User, Wallet, Category, Expense, Budget, RecurringTransaction,
    Project, ProjectItem, ProjectItemPayment,
    ProjectCategory, ProjectCategoryExpense,
    EquityCapital, EquityTransaction, CapitalAllocation,
    FinancialSummary, WishlistItem,
    Creditor, DebtPayment, Debtor, DebtorPayment,
    Goal, GoalTask, GoalMilestone,
    Investment, Dividend, InsurancePolicy, PensionScheme, SSNITContribution,
    NetWorthSnapshot, FixedAsset,
    CashFlowProjection, CashFlowAlert, BudgetPeriod,
    CalendarEvent, AutomationRule, WebhookEndpoint,
    BankReconciliation, ChartOfAccount, JournalEntry,
    Commitment, SMCContract, ContractPayment, ConstructionWork, GlobalEntity,
    NotificationPreference, BackupHistory, WalletShare, Notification,
    AuditLog, SecurityEvent, ImportHistory, ApiKey, PushSubscription
)
from datetime import datetime
from .finance_archive import financial_archive,assert_legacy_restore_safe
import json
import math
import hashlib
import sqlite3
from contextlib import closing

backup_bp = Blueprint('backup', __name__)

APP_VERSION = '2.0'
BACKUP_FORMAT_VERSION = '2.0'


# ──────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────
def _dt(val):
    """Serialize a datetime to ISO string or None."""
    return val.isoformat() if val else None


def _build_full_backup(uid):
    """Build the complete backup dict for a user, covering ALL models."""
    user = User.query.get(uid)

    data = {
        'wallets': [{
            'name': w.name, 'balance': w.balance, 'currency': w.currency,
            'icon': w.icon, 'wallet_type': w.wallet_type,
            'account_number': w.account_number, 'is_shared': w.is_shared
        } for w in Wallet.query.filter_by(user_id=uid).all()],

        'categories': [{
            'name': c.name, 'icon': c.icon, 'is_custom': c.is_custom
        } for c in Category.query.filter_by(user_id=uid).all()],

        'expenses': [{
            'amount': e.amount, 'description': e.description,
            'date': _dt(e.date),
            'category': e.category.name if e.category else '',
            'wallet': e.wallet.name if e.wallet else '',
            'notes': e.notes, 'tags': e.tags,
            'transaction_type': e.transaction_type,
            'original_amount': e.original_amount,
            'original_currency': e.original_currency
        } for e in Expense.query.filter_by(user_id=uid).all()],

        'budgets': [{
            'category': b.category.name if b.category else '',
            'amount': b.amount, 'period': b.period,
            'start_date': _dt(b.start_date), 'end_date': _dt(b.end_date),
            'notify_at_75': b.notify_at_75, 'notify_at_90': b.notify_at_90,
            'notify_at_100': b.notify_at_100, 'is_active': b.is_active
        } for b in Budget.query.filter_by(user_id=uid).all()],

        'recurring_transactions': [{
            'amount': r.amount, 'description': r.description,
            'category': r.category.name if r.category else '',
            'wallet': r.wallet.name if r.wallet else '',
            'transaction_type': r.transaction_type, 'frequency': r.frequency,
            'start_date': _dt(r.start_date), 'end_date': _dt(r.end_date),
            'last_created': _dt(r.last_created), 'next_due': _dt(r.next_due),
            'is_active': r.is_active, 'notes': r.notes
        } for r in RecurringTransaction.query.filter_by(user_id=uid).all()],

        'project_categories': [{
            'name': pc.name, 'description': pc.description,
            'created_at': _dt(pc.created_at)
        } for pc in ProjectCategory.query.filter_by(user_id=uid).all()],

        'project_category_expenses': [{
            'category': pce.category.name if pce.category else None,
            'amount': pce.amount, 'expense_name': pce.expense_name,
            'notes': pce.notes, 'date': _dt(pce.date),
            'wallet': pce.wallet.name if pce.wallet else None,
            'created_at': _dt(pce.created_at)
        } for pce in ProjectCategoryExpense.query.filter_by(user_id=uid).all()],

        'projects': [{
            'name': p.name, 'description': p.description,
            'category': p.category.name if p.category else None,
            'funding_source': p.funding_source,
            'wallet': p.wallet.name if p.wallet else None,
            'custom_funding_source': p.custom_funding_source,
            'is_completed': p.is_completed,
            'created_date': _dt(p.created_date),
            'items': [{
                'item_name': it.item_name, 'description': it.description,
                'cost': it.cost, 'item_type': it.item_type,
                'is_completed': it.is_completed,
                'created_date': _dt(it.created_date),
                'payments': [{
                    'amount': pay.amount, 'description': pay.description,
                    'is_paid': pay.is_paid,
                    'payment_date': _dt(pay.payment_date),
                    'created_date': _dt(pay.created_date)
                } for pay in it.payments]
            } for it in p.items]
        } for p in Project.query.filter_by(user_id=uid).all()],

        'financial_summaries': [{
            'year': fs.year, 'month': fs.month,
            'total_income': fs.total_income, 'total_expense': fs.total_expense,
            'notes': fs.notes
        } for fs in FinancialSummary.query.filter_by(user_id=uid).all()],

        'wishlist': [{
            'name': w.name, 'amount': w.amount,
            'category': w.category.name if w.category else None,
            'priority': w.priority, 'notes': w.notes
        } for w in WishlistItem.query.filter_by(user_id=uid).all()],

        'creditors': [{
            'name': c.name, 'amount': c.amount, 'currency': c.currency,
            'description': c.description, 'debt_type': c.debt_type,
            'interest_rate': c.interest_rate, 'original_amount': c.original_amount,
            'due_date': _dt(c.due_date), 'status': c.status,
            'payment_frequency': c.payment_frequency,
            'minimum_payment': c.minimum_payment,
            'contact_info': c.contact_info, 'priority': c.priority,
            'notes': c.notes,
            'created_at': _dt(c.created_at),
            'payments': [{
                'amount': dp.amount, 'date': _dt(dp.date), 'notes': dp.notes
            } for dp in c.payments]
        } for c in Creditor.query.filter_by(user_id=uid).all()],

        'debtors': [{
            'name': d.name, 'amount': d.amount, 'currency': d.currency,
            'description': d.description, 'debt_type': d.debt_type,
            'interest_rate': d.interest_rate, 'original_amount': d.original_amount,
            'due_date': _dt(d.due_date), 'status': d.status,
            'payment_frequency': d.payment_frequency,
            'minimum_payment': d.minimum_payment,
            'contact_info': d.contact_info, 'priority': d.priority,
            'notes': d.notes,
            'created_at': _dt(d.created_at),
            'payments': [{
                'amount': dp.amount, 'date': _dt(dp.date), 'notes': dp.notes
            } for dp in d.payments]
        } for d in Debtor.query.filter_by(user_id=uid).all()],

        'goals': [{
            'name': g.name, 'target_amount': g.target_amount,
            'current_amount': g.current_amount, 'deadline': _dt(g.deadline),
            'goal_type': g.goal_type, 'icon': g.icon, 'color': g.color,
            'priority': g.priority, 'notes': g.notes,
            'is_completed': g.is_completed,
            'tasks': [{
                'title': t.title, 'description': t.description,
                'due_date': _dt(t.due_date), 'priority': t.priority,
                'is_completed': t.is_completed
            } for t in g.tasks],
            'milestones': [{
                'title': m.title, 'target_amount': m.target_amount,
                'is_completed': m.is_completed
            } for m in g.milestones]
        } for g in Goal.query.filter_by(user_id=uid).all()],

        'investments': [{
            'name': i.name, 'investment_type': i.investment_type,
            'amount_invested': i.amount_invested,
            'current_value': i.current_value,
            'purchase_date': _dt(i.purchase_date),
            'platform': i.platform, 'notes': i.notes,
            'dividends': [{
                'amount': d.amount, 'date': _dt(d.date), 'notes': d.notes
            } for d in i.dividends]
        } for i in Investment.query.filter_by(user_id=uid).all()],

        'insurance_policies': [{
            'provider': ip.provider, 'policy_number': ip.policy_number,
            'policy_type': ip.policy_type, 'premium': ip.premium,
            'coverage': ip.coverage, 'start_date': _dt(ip.start_date),
            'end_date': _dt(ip.end_date), 'notes': ip.notes
        } for ip in InsurancePolicy.query.filter_by(user_id=uid).all()],

        'pension_schemes': [{
            'name': ps.name, 'scheme_type': ps.scheme_type,
            'contributions': ps.contributions,
            'employer_match': ps.employer_match,
            'balance': ps.balance, 'notes': ps.notes
        } for ps in PensionScheme.query.filter_by(user_id=uid).all()],

        'ssnit_contributions': [{
            'month': sc.month, 'year': sc.year, 'amount': sc.amount,
            'employer': sc.employer, 'employee_number': sc.employee_number
        } for sc in SSNITContribution.query.filter_by(user_id=uid).all()],

        'net_worth_snapshots': [{
            'date': _dt(nw.date), 'total_assets': nw.total_assets,
            'total_liabilities': nw.total_liabilities,
            'net_worth': nw.net_worth, 'breakdown_json': nw.breakdown_json
        } for nw in NetWorthSnapshot.query.filter_by(user_id=uid).all()],

        'fixed_assets': [{
            'name': fa.name, 'asset_category': fa.asset_category,
            'purchase_date': _dt(fa.purchase_date),
            'purchase_price': fa.purchase_price,
            'current_value': fa.current_value, 'location': fa.location,
            'condition': fa.condition,
            'depreciation_rate': fa.depreciation_rate, 'notes': fa.notes
        } for fa in FixedAsset.query.filter_by(user_id=uid).all()],

        'cashflow_projections': [{
            'month': cf.month, 'year': cf.year,
            'projected_income': cf.projected_income,
            'projected_expenses': cf.projected_expenses,
            'actual_income': cf.actual_income,
            'actual_expenses': cf.actual_expenses, 'notes': cf.notes
        } for cf in CashFlowProjection.query.filter_by(user_id=uid).all()],

        'cashflow_alerts': [{
            'alert_type': ca.alert_type, 'threshold': ca.threshold,
            'message': ca.message, 'is_active': ca.is_active
        } for ca in CashFlowAlert.query.filter_by(user_id=uid).all()],

        'budget_periods': [{
            'name': bp.name, 'start_date': _dt(bp.start_date),
            'end_date': _dt(bp.end_date), 'total_budget': bp.total_budget,
            'notes': bp.notes
        } for bp in BudgetPeriod.query.filter_by(user_id=uid).all()],

        'calendar_events': [{
            'title': ce.title, 'description': ce.description,
            'event_type': ce.event_type, 'event_date': _dt(ce.event_date),
            'amount': ce.amount, 'reminder_date': _dt(ce.reminder_date),
            'reminder_enabled': ce.reminder_enabled,
            'is_recurring': ce.is_recurring, 'color': ce.color
        } for ce in CalendarEvent.query.filter_by(user_id=uid).all()],

        'automation_rules': [{
            'name': ar.name, 'trigger_type': ar.trigger_type,
            'condition': ar.condition, 'action_type': ar.action_type,
            'action_params': ar.action_params, 'is_active': ar.is_active
        } for ar in AutomationRule.query.filter_by(user_id=uid).all()],

        'webhook_endpoints': [{
            'name': we.name, 'url': we.url, 'events': we.events,
            'secret': we.secret, 'is_active': we.is_active
        } for we in WebhookEndpoint.query.filter_by(user_id=uid).all()],

        'bank_reconciliations': [{
            'wallet': br.wallet.name if br.wallet else '',
            'statement_balance': br.statement_balance,
            'reconciled_balance': br.reconciled_balance,
            'date': _dt(br.date), 'status': br.status, 'notes': br.notes
        } for br in BankReconciliation.query.filter_by(user_id=uid).all()],

        'chart_of_accounts': [{
            'code': coa.code, 'name': coa.name,
            'account_type': coa.account_type, 'balance': coa.balance,
            'parent_code': coa.parent.code if coa.parent else None
        } for coa in ChartOfAccount.query.filter_by(user_id=uid).all()],

        'journal_entries': [{
            'date': _dt(je.date), 'description': je.description,
            'debit_account_code': je.debit_account.code if je.debit_account else '',
            'credit_account_code': je.credit_account.code if je.credit_account else '',
            'amount': je.amount, 'reference': je.reference
        } for je in JournalEntry.query.filter_by(user_id=uid).all()],

        'commitments': [{
            'name': cm.name, 'commitment_category': cm.commitment_category,
            'amount': cm.amount, 'frequency': cm.frequency,
            'due_date': _dt(cm.due_date), 'status': cm.status, 'notes': cm.notes
        } for cm in Commitment.query.filter_by(user_id=uid).all()],

        'smc_contracts': [{
            'contract_number': sc.contract_number, 'title': sc.title,
            'description': sc.description, 'contract_value': sc.contract_value,
            'start_date': _dt(sc.start_date), 'end_date': _dt(sc.end_date),
            'status': sc.status, 'location': sc.location, 'notes': sc.notes,
            'payments': [{
                'amount': cp.amount, 'description': cp.description,
                'payment_date': _dt(cp.payment_date), 'status': cp.status
            } for cp in sc.payments]
        } for sc in SMCContract.query.filter_by(user_id=uid).all()],

        'construction_works': [{
            'project_name': cw.project_name, 'description': cw.description,
            'location': cw.location, 'budget': cw.budget, 'spent': cw.spent,
            'status': cw.status, 'start_date': _dt(cw.start_date),
            'end_date': _dt(cw.end_date), 'contractor': cw.contractor,
            'notes': cw.notes
        } for cw in ConstructionWork.query.filter_by(user_id=uid).all()],

        'global_entities': [{
            'name': ge.name, 'entity_type': ge.entity_type,
            'ownership_percent': ge.ownership_percent,
            'value': ge.value, 'description': ge.description,
            'notes': ge.notes
        } for ge in GlobalEntity.query.filter_by(user_id=uid).all()],

        'notification_preferences': [{
            'notification_type': np.notification_type, 'enabled': np.enabled
        } for np in NotificationPreference.query.filter_by(user_id=uid).all()],

        'notifications': [{
            'title': n.title, 'message': n.message,
            'notification_type': n.notification_type, 'is_read': n.is_read,
            'created_at': _dt(n.created_at)
        } for n in Notification.query.filter_by(user_id=uid).all()],

        'wallet_shares': [{
            'wallet': s.wallet.name if s.wallet else '',
            'shared_with_email': s.shared_with.email if s.shared_with else '',
            'permission': s.permission, 'accepted': s.accepted
        } for s in WalletShare.query.filter_by(owner_id=uid).all()],
    }

    data['financial_evidence']=financial_archive(uid)
    data['recovery_policy']='Linked financial evidence is archived for inspection. Full recovery requires the SQL backup and private-document archive; the legacy JSON importer does not reconstruct these links.'
    return data


def _count_records(data):
    """Count total records across all data keys."""
    total = 0
    for key, val in data.items():
        if key.startswith('_') or key in ('backup_date', 'backup_version', 'app_version', 'user', 'checksum', 'record_count'):
            continue
        if isinstance(val, list):
            total += len(val)
            # Count nested records (e.g. project items, payments)
            for item in val:
                if isinstance(item, dict):
                    for k, v in item.items():
                        if isinstance(v, list):
                            total += len(v)
                            for sub in v:
                                if isinstance(sub, dict):
                                    for sk, sv in sub.items():
                                        if isinstance(sv, list):
                                            total += len(sv)
    return total


def _compute_checksum(data_dict):
    """Compute SHA-256 checksum of the data payload (excluding the checksum field itself)."""
    clean = {k: v for k, v in data_dict.items() if k != 'checksum'}
    raw = json.dumps(clean, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _parse_dt(val):
    """Parse an ISO datetime string back to a datetime object."""
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except (ValueError, TypeError):
        return None


# ──────────────────────────────────────────────
# Routes
# ──────────────────────────────────────────────
@backup_bp.route('/backup')
@login_required
def backup_page():
    uid = current_user.id
    history = BackupHistory.query.filter_by(user_id=uid).order_by(BackupHistory.created_at.desc()).limit(20).all()

    # Stats
    total_records = 0
    model_counts = {}
    models_to_count = [
        ('Wallets', Wallet), ('Categories', Category), ('Transactions', Expense),
        ('Budgets', Budget), ('Goals', Goal), ('Creditors', Creditor),
        ('Debtors', Debtor), ('Investments', Investment), ('Projects', Project),
        ('Commitments', Commitment), ('Insurance', InsurancePolicy),
        ('Fixed Assets', FixedAsset), ('Calendar Events', CalendarEvent),
    ]
    for label, model in models_to_count:
        count = model.query.filter_by(user_id=uid).count()
        model_counts[label] = count
        total_records += count

    last_backup = BackupHistory.query.filter_by(
        user_id=uid, status='completed'
    ).order_by(BackupHistory.created_at.desc()).first()

    from .routes_financial_controls import csrf_token
    return render_template('backup.html', archive_csrf=csrf_token(),
                           history=history,
                           total_records=total_records,
                           model_counts=model_counts,
                           last_backup=last_backup)


@backup_bp.route('/backup/create', methods=['POST'])
@login_required
def create_backup():
    uid = current_user.id
    backup_type = request.form.get('backup_type', 'manual')

    data = _build_full_backup(uid)

    # Add metadata
    data['backup_date'] = datetime.utcnow().isoformat()
    data['backup_version'] = BACKUP_FORMAT_VERSION
    data['app_version'] = APP_VERSION
    data['user'] = {'name': current_user.name, 'email': current_user.email}

    record_count = _count_records(data)
    data['record_count'] = record_count
    data['checksum'] = _compute_checksum(data)

    export_format = request.form.get('format')
    checksum = data['checksum']
    if export_format == 'xlsx':
        from .account_workbook import account_workbook
        extension = 'xlsx'
        mimetype = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        content, record_count = account_workbook(data)
        checksum = hashlib.sha256(content).hexdigest()
    elif export_format == 'sql':
        extension = 'sql'
        mimetype = 'application/sql'
        content = _sqlite_export(data).encode('utf-8')
    else:
        extension = 'json'
        mimetype = 'application/json'
        content = json.dumps(data, indent=2, default=str).encode('utf-8')
    file_name = f'fintracker_backup_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.{extension}'

    # Log to history
    try:
        entry = BackupHistory(
            user_id=uid,
            backup_type=backup_type,
            file_name=file_name,
            file_size=len(content),
            record_count=record_count,
            checksum=checksum,
            status='completed',
            notes=f'{extension.upper()} export with {record_count} records'
        )
        db.session.add(entry)
        db.session.commit()
    except Exception:
        db.session.rollback()

    return Response(
        content,
        mimetype=mimetype,
        headers={'Content-Disposition': f'attachment;filename={file_name}'}
    )


def _sqlite_export(data):
    """Export the account snapshot as queryable SQLite tables."""
    def identifier(name):
        return '"' + name.replace('"', '""') + '"'

    def literal(value):
        if isinstance(value, (list, dict)):
            value = json.dumps(value, default=str)
        if isinstance(value, float) and math.isfinite(value):
            return repr(value)
        if isinstance(value, str) and '\x00' in value:
            return "CAST(X'" + value.encode('utf-8').hex() + "' AS TEXT)"
        if value is not None and not isinstance(value, (str, int, float)):
            value = str(value)
        return connection.execute('SELECT quote(?)', (value,)).fetchone()[0]

    statements = ['-- FinancialTracker account export. Run in an empty SQLite database.', 'BEGIN TRANSACTION;']
    def write_table(name, rows):
        if not rows:
            return
        columns = list(dict.fromkeys(key for row in rows for key in row))
        table = identifier(name)
        statements.append(f'CREATE TABLE {table} ({", ".join(map(identifier, columns))});')
        for row in rows:
            values = ', '.join(literal(row.get(key)) for key in columns)
            statements.append(f'INSERT INTO {table} VALUES ({values});')

    with closing(sqlite3.connect(':memory:')) as connection:
        metadata = {}
        for name, value in data.items():
            if name == 'financial_evidence':
                for section, rows in value.items():
                    write_table('evidence_' + section, rows)
            elif isinstance(value, list):
                write_table(name, value)
            else:
                metadata[name] = value
        write_table('backup_metadata', [metadata])
    statements.append('COMMIT;')
    return '\n'.join(statements) + '\n'


def _read_backup_upload(file):
    if not file or not (file.filename or '').lower().endswith(('.json', '.sql')):
        raise ValueError('Choose a FinancialTracker .json or .sql backup.')
    raw = file.read()
    text = raw.decode('utf-8-sig')
    if file.filename.lower().endswith('.sql'):
        from .sql_backup_reader import read_sql_export
        data = read_sql_export(text)
    else:
        data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError('Invalid backup contents.')
    return data, len(raw)


@backup_bp.route('/backup/restore', methods=['POST'])
@login_required
def restore_backup():
    file = request.files.get('file')
    try:
        data, file_size = _read_backup_upload(file)
    except Exception as e:
        flash(f'Failed to read backup file: {str(e)}', 'error')
        return redirect(url_for('backup.backup_page'))

    # Verify checksum if present
    if 'checksum' in data:
        expected = data['checksum']
        actual = _compute_checksum(data)
        if expected != actual:
            flash('⚠️ Backup integrity check FAILED. The file may be corrupted or tampered with. Restore aborted.', 'error')
            return redirect(url_for('backup.backup_page'))

    uid = current_user.id
    restore_mode = request.form.get('restore_mode', 'replace')

    # ── Step 1: Create pre-restore safety snapshot ──
    try:
        safety_data = _build_full_backup(uid)
        safety_data['backup_date'] = datetime.utcnow().isoformat()
        safety_data['backup_version'] = BACKUP_FORMAT_VERSION
        safety_data['app_version'] = APP_VERSION
        safety_data['user'] = {'name': current_user.name, 'email': current_user.email}
        safety_count = _count_records(safety_data)
        safety_data['record_count'] = safety_count
        safety_data['checksum'] = _compute_checksum(safety_data)

        safety_entry = BackupHistory(
            user_id=uid,
            backup_type='pre_restore',
            file_name=f'pre_restore_snapshot_{datetime.utcnow().strftime("%Y%m%d_%H%M%S")}.json',
            file_size=len(json.dumps(safety_data).encode('utf-8')),
            record_count=safety_count,
            checksum=safety_data['checksum'],
            status='completed',
            notes='Automatic safety snapshot before restore'
        )
        db.session.add(safety_entry)
        db.session.commit()
    except Exception:
        db.session.rollback()

    # ── Step 2: Perform restore ──
    try:
        if restore_mode == 'replace':
            _restore_replace(uid, data)
        else:
            _restore_merge(uid, data)

        restored_count = _count_records(data)

        # Log restore event
        restore_entry = BackupHistory(
            user_id=uid,
            backup_type='restore',
            file_name=file.filename,
            file_size=file_size,
            record_count=restored_count,
            checksum=data.get('checksum', ''),
            status='completed',
            notes=f'{restore_mode.title()} restore: {restored_count} records'
        )
        db.session.add(restore_entry)
        db.session.commit()

        flash(f'Restore completed using {restore_mode} mode. The backup contained {restored_count} records.', 'success')
    except Exception as e:
        db.session.rollback()
        import traceback
        traceback.print_exc()
        flash(f'❌ Restore failed: {str(e).rstrip(".")}. No data was changed.', 'error')

    return redirect(url_for('backup.backup_page'))


def _restore_replace(uid, data):
    """Clear all user data and insert from backup."""
    assert_legacy_restore_safe(uid,data)
    # Delete in dependency order (children first)
    _delete_all_user_data(uid)
    db.session.flush()

    # Re-insert from backup
    _insert_from_backup(uid, data)


def _restore_merge(uid, data):
    """Merge: only add records that don't already exist (by natural key)."""
    assert_legacy_restore_safe(uid,data)
    _insert_from_backup(uid, data, merge=True)


def _delete_all_user_data(uid):
    """Delete ALL user-owned records in dependency-safe order."""
    from .finance_archive import delete_financial_extensions
    delete_financial_extensions(uid)
    # Deeply nested/dependent records first
    CapitalAllocation.query.filter_by(user_id=uid).delete(synchronize_session=False)
    EquityTransaction.query.filter_by(user_id=uid).delete(synchronize_session=False)
    EquityCapital.query.filter_by(user_id=uid).delete(synchronize_session=False)

    ProjectItemPayment.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ProjectItem.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ProjectCategoryExpense.query.filter_by(user_id=uid).delete(synchronize_session=False)

    ContractPayment.query.filter_by(user_id=uid).delete(synchronize_session=False)

    DebtPayment.query.filter_by(user_id=uid).delete(synchronize_session=False)
    DebtorPayment.query.filter_by(user_id=uid).delete(synchronize_session=False)

    Dividend.query.filter_by(user_id=uid).delete(synchronize_session=False)

    GoalTask.query.filter_by(user_id=uid).delete(synchronize_session=False)
    GoalMilestone.query.filter_by(user_id=uid).delete(synchronize_session=False)

    JournalEntry.query.filter_by(user_id=uid).delete(synchronize_session=False)
    BankReconciliation.query.filter_by(user_id=uid).delete(synchronize_session=False)

    # Main entities
    Expense.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Budget.query.filter_by(user_id=uid).delete(synchronize_session=False)
    RecurringTransaction.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Project.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ProjectCategory.query.filter_by(user_id=uid).delete(synchronize_session=False)
    FinancialSummary.query.filter_by(user_id=uid).delete(synchronize_session=False)
    WishlistItem.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Creditor.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Debtor.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Goal.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Investment.query.filter_by(user_id=uid).delete(synchronize_session=False)
    InsurancePolicy.query.filter_by(user_id=uid).delete(synchronize_session=False)
    PensionScheme.query.filter_by(user_id=uid).delete(synchronize_session=False)
    SSNITContribution.query.filter_by(user_id=uid).delete(synchronize_session=False)
    NetWorthSnapshot.query.filter_by(user_id=uid).delete(synchronize_session=False)
    FixedAsset.query.filter_by(user_id=uid).delete(synchronize_session=False)
    CashFlowProjection.query.filter_by(user_id=uid).delete(synchronize_session=False)
    CashFlowAlert.query.filter_by(user_id=uid).delete(synchronize_session=False)
    BudgetPeriod.query.filter_by(user_id=uid).delete(synchronize_session=False)
    CalendarEvent.query.filter_by(user_id=uid).delete(synchronize_session=False)
    AutomationRule.query.filter_by(user_id=uid).delete(synchronize_session=False)
    WebhookEndpoint.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ChartOfAccount.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Commitment.query.filter_by(user_id=uid).delete(synchronize_session=False)
    SMCContract.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ConstructionWork.query.filter_by(user_id=uid).delete(synchronize_session=False)
    GlobalEntity.query.filter_by(user_id=uid).delete(synchronize_session=False)
    NotificationPreference.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Notification.query.filter_by(user_id=uid).delete(synchronize_session=False)
    AuditLog.query.filter_by(user_id=uid).delete(synchronize_session=False)
    SecurityEvent.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ImportHistory.query.filter_by(user_id=uid).delete(synchronize_session=False)
    ApiKey.query.filter_by(user_id=uid).delete(synchronize_session=False)
    PushSubscription.query.filter_by(user_id=uid).delete(synchronize_session=False)

    # Wallet shares (MUST be deleted before Wallets)
    WalletShare.query.filter((WalletShare.owner_id == uid) | (WalletShare.shared_with_id == uid)).delete(synchronize_session=False)

    # Categories and Wallets last (referenced by many)
    Category.query.filter_by(user_id=uid).delete(synchronize_session=False)
    Wallet.query.filter_by(user_id=uid).delete(synchronize_session=False)


def _insert_from_backup(uid, data, merge=False):
    """Insert records from backup data. If merge=True, skip existing by natural key."""

    # ── Wallets ──
    wallet_map = {}  # name -> Wallet obj
    for w in data.get('wallets', []):
        if merge:
            existing = Wallet.query.filter_by(user_id=uid, name=w['name']).first()
            if existing:
                wallet_map[w['name']] = existing
                continue
        obj = Wallet(user_id=uid, name=w['name'], balance=w.get('balance', 0),
                     currency=w.get('currency', 'GHS'), icon=w.get('icon', '💰'),
                     wallet_type=w.get('wallet_type', 'cash'),
                     account_number=w.get('account_number'),
                     is_shared=w.get('is_shared', False))
        db.session.add(obj)
        db.session.flush()
        wallet_map[w['name']] = obj

    # ── Categories ──
    cat_map = {}  # name -> Category obj
    for c in data.get('categories', []):
        if merge:
            existing = Category.query.filter_by(user_id=uid, name=c['name']).first()
            if existing:
                cat_map[c['name']] = existing
                continue
        obj = Category(user_id=uid, name=c['name'], icon=c.get('icon', '📝'),
                       is_custom=c.get('is_custom', False))
        db.session.add(obj)
        db.session.flush()
        cat_map[c['name']] = obj

    # ── Expenses ──
    for e in data.get('expenses', []):
        cat = cat_map.get(e.get('category'))
        wal = wallet_map.get(e.get('wallet'))

        # Fallback for shared wallets owned by others
        if not wal and e.get('wallet'):
            # Try to find a wallet shared with this user by the same name
            wal = Wallet.query.filter_by(name=e['wallet']).join(WalletShare, Wallet.id == WalletShare.wallet_id).filter(WalletShare.shared_with_id == uid).first()

        if not cat or not wal:
            continue
        obj = Expense(user_id=uid, amount=e['amount'], description=e.get('description', ''),
                      date=_parse_dt(e.get('date')) or datetime.utcnow(),
                      category_id=cat.id, wallet_id=wal.id,
                      notes=e.get('notes'), tags=e.get('tags'),
                      transaction_type=e.get('transaction_type', 'expense'),
                      original_amount=e.get('original_amount'),
                      original_currency=e.get('original_currency'))
        db.session.add(obj)

    # ── Budgets ──
    for b in data.get('budgets', []):
        cat = cat_map.get(b.get('category'))
        if not cat:
            continue
        obj = Budget(user_id=uid, category_id=cat.id, amount=b['amount'],
                     period=b.get('period', 'monthly'),
                     start_date=_parse_dt(b.get('start_date')) or datetime.utcnow(),
                     end_date=_parse_dt(b.get('end_date')),
                     notify_at_75=b.get('notify_at_75', True),
                     notify_at_90=b.get('notify_at_90', True),
                     notify_at_100=b.get('notify_at_100', True),
                     is_active=b.get('is_active', True))
        db.session.add(obj)

    # ── Recurring Transactions ──
    for r in data.get('recurring_transactions', []):
        cat = cat_map.get(r.get('category'))
        wal = wallet_map.get(r.get('wallet'))
        if not cat or not wal:
            continue
        obj = RecurringTransaction(
            user_id=uid, amount=r['amount'], description=r.get('description', ''),
            category_id=cat.id, wallet_id=wal.id,
            transaction_type=r.get('transaction_type', 'expense'),
            frequency=r.get('frequency', 'monthly'),
            start_date=_parse_dt(r.get('start_date')) or datetime.utcnow(),
            end_date=_parse_dt(r.get('end_date')),
            last_created=_parse_dt(r.get('last_created')),
            next_due=_parse_dt(r.get('next_due')),
            is_active=r.get('is_active', True), notes=r.get('notes'))
        db.session.add(obj)

    # ── Project Categories ──
    proj_cat_map = {}
    for pc in data.get('project_categories', []):
        existing_pc = ProjectCategory.query.filter_by(user_id=uid, name=pc['name']).first()
        if existing_pc:
            proj_cat_map[pc['name']] = existing_pc
        else:
            cat_obj = ProjectCategory(user_id=uid, name=pc['name'], description=pc.get('description'),
                                      created_at=_parse_dt(pc.get('created_at')) or datetime.utcnow())
            db.session.add(cat_obj)
            db.session.flush()
            proj_cat_map[pc['name']] = cat_obj

    # ── Projects (with items and payments) ──
    for p in data.get('projects', []):
        if merge and Project.query.filter_by(user_id=uid, name=p['name']).first():
            continue
        wal = wallet_map.get(p.get('wallet'))
        p_cat = proj_cat_map.get(p.get('category'))
        proj = Project(user_id=uid, name=p['name'], description=p.get('description'),
                       category_id=p_cat.id if p_cat else None,
                       funding_source=p.get('funding_source', 'Self'),
                       wallet_id=wal.id if wal else None,
                       custom_funding_source=p.get('custom_funding_source'),
                       is_completed=p.get('is_completed', False),
                       created_date=_parse_dt(p.get('created_date')) or datetime.utcnow())
        db.session.add(proj)
        db.session.flush()
        for it in p.get('items', []):
            item = ProjectItem(user_id=uid, project_id=proj.id,
                               item_name=it['item_name'], description=it.get('description'),
                               cost=it.get('cost', 0), item_type=it.get('item_type', 'expense'),
                               is_completed=it.get('is_completed', False),
                               created_date=_parse_dt(it.get('created_date')) or datetime.utcnow())
            db.session.add(item)
            db.session.flush()
            for pay in it.get('payments', []):
                payment = ProjectItemPayment(
                    user_id=uid, project_item_id=item.id,
                    amount=pay['amount'], description=pay.get('description'),
                    is_paid=pay.get('is_paid', False),
                    payment_date=_parse_dt(pay.get('payment_date')),
                    created_date=_parse_dt(pay.get('created_date')) or datetime.utcnow())
                db.session.add(payment)

    # ── Project Category Expenses ──
    for pce in data.get('project_category_expenses', []):
        p_cat = proj_cat_map.get(pce.get('category'))
        if not p_cat:
            continue
        pce_wal = wallet_map.get(pce.get('wallet'))
        obj = ProjectCategoryExpense(
            user_id=uid, category_id=p_cat.id,
            amount=pce.get('amount', 0),
            expense_name=pce.get('expense_name', 'Operational Expense'),
            notes=pce.get('notes'),
            date=_parse_dt(pce.get('date')) or datetime.utcnow(),
            wallet_id=pce_wal.id if pce_wal else None,
            created_at=_parse_dt(pce.get('created_at')) or datetime.utcnow())
        db.session.add(obj)

    # ── Financial Summaries ──
    for fs in data.get('financial_summaries', []):
        if merge and FinancialSummary.query.filter_by(user_id=uid, year=fs['year'], month=fs.get('month')).first():
            continue
        obj = FinancialSummary(user_id=uid, year=fs['year'], month=fs.get('month'),
                               total_income=fs.get('total_income', 0),
                               total_expense=fs.get('total_expense', 0),
                               notes=fs.get('notes'))
        db.session.add(obj)

    # ── Wishlist ──
    for w in data.get('wishlist', []):
        if merge and WishlistItem.query.filter_by(user_id=uid, name=w['name']).first():
            continue
        cat = cat_map.get(w.get('category'))
        obj = WishlistItem(user_id=uid, name=w['name'], amount=w.get('amount', 0),
                           category_id=cat.id if cat else None,
                           priority=w.get('priority', 'Medium'), notes=w.get('notes'))
        db.session.add(obj)

    # ── Creditors (with payments) ──
    for c in data.get('creditors', []):
        if merge and Creditor.query.filter_by(user_id=uid, name=c['name']).first():
            continue
        cred = Creditor(user_id=uid, name=c['name'], amount=c.get('amount', 0),
                        currency=c.get('currency', 'GHS'), description=c.get('description'),
                        debt_type=c.get('debt_type', 'Personal Loan'),
                        interest_rate=c.get('interest_rate', 0),
                        original_amount=c.get('original_amount'),
                        due_date=_parse_dt(c.get('due_date')),
                        created_at=_parse_dt(c.get('created_at')) or datetime.utcnow(),
                        status=c.get('status', 'active'),
                        payment_frequency=c.get('payment_frequency'),
                        minimum_payment=c.get('minimum_payment', 0),
                        contact_info=c.get('contact_info'),
                        priority=c.get('priority', 3), notes=c.get('notes'))
        db.session.add(cred)
        db.session.flush()
        for dp in c.get('payments', []):
            pay = DebtPayment(user_id=uid, creditor_id=cred.id,
                              amount=dp['amount'],
                              date=_parse_dt(dp.get('date')) or datetime.utcnow(),
                              notes=dp.get('notes'))
            db.session.add(pay)

    # ── Debtors (with payments) ──
    for d in data.get('debtors', []):
        if merge and Debtor.query.filter_by(user_id=uid, name=d['name']).first():
            continue
        dbt = Debtor(user_id=uid, name=d['name'], amount=d.get('amount', 0),
                     currency=d.get('currency', 'GHS'), description=d.get('description'),
                     debt_type=d.get('debt_type', 'Money Lent'),
                     interest_rate=d.get('interest_rate', 0),
                     original_amount=d.get('original_amount'),
                     due_date=_parse_dt(d.get('due_date')),
                     created_at=_parse_dt(d.get('created_at')) or datetime.utcnow(),
                     status=d.get('status', 'active'),
                     payment_frequency=d.get('payment_frequency'),
                     minimum_payment=d.get('minimum_payment', 0),
                     contact_info=d.get('contact_info'),
                     priority=d.get('priority', 3), notes=d.get('notes'))
        db.session.add(dbt)
        db.session.flush()
        for dp in d.get('payments', []):
            pay = DebtorPayment(user_id=uid, debtor_id=dbt.id,
                                amount=dp['amount'],
                                date=_parse_dt(dp.get('date')) or datetime.utcnow(),
                                notes=dp.get('notes'))
            db.session.add(pay)

    # ── Goals (with tasks and milestones) ──
    for g in data.get('goals', []):
        if merge and Goal.query.filter_by(user_id=uid, name=g['name']).first():
            continue
        goal = Goal(user_id=uid, name=g['name'],
                    target_amount=g.get('target_amount', 0),
                    current_amount=g.get('current_amount', 0),
                    deadline=_parse_dt(g.get('deadline')),
                    goal_type=g.get('goal_type', 'Custom'),
                    icon=g.get('icon', '🎯'), color=g.get('color', '#6366f1'),
                    priority=g.get('priority', 3), notes=g.get('notes'),
                    is_completed=g.get('is_completed', False))
        db.session.add(goal)
        db.session.flush()
        for t in g.get('tasks', []):
            task = GoalTask(user_id=uid, goal_id=goal.id, title=t['title'],
                            description=t.get('description'),
                            due_date=_parse_dt(t.get('due_date')),
                            priority=t.get('priority', 3),
                            is_completed=t.get('is_completed', False))
            db.session.add(task)
        for m in g.get('milestones', []):
            ms = GoalMilestone(user_id=uid, goal_id=goal.id, title=m['title'],
                               target_amount=m.get('target_amount', 0),
                               is_completed=m.get('is_completed', False))
            db.session.add(ms)

    # ── Investments (with dividends) ──
    for i in data.get('investments', []):
        if merge and Investment.query.filter_by(user_id=uid, name=i['name']).first():
            continue
        inv = Investment(user_id=uid, name=i['name'],
                         investment_type=i.get('investment_type', 'Other'),
                         amount_invested=i.get('amount_invested', 0),
                         current_value=i.get('current_value', 0),
                         purchase_date=_parse_dt(i.get('purchase_date')),
                         platform=i.get('platform'), notes=i.get('notes'))
        db.session.add(inv)
        db.session.flush()
        for d in i.get('dividends', []):
            div = Dividend(user_id=uid, investment_id=inv.id,
                           amount=d['amount'],
                           date=_parse_dt(d.get('date')) or datetime.utcnow(),
                           notes=d.get('notes'))
            db.session.add(div)

    # ── Insurance Policies ──
    for ip in data.get('insurance_policies', []):
        if merge and InsurancePolicy.query.filter_by(user_id=uid, provider=ip['provider'], policy_type=ip['policy_type']).first():
            continue
        obj = InsurancePolicy(user_id=uid, provider=ip['provider'],
                              policy_number=ip.get('policy_number'),
                              policy_type=ip['policy_type'],
                              premium=ip.get('premium', 0),
                              coverage=ip.get('coverage'),
                              start_date=_parse_dt(ip.get('start_date')),
                              end_date=_parse_dt(ip.get('end_date')),
                              notes=ip.get('notes'))
        db.session.add(obj)

    # ── Pension Schemes ──
    for ps in data.get('pension_schemes', []):
        if merge and PensionScheme.query.filter_by(user_id=uid, name=ps['name']).first():
            continue
        obj = PensionScheme(user_id=uid, name=ps['name'],
                            scheme_type=ps.get('scheme_type', 'Private'),
                            contributions=ps.get('contributions', 0),
                            employer_match=ps.get('employer_match', 0),
                            balance=ps.get('balance', 0), notes=ps.get('notes'))
        db.session.add(obj)

    # ── SSNIT Contributions ──
    for sc in data.get('ssnit_contributions', []):
        if merge and SSNITContribution.query.filter_by(user_id=uid, year=sc['year'], month=sc['month']).first():
            continue
        obj = SSNITContribution(user_id=uid, month=sc['month'], year=sc['year'],
                                amount=sc['amount'], employer=sc.get('employer'),
                                employee_number=sc.get('employee_number'))
        db.session.add(obj)

    # ── Net Worth Snapshots ──
    for nw in data.get('net_worth_snapshots', []):
        obj = NetWorthSnapshot(user_id=uid, date=_parse_dt(nw.get('date')) or datetime.utcnow(),
                               total_assets=nw.get('total_assets', 0),
                               total_liabilities=nw.get('total_liabilities', 0),
                               net_worth=nw.get('net_worth', 0),
                               breakdown_json=nw.get('breakdown_json'))
        db.session.add(obj)

    # ── Fixed Assets ──
    for fa in data.get('fixed_assets', []):
        if merge and FixedAsset.query.filter_by(user_id=uid, name=fa['name']).first():
            continue
        obj = FixedAsset(user_id=uid, name=fa['name'],
                         asset_category=fa.get('asset_category', 'Equipment'),
                         purchase_date=_parse_dt(fa.get('purchase_date')),
                         purchase_price=fa.get('purchase_price', 0),
                         current_value=fa.get('current_value', 0),
                         location=fa.get('location'),
                         condition=fa.get('condition', 'Good'),
                         depreciation_rate=fa.get('depreciation_rate', 0),
                         notes=fa.get('notes'))
        db.session.add(obj)

    # ── Cash Flow Projections ──
    for cf in data.get('cashflow_projections', []):
        if merge and CashFlowProjection.query.filter_by(user_id=uid, year=cf['year'], month=cf['month']).first():
            continue
        obj = CashFlowProjection(user_id=uid, month=cf['month'], year=cf['year'],
                                 projected_income=cf.get('projected_income', 0),
                                 projected_expenses=cf.get('projected_expenses', 0),
                                 actual_income=cf.get('actual_income', 0),
                                 actual_expenses=cf.get('actual_expenses', 0),
                                 notes=cf.get('notes'))
        db.session.add(obj)

    # ── Cash Flow Alerts ──
    for ca in data.get('cashflow_alerts', []):
        obj = CashFlowAlert(user_id=uid, alert_type=ca['alert_type'],
                            threshold=ca.get('threshold'),
                            message=ca.get('message'),
                            is_active=ca.get('is_active', True))
        db.session.add(obj)

    # ── Budget Periods ──
    for bp_data in data.get('budget_periods', []):
        if merge and BudgetPeriod.query.filter_by(user_id=uid, name=bp_data['name']).first():
            continue
        obj = BudgetPeriod(user_id=uid, name=bp_data['name'],
                           start_date=_parse_dt(bp_data.get('start_date')) or datetime.utcnow(),
                           end_date=_parse_dt(bp_data.get('end_date')) or datetime.utcnow(),
                           total_budget=bp_data.get('total_budget', 0),
                           notes=bp_data.get('notes'))
        db.session.add(obj)

    # ── Calendar Events ──
    for ce in data.get('calendar_events', []):
        if merge and CalendarEvent.query.filter_by(user_id=uid, title=ce['title'], event_date=_parse_dt(ce.get('event_date'))).first():
            continue
        obj = CalendarEvent(user_id=uid, title=ce['title'],
                            description=ce.get('description'),
                            event_type=ce.get('event_type', 'Custom'),
                            event_date=_parse_dt(ce.get('event_date')) or datetime.utcnow(),
                            amount=ce.get('amount'),
                            reminder_date=_parse_dt(ce.get('reminder_date')),
                            reminder_enabled=ce.get('reminder_enabled', False),
                            is_recurring=ce.get('is_recurring', False),
                            color=ce.get('color', '#6366f1'))
        db.session.add(obj)

    # ── Automation Rules ──
    for ar in data.get('automation_rules', []):
        if merge and AutomationRule.query.filter_by(user_id=uid, name=ar['name']).first():
            continue
        obj = AutomationRule(user_id=uid, name=ar['name'],
                             trigger_type=ar['trigger_type'],
                             condition=ar.get('condition'),
                             action_type=ar['action_type'],
                             action_params=ar.get('action_params'),
                             is_active=ar.get('is_active', True))
        db.session.add(obj)

    # ── Webhook Endpoints ──
    for we in data.get('webhook_endpoints', []):
        if merge and WebhookEndpoint.query.filter_by(user_id=uid, name=we['name']).first():
            continue
        obj = WebhookEndpoint(user_id=uid, name=we['name'], url=we['url'],
                              events=we.get('events'), secret=we.get('secret'),
                              is_active=we.get('is_active', True))
        db.session.add(obj)

    # ── Bank Reconciliations ──
    for br_data in data.get('bank_reconciliations', []):
        wal = wallet_map.get(br_data.get('wallet'))
        if not wal:
            continue
        obj = BankReconciliation(user_id=uid, wallet_id=wal.id,
                                 statement_balance=br_data['statement_balance'],
                                 reconciled_balance=br_data.get('reconciled_balance'),
                                 date=_parse_dt(br_data.get('date')) or datetime.utcnow(),
                                 status=br_data.get('status', 'pending'),
                                 notes=br_data.get('notes'))
        db.session.add(obj)

    # ── Chart of Accounts ──
    coa_map = {}
    for coa in data.get('chart_of_accounts', []):
        if merge and ChartOfAccount.query.filter_by(user_id=uid, code=coa['code']).first():
            existing = ChartOfAccount.query.filter_by(user_id=uid, code=coa['code']).first()
            coa_map[coa['code']] = existing
            continue
        obj = ChartOfAccount(user_id=uid, code=coa['code'], name=coa['name'],
                             account_type=coa['account_type'],
                             balance=coa.get('balance', 0))
        db.session.add(obj)
        db.session.flush()
        coa_map[coa['code']] = obj
    # Set parent references
    for coa in data.get('chart_of_accounts', []):
        if coa.get('parent_code') and coa['code'] in coa_map and coa['parent_code'] in coa_map:
            coa_map[coa['code']].parent_id = coa_map[coa['parent_code']].id

    # ── Journal Entries ──
    for je in data.get('journal_entries', []):
        debit = coa_map.get(je.get('debit_account_code'))
        credit = coa_map.get(je.get('credit_account_code'))
        if not debit or not credit:
            continue
        obj = JournalEntry(user_id=uid,
                           date=_parse_dt(je.get('date')) or datetime.utcnow(),
                           description=je['description'],
                           debit_account_id=debit.id,
                           credit_account_id=credit.id,
                           amount=je['amount'],
                           reference=je.get('reference'))
        db.session.add(obj)

    # ── Commitments ──
    for cm in data.get('commitments', []):
        if merge and Commitment.query.filter_by(user_id=uid, name=cm['name']).first():
            continue
        obj = Commitment(user_id=uid, name=cm['name'],
                         commitment_category=cm.get('commitment_category', 'Custom'),
                         amount=cm.get('amount', 0),
                         frequency=cm.get('frequency', 'one_time'),
                         due_date=_parse_dt(cm.get('due_date')),
                         status=cm.get('status', 'pending'),
                         notes=cm.get('notes'))
        db.session.add(obj)

    # ── SMC Contracts (with payments) ──
    for sc in data.get('smc_contracts', []):
        if merge and SMCContract.query.filter_by(user_id=uid, contract_number=sc['contract_number']).first():
            continue
        contract = SMCContract(user_id=uid,
                               contract_number=sc['contract_number'],
                               title=sc['title'],
                               description=sc.get('description'),
                               contract_value=sc.get('contract_value', 0),
                               start_date=_parse_dt(sc.get('start_date')),
                               end_date=_parse_dt(sc.get('end_date')),
                               status=sc.get('status', 'active'),
                               location=sc.get('location'),
                               notes=sc.get('notes'))
        db.session.add(contract)
        db.session.flush()
        for cp in sc.get('payments', []):
            pay = ContractPayment(user_id=uid, contract_id=contract.id,
                                  amount=cp['amount'],
                                  description=cp.get('description'),
                                  payment_date=_parse_dt(cp.get('payment_date')) or datetime.utcnow(),
                                  status=cp.get('status', 'pending'))
            db.session.add(pay)

    # ── Construction Works ──
    for cw in data.get('construction_works', []):
        if merge and ConstructionWork.query.filter_by(user_id=uid, project_name=cw['project_name']).first():
            continue
        obj = ConstructionWork(user_id=uid, project_name=cw['project_name'],
                               description=cw.get('description'),
                               location=cw.get('location'),
                               budget=cw.get('budget', 0), spent=cw.get('spent', 0),
                               status=cw.get('status', 'planning'),
                               start_date=_parse_dt(cw.get('start_date')),
                               end_date=_parse_dt(cw.get('end_date')),
                               contractor=cw.get('contractor'),
                               notes=cw.get('notes'))
        db.session.add(obj)

    # ── Global Entities ──
    for ge in data.get('global_entities', []):
        if merge and GlobalEntity.query.filter_by(user_id=uid, name=ge['name']).first():
            continue
        obj = GlobalEntity(user_id=uid, name=ge['name'],
                           entity_type=ge.get('entity_type', 'Business'),
                           ownership_percent=ge.get('ownership_percent', 100),
                           value=ge.get('value', 0),
                           description=ge.get('description'),
                           notes=ge.get('notes'))
        db.session.add(obj)

    # ── Notification Preferences ──
    for np_data in data.get('notification_preferences', []):
        if merge and NotificationPreference.query.filter_by(user_id=uid, notification_type=np_data['notification_type']).first():
            continue
        obj = NotificationPreference(user_id=uid,
                                     notification_type=np_data['notification_type'],
                                     enabled=np_data.get('enabled', True))
        db.session.add(obj)

    # ── Notifications ──
    for n_data in data.get('notifications', []):
        obj = Notification(user_id=uid, title=n_data['title'],
                           message=n_data['message'],
                           notification_type=n_data.get('notification_type', 'info'),
                           is_read=n_data.get('is_read', False),
                           created_at=_parse_dt(n_data.get('created_at')) or datetime.utcnow())
        db.session.add(obj)

    # ── Wallet Shares ──
    from .models import User
    for s_data in data.get('wallet_shares', []):
        wal = wallet_map.get(s_data.get('wallet'))
        shared_with = User.query.filter_by(email=s_data.get('shared_with_email')).first()
        if wal and shared_with:
            # Check if share already exists (for merge mode)
            if merge:
                existing = WalletShare.query.filter_by(wallet_id=wal.id, shared_with_id=shared_with.id).first()
                if existing:
                    continue
            obj = WalletShare(wallet_id=wal.id, owner_id=uid,
                              shared_with_id=shared_with.id,
                              permission=s_data.get('permission', 'view'),
                              accepted=s_data.get('accepted', False))
            db.session.add(obj)

    db.session.flush()


# ──────────────────────────────────────────────
# API Endpoints
# ──────────────────────────────────────────────
@backup_bp.route('/backup/preview', methods=['POST'])
@login_required
def preview_backup():
    """Parse an uploaded backup file and return a summary without restoring."""
    file = request.files.get('file')
    try:
        data, file_size = _read_backup_upload(file)
    except Exception as e:
        return jsonify({'error': f'Failed to parse: {str(e)}'}), 400

    # Build summary
    summary = {}
    entity_keys = [
        ('wallets', 'Wallets'), ('categories', 'Categories'),
        ('expenses', 'Transactions'), ('budgets', 'Budgets'),
        ('recurring_transactions', 'Recurring'), ('projects', 'Projects'),
        ('financial_summaries', 'Summaries'), ('wishlist', 'Wishlist'),
        ('creditors', 'Creditors'), ('debtors', 'Debtors'),
        ('goals', 'Goals'), ('investments', 'Investments'),
        ('insurance_policies', 'Insurance'), ('pension_schemes', 'Pensions'),
        ('ssnit_contributions', 'SSNIT'), ('net_worth_snapshots', 'Net Worth'),
        ('fixed_assets', 'Fixed Assets'), ('cashflow_projections', 'Cash Flow'),
        ('calendar_events', 'Calendar'), ('automation_rules', 'Automation'),
        ('commitments', 'Commitments'), ('smc_contracts', 'SMC Contracts'),
        ('construction_works', 'Construction'), ('global_entities', 'Global Entities'),
        ('chart_of_accounts', 'Accounts'), ('journal_entries', 'Journal Entries'),
    ]
    total = 0
    for key, label in entity_keys:
        count = len(data.get(key, []))
        if count > 0:
            summary[label] = count
            total += count

    # Check integrity
    checksum_valid = None
    if 'checksum' in data:
        expected = data['checksum']
        actual = _compute_checksum(data)
        checksum_valid = (expected == actual)

    restore_blocker = None
    if checksum_valid is not False:
        try:
            assert_legacy_restore_safe(current_user.id, data)
        except ValueError as exc:
            restore_blocker = str(exc)

    return jsonify({
        'restore_blocker': restore_blocker,
        'backup_date': data.get('backup_date'),
        'backup_version': data.get('backup_version'),
        'user': data.get('user', {}),
        'record_count': total,
        'entities': summary,
        'checksum_valid': checksum_valid,
        'file_size': file_size
    })


@backup_bp.route('/backup/verify', methods=['POST'])
@login_required
def verify_backup():
    """Verify a backup file's integrity via checksum."""
    file = request.files.get('file')
    if file and (file.filename or '').lower().endswith('.zip'):
        from . import account_archive
        try:
            raw = file.read(account_archive.LIMIT + 1)
            manifest, _, _ = account_archive.unpack(raw)
        except (ValueError, TypeError, ArithmeticError) as exc:
            return jsonify(error=str(exc)), 400
        return jsonify(valid=True, message='Account ZIP records and attachment checksums verified.',
                       backup_date=manifest['created'], record_count=sum(manifest['counts'].values()),
                       expected_checksum=manifest['records_sha256'][:12],
                       actual_checksum=manifest['records_sha256'][:12])
    try:
        data, file_size = _read_backup_upload(file)
    except Exception as e:
        return jsonify({'error': f'Failed to parse: {str(e)}'}), 400

    if 'checksum' not in data:
        return jsonify({
            'valid': False,
            'message': 'No checksum found in this backup file. It may be from an older version.'
        })

    expected = data['checksum']
    actual = _compute_checksum(data)

    return jsonify({
        'valid': expected == actual,
        'message': 'Backup integrity verified — file is intact.' if expected == actual
                   else 'Checksum mismatch — file may be corrupted or tampered with.',
        'expected_checksum': expected[:12] + '...',
        'actual_checksum': actual[:12] + '...',
        'backup_date': data.get('backup_date'),
        'record_count': data.get('record_count', 0)
    })


@backup_bp.route('/backup/history')
@login_required
def backup_history():
    """Return backup history as JSON."""
    uid = current_user.id
    entries = BackupHistory.query.filter_by(user_id=uid).order_by(BackupHistory.created_at.desc()).limit(50).all()
    return jsonify([{
        'id': e.id,
        'backup_type': e.backup_type,
        'file_name': e.file_name,
        'file_size': e.file_size,
        'record_count': e.record_count,
        'checksum': e.checksum[:12] + '...' if e.checksum else None,
        'status': e.status,
        'notes': e.notes,
        'created_at': e.created_at.isoformat() if e.created_at else None
    } for e in entries])
