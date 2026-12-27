"""Read the data-only SQL dialect written by the account export."""
import json
import re

from .finance_archive import TABLES


SECTIONS = """
wallets categories expenses budgets recurring_transactions project_categories
project_category_expenses projects financial_summaries wishlist creditors debtors
goals investments insurance_policies pension_schemes ssnit_contributions
net_worth_snapshots fixed_assets cashflow_projections cashflow_alerts budget_periods
calendar_events automation_rules webhook_endpoints bank_reconciliations
chart_of_accounts journal_entries commitments smc_contracts construction_works
global_entities notification_preferences notifications wallet_shares
""".split()
JSON_COLUMNS = {'items', 'payments', 'tasks', 'milestones', 'dividends', 'user'}
BOOL_COLUMNS = {'enabled', 'accepted', 'reminder_enabled', 'notify_at_75', 'notify_at_90', 'notify_at_100'}
HEADER = '-- FinancialTracker account export. Run in an empty SQLite database.\nBEGIN TRANSACTION;\n'
CREATE = re.compile(r'CREATE TABLE "(\w+)" \(("(?:\w+)"(?:, "\w+")*)\);\n')
INSERT = re.compile(r'INSERT INTO "(\w+)" VALUES \(')
VALUE = re.compile(r"""'(?:[^']|'')*'|CAST\(X'[0-9a-fA-F]*' AS TEXT\)|NULL|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?""")


def _value(token, column):
    if token == 'NULL':
        return None
    if token.startswith("'"):
        value = token[1:-1].replace("''", "'")
    elif token.startswith('CAST'):
        value = bytes.fromhex(token.split("'")[1]).decode()
    else:
        value = json.loads(token)
        if column.startswith('is_') or column in BOOL_COLUMNS:
            return bool(value)
        return value
    return json.loads(value) if column in JSON_COLUMNS else value


def read_sql_export(raw):
    # Only consume the exact record syntax emitted by the writer. Uploaded SQL
    # never reaches a database connection.
    raw = raw.replace('\r\n', '\n') if raw.startswith(HEADER.split('\n')[0] + '\r\n') else raw
    if not raw.startswith(HEADER):
        raise ValueError('Select a FinancialTracker account SQL export from the Backup page.')
    evidence = {key: [] for key in (*TABLES, 'trade_line', 'statement_line', 'statement_match', 'transaction_evidence')}
    data = {key: [] for key in SECTIONS}
    targets = {**data, **{'evidence_' + key: rows for key, rows in evidence.items()}, 'backup_metadata': []}
    columns = {}
    pos = len(HEADER)
    while not raw.startswith('COMMIT;', pos):
        create = CREATE.match(raw, pos)
        if create:
            table, fields = create.groups()
            if table not in targets or table in columns:
                raise ValueError('Unexpected table in SQL export.')
            columns[table] = re.findall(r'"(\w+)"', fields)
            pos = create.end()
            continue
        insert = INSERT.match(raw, pos)
        if not insert or insert[1] not in columns:
            raise ValueError('Invalid or unsupported SQL export statement.')
        table = insert[1]
        pos = insert.end()
        row = {}
        for index, column in enumerate(columns[table]):
            if index:
                if not raw.startswith(', ', pos):
                    raise ValueError('Malformed SQL export row.')
                pos += 2
            match = VALUE.match(raw, pos)
            if not match:
                raise ValueError('Unsupported SQL export value.')
            row[column] = _value(match[0], column)
            pos = match.end()
        if not raw.startswith(');\n', pos):
            raise ValueError('Malformed SQL export row.')
        targets[table].append(row)
        pos += 3
    metadata = targets['backup_metadata']
    if raw[pos:].strip() != 'COMMIT;' or len(metadata) != 1:
        raise ValueError('Incomplete SQL export.')
    required = {'checksum', 'backup_date', 'backup_version', 'app_version', 'user', 'record_count', 'recovery_policy'}
    if (set(metadata[0]) != required
            or not re.fullmatch(r'[0-9a-f]{64}', str(metadata[0]['checksum']))
            or not isinstance(metadata[0]['record_count'], int)):
        raise ValueError('Missing or invalid SQL backup metadata.')
    return {**data, 'financial_evidence': evidence, **metadata[0]}
