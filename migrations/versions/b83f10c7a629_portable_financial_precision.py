"""Preserve PostgreSQL float and timestamp precision on MySQL account restores."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateColumn

revision = 'b83f10c7a629'
down_revision = 'a86c04d3ef12'
branch_labels = None
depends_on = None

# Freeze the portable financial columns belonging to this schema revision.
COLUMNS = {
    'audit_log': 'created_at',
    'automation_rule': 'created_at',
    'bank_reconciliation': 'statement_balance reconciled_balance date created_at',
    'bucket_movement': 'created_at',
    'budget': 'amount start_date end_date',
    'budget_period': 'start_date end_date total_budget created_at',
    'calendar_event': 'event_date amount reminder_date created_at',
    'capital_allocation': 'amount date created_at',
    'cash_flow_alert': 'threshold created_at',
    'cash_flow_projection': 'projected_income projected_expenses actual_income actual_expenses created_at',
    'chart_of_account': 'balance created_at',
    'commitment': 'amount due_date created_at',
    'construction_work': 'budget spent start_date end_date created_at',
    'contract_payment': 'amount payment_date created_at',
    'creditor': 'amount interest_rate original_amount due_date created_at minimum_payment updated_at',
    'debt_payment': 'amount date created_at',
    'debtor': 'amount interest_rate original_amount due_date created_at minimum_payment updated_at',
    'debtor_payment': 'amount date created_at',
    'dividend': 'amount date',
    'equity_capital': 'initial_capital initial_capital_date created_at updated_at',
    'equity_transaction': 'amount date created_at',
    'expense': 'amount date original_amount rate_date',
    'financial_finding_state': 'updated_at',
    'financial_period': 'closed_at',
    'financial_summary': 'total_income total_expense created_at',
    'fixed_asset': 'purchase_date purchase_price current_value depreciation_rate created_at',
    'global_entity': 'ownership_percent value created_at',
    'goal': 'target_amount current_amount deadline created_at',
    'goal_milestone': 'target_amount created_at',
    'goal_task': 'due_date created_at',
    'import_history': 'date',
    'insurance_policy': 'premium coverage start_date end_date created_at',
    'investment': 'amount_invested current_value purchase_date created_at',
    'journal_entry': 'date amount created_at',
    'money_bucket': 'created_at',
    'net_worth_snapshot': 'date total_assets total_liabilities net_worth',
    'notification': 'created_at',
    'pension_scheme': 'contributions employer_match balance created_at',
    'project': 'created_date',
    'project_category': 'created_at',
    'project_category_expense': 'amount date created_at',
    'project_funding_flow': 'date',
    'project_item': 'cost created_date',
    'project_item_payment': 'amount payment_date created_date',
    'recurring_transaction': 'amount start_date end_date last_created next_due',
    'saved_financial_report': 'created_at',
    'smc_contract': 'contract_value start_date end_date created_at',
    'ssnit_contribution': 'amount created_at',
    'statement_import': 'created_at',
    'trade_document': 'created_at',
    'transaction_classification': 'reviewed_at',
    'wallet_valuation': 'recorded_at rate_date',
    'wishlist_item': 'amount created_at',
}


def upgrade():
    conn = op.get_bind()
    if conn.dialect.name not in ('mysql', 'mariadb'):
        return
    quote = conn.dialect.identifier_preparer.quote_identifier
    for table, names in COLUMNS.items():
        inspector = sa.inspect(conn)
        changes = []
        floats = []
        for col in inspector.get_columns(table):
            if col['name'] not in names.split():
                continue
            old = col['type']
            if type(old) is mysql.FLOAT:
                new = mysql.DOUBLE(asdecimal=False)
                floats.append(col['name'])
            elif isinstance(old, mysql.DATETIME) and old.fsp != 6:
                new = mysql.DATETIME(fsp=6)
            else:
                continue
            column = sa.Column(col['name'], new, nullable=col['nullable'],
                               server_default=sa.text(col['default']) if col['default'] is not None else None,
                               comment=col.get('comment'))
            definition = str(CreateColumn(column).compile(dialect=conn.dialect))
            changes.append('MODIFY COLUMN ' + definition)
        name = quote(table)
        work_name = 'ft_b83f10_' + table
        work = quote(work_name)
        pending = inspector.has_table(work_name)
        if not changes and not pending:
            continue
        if not floats and not pending:
            conn.exec_driver_sql('ALTER TABLE ' + name + ' ' + ', '.join(changes))
            continue

        # MySQL exposes FLOAT through the text protocol with fewer digits than
        # the underlying binary32 value. A straight ALTER reveals rounding
        # artifacts in previously displayed balances. Keep both values across
        # MySQL's implicit DDL commits so an interrupted upgrade can resume.
        if not pending:
            definitions = ['id INTEGER PRIMARY KEY']
            for field in floats:
                definitions.extend([quote('binary_' + field) + ' DOUBLE', quote('display_' + field) + ' DOUBLE'])
            conn.exec_driver_sql(f'CREATE TABLE {work} (' + ', '.join(definitions) + ') ENGINE=InnoDB')
        conn.exec_driver_sql(f'LOCK TABLES {name} WRITE, {work} WRITE')
        try:
            if floats:
                values = ['id']
                for field in floats:
                    col = quote(field)
                    values.extend([f'{col} * 1e0', f'CAST({col} AS CHAR) * 1e0'])
                conn.exec_driver_sql(f'DELETE FROM {work}')
                conn.exec_driver_sql(f'INSERT INTO {work} SELECT ' + ', '.join(values) + f' FROM {name}')
            if changes:
                conn.exec_driver_sql('ALTER TABLE ' + name + ' ' + ', '.join(changes))
            staged_fields = [r[0][7:] for r in conn.exec_driver_sql(f'SHOW COLUMNS FROM {work}')
                             if r[0].startswith('binary_')]
            assignments = []
            for field in staged_fields:
                live = name + '.' + quote(field)
                binary = work + '.' + quote('binary_' + field)
                display = work + '.' + quote('display_' + field)
                assignments.append(f'{live} = IF({live} <=> {binary}, {display}, {live})')
            conn.exec_driver_sql(f'UPDATE {name} JOIN {work} ON {name}.id = {work}.id SET ' + ', '.join(assignments))
            conn.exec_driver_sql(f'DROP TABLE {work}')
        finally:
            conn.exec_driver_sql('UNLOCK TABLES')


def downgrade():
    # Older app versions can use the wider types. Narrowing them here would
    # destroy data written after the upgrade.
    pass
