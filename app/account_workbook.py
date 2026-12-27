import io

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font


def account_workbook(data):
    """Build a filterable personal finance report from the account snapshot."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    record_count = 0

    def sheet(title, columns, rows):
        nonlocal record_count
        page = workbook.create_sheet(title)
        fields = columns.split()
        page.append([field.replace('_', ' ').title() for field in fields])
        for cell in page[1]:
            cell.font = Font(bold=True)
            page.column_dimensions[cell.column_letter].width = max(18, len(cell.value) + 3)
        for index, row in enumerate(rows, 2):
            record_count += 1
            for column, field in enumerate(fields, 1):
                value = row.get(field)
                cell = page.cell(index, column)
                if isinstance(value, str):
                    cell.value = ILLEGAL_CHARACTERS_RE.sub('', value)
                    cell.data_type = 's'
                else:
                    cell.value = value
        page.freeze_panes = 'A2'
        page.auto_filter.ref = page.dimensions

    sheet('Transactions', 'date description transaction_type amount category wallet original_amount original_currency notes tags', data['expenses'])
    sheet('Wallets', 'name wallet_type balance currency account_number is_shared icon', data['wallets'])
    sheet('Budgets', 'category amount period start_date end_date is_active notify_at_75 notify_at_90 notify_at_100', data['budgets'])
    sheet('Projects', 'name description category funding_source wallet custom_funding_source is_completed created_date', data['projects'])
    items = [dict(item, project=project['name']) for project in data['projects'] for item in project['items']]
    sheet('Project Items', 'project item_name description cost item_type is_completed created_date', items)
    payments = (dict(payment, project=item['project'], item_name=item['item_name'])
                for item in items for payment in item['payments'])
    sheet('Project Payments', 'project item_name amount description is_paid payment_date created_date', payments)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), record_count
