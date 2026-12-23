from flask import render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from . import db
from .models import CapitalAllocation, EquityCapital, EquityTransaction, Expense, Category, Project, ProjectCategory, Wallet, DebtPayment
from .routes_equity import _record_journal_entry
from .project_expenses import (
    PROJECT_TYPE_OPTIONS,
    is_project_category,
    normalize_project_type,
)
from .utils import get_exchange_rate
from .utils import apply_transaction_to_wallet
from .currencies import CURRENCIES
from .auditing import record_audit, snapshot_transaction
from .finance import scope_filter
from .finance_planning import money
from .models import TransactionClassification
from datetime import datetime, timedelta
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload


def _normalize_currency(code, fallback='GHS'):
    fallback_currency = (fallback or 'GHS').upper().strip()[:10] or 'GHS'
    normalized_currency = (code or fallback_currency).upper().strip()[:10]
    return normalized_currency or fallback_currency


def _build_currency_converter(target_currency='GHS'):
    normalized_target = _normalize_currency(target_currency)
    rate_cache = {}

    def convert_amount(amount, from_currency):
        numeric_amount = float(amount or 0)
        normalized_source = _normalize_currency(from_currency, fallback=normalized_target)
        if normalized_source == normalized_target:
            return numeric_amount

        cache_key = (normalized_source, normalized_target)
        if cache_key not in rate_cache:
            rate_cache[cache_key] = get_exchange_rate(normalized_source, normalized_target)

        return numeric_amount * rate_cache[cache_key]

    return convert_amount


def _expense_amount_in_currency(expense, convert_amount, target_currency='GHS'):
    normalized_target = _normalize_currency(target_currency)
    wallet_currency = _normalize_currency(expense.wallet.currency if expense.wallet else None, fallback='GHS')
    original_currency = _normalize_currency(expense.original_currency, fallback=wallet_currency)
    stored_amount = float(expense.amount or 0)
    original_amount = float(expense.original_amount) if expense.original_amount is not None else None

    # Trust same-currency stored amounts unless the record still looks like a
    # legacy foreign-currency entry that was saved before conversion support.
    if wallet_currency == normalized_target:
        if original_amount is not None and original_currency != normalized_target and abs(stored_amount - original_amount) < 0.01:
            return convert_amount(original_amount, original_currency)
        return stored_amount

    return convert_amount(stored_amount, wallet_currency)


def _format_currency_amount(amount, currency):
    return f"{_normalize_currency(currency)} {float(amount or 0):,.2f}"


def _transaction_list_args():
    keys = ('sort', 'order', 'search', 'category', 'wallet', 'type', 'from', 'to',
            'scope', 'project_id', 'page')
    return {key: request.args[key] for key in keys if request.args.get(key)}


def register_routes(main):

    @main.route('/add', methods=['GET', 'POST'])
    @login_required
    def add_expense():
        categories = Category.query.filter_by(user_id=current_user.id).all()
        wallets = Wallet.query.filter_by(user_id=current_user.id).all()

        if request.method == 'POST':
            description = request.form.get('description')
            category_id_str = request.form.get('category')
            fallback_category=Category.query.filter_by(user_id=current_user.id).first()
            if not category_id_str and not fallback_category:
                flash('Create a category and wallet before recording transactions.', 'error')
                return redirect(url_for('main.add_expense'))
            category_id = int(category_id_str) if category_id_str else fallback_category.id
            category = Category.query.filter_by(id=category_id, user_id=current_user.id).first_or_404()
            wallet_id_str = request.form.get('wallet')
            if not wallet_id_str:
                flash('Please select a wallet!', 'error')
                return redirect(url_for('main.add_expense'))
            wallet_id = int(wallet_id_str)
            date_str = request.form.get('date')
            notes = request.form.get('notes', '')
            tags = request.form.get('tags', '')
            transaction_type = request.form.get('transaction_type', 'expense')
            income_source = (request.form.get('income_source') or '').strip() or None
            currency = _normalize_currency(request.form.get('currency'))

            if transaction_type != 'income':
                income_source = None

            if not description or not description.strip():
                flash('Description is required!', 'error')
                return redirect(url_for('main.add_expense'))

            if transaction_type == 'income' and not income_source:
                flash('Please provide the source of income.', 'error')
                return redirect(url_for('main.add_expense'))

            try:
                input_amount = float(money(request.form.get('amount')))
                if input_amount <= 0:
                     flash('Amount must be greater than 0!', 'error')
                     return redirect(url_for('main.add_expense'))
            except (ValueError, TypeError):
                flash('Invalid amount provided!', 'error')
                return redirect(url_for('main.add_expense'))

            try:
                date_obj = datetime.strptime(date_str, '%Y-%m-%d') if date_str else datetime.utcnow()
            except ValueError:
                flash('Choose a valid transaction date.', 'error')
                return redirect(url_for('main.add_expense'))

            # Handle file upload
            receipt_path = None
            if 'receipt' in request.files:
                file = request.files['receipt']
                if file and file.filename:
                    import os
                    from werkzeug.utils import secure_filename
                    filename = secure_filename(file.filename)
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    filename = f"{timestamp}_{filename}"
                    filepath = os.path.join('app', 'static', 'receipts', filename)
                    file.save(filepath)
                    receipt_path = f"receipts/{filename}"

            # Currency Conversion Logic
            wallet = Wallet.query.filter_by(id=wallet_id, user_id=current_user.id).first_or_404()
            wallet_currency = _normalize_currency(wallet.currency, fallback='GHS')
            converted_amount = input_amount

            if currency != wallet_currency:
                rate = get_exchange_rate(currency, wallet_currency)
                converted_amount = input_amount * rate
                converted_amount = float(money(converted_amount))
                print(f"Converting {input_amount} {currency} to {converted_amount} {wallet_currency} (Rate: {rate})")

            if transaction_type == 'transfer':
                to_wallet_id_str = request.form.get('to_wallet')
                if not to_wallet_id_str:
                    flash('Please select a destination wallet for the transfer.', 'error')
                    return redirect(url_for('main.add_expense'))

                to_wallet_id = int(to_wallet_id_str)
                if wallet_id == to_wallet_id:
                    flash('Cannot transfer to the same wallet!', 'error')
                    return redirect(url_for('main.add_expense'))

                to_wallet = Wallet.query.filter_by(id=to_wallet_id, user_id=current_user.id).first_or_404()
                if not to_wallet:
                    flash('Destination wallet not found!', 'error')
                    return redirect(url_for('main.add_expense'))

                # Ensure "Transfer" category exists for this user
                transfer_cat = Category.query.filter_by(name='Transfer', user_id=current_user.id).first()
                if not transfer_cat:
                    transfer_cat = Category(name='Transfer', icon='??', user_id=current_user.id)
                    db.session.add(transfer_cat)
                    db.session.flush() # flush to get ID
                category_id = transfer_cat.id

                # Create the withdrawal record (source wallet)
                expense_out = Expense(
                    user_id=current_user.id,
                    amount=converted_amount,
                    description=f"Transfer to {to_wallet.name}: {description}",
                    category_id=category_id,
                    wallet_id=wallet_id,
                    date=date_obj,
                    notes=notes,
                    tags=tags,
                    receipt_path=receipt_path,
                    transaction_type='transfer_out',
                    original_amount=input_amount,
                    original_currency=currency
                )
                db.session.add(expense_out)
                db.session.flush()
                record_audit(current_user.id, 'create', 'expense', expense_out.id,
                             after=snapshot_transaction(expense_out))
                apply_transaction_to_wallet(wallet, 'transfer_out', converted_amount)

                # Create the deposit record (destination wallet)
                to_converted_amount = input_amount
                to_wallet_currency = _normalize_currency(to_wallet.currency, fallback='GHS')
                if currency != to_wallet_currency:
                    rate = get_exchange_rate(currency, to_wallet_currency)
                    to_converted_amount = input_amount * rate
                    to_converted_amount = float(money(to_converted_amount))

                expense_in = Expense(
                    user_id=current_user.id,
                    amount=to_converted_amount,
                    description=f"Transfer from {wallet.name}: {description}",
                    category_id=category_id,
                    wallet_id=to_wallet_id,
                    date=date_obj,
                    notes=notes,
                    tags=tags,
                    receipt_path=receipt_path,
                    transaction_type='transfer_in',
                    original_amount=input_amount,
                    original_currency=currency
                )
                db.session.add(expense_in)
                db.session.flush()
                record_audit(current_user.id, 'create', 'expense', expense_in.id,
                             after=snapshot_transaction(expense_in))
                apply_transaction_to_wallet(to_wallet, 'transfer_in', to_converted_amount)

                db.session.commit()
                flash(f'Transfer successful! ({input_amount} {currency})', 'success')

            else:
                project = None
                financial_scope = (request.form.get('financial_scope') or ('projects' if request.form.get('project_id') else 'personal')).lower()
                if financial_scope not in ('personal','projects'):
                    flash('Choose Personal or Project scope.','error')
                    return redirect(url_for('main.add_expense'))
                funding_source = request.form.get('equity_funding_source', 'regular_wallet')
                project_id = request.form.get('project_id')
                business_category_id = request.form.get('business_category_id')
                if project_id:
                    project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
                    if business_category_id and str(project.category_id) != business_category_id:
                        flash('Select a project within the chosen business category.', 'error')
                        return redirect(url_for('main.add_expense'))
                if financial_scope == 'projects' and not project:
                    flash('Please select a project for a project transaction.', 'error')
                    return redirect(url_for('main.add_expense'))
                if financial_scope != 'projects':
                    project = None
                if funding_source != 'regular_wallet' and (transaction_type != 'expense' or not project or not project.category_id):
                    flash('Equity funding can only be used for an expense linked to a project category.', 'error')
                    return redirect(url_for('main.add_expense'))
                equity = None
                if funding_source != 'regular_wallet':
                    equity = EquityCapital.query.filter_by(user_id=current_user.id, category_id=project.category_id).first()
                    if not equity:
                        equity = EquityCapital(user_id=current_user.id, category_id=project.category_id)
                        db.session.add(equity)
                        db.session.flush()
                    if funding_source == 'opening_capital':
                        if equity.total_initial_capital:
                            flash('This category already has opening capital. Use contributed capital instead.', 'error')
                            return redirect(url_for('main.add_expense'))
                        equity.initial_capital = converted_amount
                    elif funding_source in {'owner_injection', 'partner_contribution'}:
                        equity_transaction = EquityTransaction(
                            user_id=current_user.id, equity_capital_id=equity.id,
                            transaction_type='injection' if funding_source == 'owner_injection' else 'partner_contribution',
                            amount=converted_amount, date=date_obj, wallet_id=wallet.id,
                            description=f'Funding for transaction: {description}',
                            partner_name=(request.form.get('partner_name') or '').strip() or None,
                        )
                        if funding_source == 'partner_contribution' and not equity_transaction.partner_name:
                            flash('Provide the partner or investor name.', 'error')
                            return redirect(url_for('main.add_expense'))
                        db.session.add(equity_transaction)
                        db.session.flush()
                        apply_transaction_to_wallet(wallet, 'income', converted_amount)
                        _record_journal_entry(equity_transaction, project.category.name)
                    elif funding_source == 'capital' and converted_amount > equity.available_contributed_capital:
                        flash(f'Only {equity.available_contributed_capital:,.2f} is available from contributed capital.', 'error')
                        return redirect(url_for('main.add_expense'))
                    elif funding_source == 'retained' and converted_amount > equity.available_retained_earnings:
                        flash(f'Only {equity.available_retained_earnings:,.2f} is available from retained earnings.', 'error')
                        return redirect(url_for('main.add_expense'))
                project_type = None
                if is_project_category(category):
                    project_type = normalize_project_type(request.form.get('project_type'))
                    if not project_type:
                        flash('Please select a project type for this project transaction.', 'error')
                        return redirect(url_for('main.add_expense'))

                expense = Expense(
                    user_id=current_user.id,
                    amount=converted_amount,
                    description=description,
                    category_id=category_id,
                    wallet_id=wallet_id,
                    date=date_obj,
                    notes=notes,
                    tags=tags,
                    income_source=income_source,
                    project_type=project_type,
                    project_id=project.id if project else None,
                    receipt_path=receipt_path,
                    transaction_type=transaction_type,
                    original_amount=input_amount,
                    original_currency=currency
                )
                db.session.add(expense)
                if request.form.get('financial_scope') == 'personal':
                    expense.scope_decision = TransactionClassification(user_id=current_user.id, scope='personal')
                db.session.flush()
                record_audit(current_user.id, 'create', 'expense', expense.id,
                             after=snapshot_transaction(expense))

                if equity:
                    db.session.add(CapitalAllocation(
                        user_id=current_user.id, equity_capital_id=equity.id, project_id=project.id,
                        expense_id=expense.id, allocation_type='project_funding',
                        funding_source='capital' if funding_source in {'opening_capital', 'owner_injection', 'partner_contribution'} else funding_source,
                        amount=converted_amount, date=date_obj,
                        description=f'Funding for transaction: {description}',
                    ))

                # Update wallet balance (using converted amount)
                apply_transaction_to_wallet(wallet, transaction_type, converted_amount)

                try:
                    db.session.commit()
                except SQLAlchemyError:
                    # The expense, any equity movement/allocation, and wallet update
                    # are deliberately one unit of work.
                    db.session.rollback()
                    flash('The transaction could not be saved. No balances were changed.', 'error')
                    return redirect(url_for('main.add_expense'))
                flash(f'Transaction added successfully! ({input_amount} {currency})', 'success')

            action = request.form.get('action')
            if action == 'save_and_continue':
                return redirect(url_for('main.add_expense'))
            else:
                return redirect(url_for('main.all_expenses'))

        return render_template(
            'add_expense.html',
            categories=categories,
            wallets=wallets,
            projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),
            project_categories=ProjectCategory.query.filter_by(user_id=current_user.id).order_by(ProjectCategory.name).all(),
            equity_balances={str(e.category_id): {'capital': e.available_contributed_capital, 'retained': e.available_retained_earnings}
                             for e in EquityCapital.query.filter_by(user_id=current_user.id).all()},
            currencies=CURRENCIES,
            project_type_options=PROJECT_TYPE_OPTIONS,
            now_date=datetime.utcnow().strftime('%Y-%m-%d')
        )

    @main.route('/edit/<int:id>', methods=['GET', 'POST'])
    @login_required
    def edit_expense(id):
        expense = Expense.query.filter_by(id=id, user_id=current_user.id).first_or_404()
        categories = Category.query.filter_by(user_id=current_user.id).all()
        wallets = Wallet.query.filter_by(user_id=current_user.id).all()

        list_args = _transaction_list_args()
        edit_url = url_for('main.edit_expense', id=id, **list_args)
        list_url = url_for('main.all_expenses', **list_args)

        if request.method == 'POST':
            before_snapshot = snapshot_transaction(expense)
            old_amount = expense.amount
            old_type = expense.transaction_type
            old_wallet_id = expense.wallet_id
            wallet_id = int(request.form.get('wallet'))
            try:
                input_amount = float(money(request.form.get('amount')))
                if input_amount<=0:
                    raise ValueError('Amount must be positive.')
                new_date=datetime.strptime(request.form['date'],'%Y-%m-%d') if request.form.get('date') else expense.date
            except (ValueError,TypeError):
                flash('Enter a positive finite amount and valid date.','error')
                return redirect(edit_url)
            category_id = int(request.form.get('category'))
            category = Category.query.filter_by(id=category_id, user_id=current_user.id).first_or_404()
            transaction_type = request.form.get('transaction_type', 'expense')
            income_source = (request.form.get('income_source') or '').strip() or None
            currency = _normalize_currency(
                request.form.get('currency'),
                fallback=expense.original_currency or (expense.wallet.currency if expense.wallet else 'GHS')
            )
            project_type = None
            project = None
            financial_scope = (request.form.get('financial_scope') or ('projects' if request.form.get('project_id') else 'personal')).lower()
            if financial_scope not in ('personal','projects'):
                flash('Choose Personal or Project scope.','error')
                return redirect(edit_url)
            project_id = request.form.get('project_id')
            business_category_id = request.form.get('business_category_id')
            if project_id:
                project = Project.query.filter_by(id=project_id, user_id=current_user.id).first_or_404()
                if business_category_id and str(project.category_id) != business_category_id:
                    flash('Select a project within the chosen business category.', 'error')
                    return redirect(edit_url)
            if financial_scope == 'projects' and not project:
                flash('Please select a project for a project transaction.', 'error')
                return redirect(edit_url)
            if financial_scope != 'projects':
                project = None

            if transaction_type != 'income':
                income_source = None
            elif not income_source:
                flash('Please provide the source of income.', 'error')
                return redirect(edit_url)

            if is_project_category(category):
                project_type = normalize_project_type(request.form.get('project_type'))
                if not project_type:
                    flash('Please select a project type for this project transaction.', 'error')
                    return redirect(edit_url)

            new_wallet = Wallet.query.filter_by(id=wallet_id, user_id=current_user.id).first_or_404()
            wallet_currency = _normalize_currency(new_wallet.currency, fallback='GHS')
            converted_amount = input_amount
            if currency != wallet_currency:
                rate = get_exchange_rate(currency, wallet_currency)
                converted_amount = input_amount * rate
                converted_amount = float(money(converted_amount))

            if expense.capital_role == 'mixed' and (wallet_currency != expense.wallet.currency
                    or money(converted_amount) < expense.capital_top_up_amount + (expense.capital_reused_amount or 0)
                    or money(converted_amount) == expense.capital_top_up_amount):
                flash('Adjust or clear the capital split before changing wallet currency or reducing the expense below its funding portions.', 'error')
                return redirect(edit_url)
            if expense.capital_role and (transaction_type != old_type or
                    (project and project.category_id != expense.capital_pool.category_id)):
                flash('Clear the capital classification before changing its type or business line.', 'error')
                return redirect(edit_url)
            expense.amount = converted_amount
            expense.original_amount = input_amount
            expense.original_currency = currency
            expense.description = request.form.get('description')
            expense.category_id = category_id
            expense.wallet_id = wallet_id
            expense.notes = request.form.get('notes', '')
            expense.tags = request.form.get('tags', '')
            expense.income_source = income_source
            expense.project_type = project_type
            expense.project_id = project.id if project else None
            if request.form.get('financial_scope'):
                expense.scope_decision = expense.scope_decision or TransactionClassification(user_id=current_user.id)
                expense.scope_decision.scope = financial_scope
            expense.transaction_type = transaction_type
            date_str = request.form.get('date')

            if date_str:
                expense.date = new_date

            # Handle file upload
            if 'receipt' in request.files:
                file = request.files['receipt']
                if file and file.filename:
                    import os
                    from werkzeug.utils import secure_filename
                    filename = secure_filename(file.filename)
                    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
                    filename = f"{timestamp}_{filename}"
                    filepath = os.path.join('app', 'static', 'receipts', filename)
                    file.save(filepath)
                    expense.receipt_path = f"receipts/{filename}"

            # Update wallet balances
            old_wallet = Wallet.query.filter_by(id=old_wallet_id, user_id=current_user.id).first_or_404()

            # Reverse old transaction
            apply_transaction_to_wallet(old_wallet, old_type, old_amount, reverse=True)

            # Apply new transaction
            apply_transaction_to_wallet(new_wallet, expense.transaction_type, converted_amount)

            record_audit(current_user.id, 'update', 'expense', expense.id,
                         before=before_snapshot, after=snapshot_transaction(expense),
                         reason=(request.form.get('change_reason') or '').strip() or None)
            db.session.commit()
            flash('Transaction updated successfully!', 'success')
            return redirect(list_url + f'#expense-{id}')

        return render_template(
            'edit_expense.html', edit_url=edit_url, list_url=list_url,
            expense=expense,
            categories=categories,
            wallets=wallets,
            projects=Project.query.filter_by(user_id=current_user.id).order_by(Project.name).all(),
            project_categories=ProjectCategory.query.filter_by(user_id=current_user.id).order_by(ProjectCategory.name).all(),
            currencies=CURRENCIES,
            project_type_options=PROJECT_TYPE_OPTIONS
        )

    @main.route('/delete/<int:id>', methods=['POST'])
    @login_required
    def delete_expense(id):
        expense = Expense.query.filter_by(id=id, user_id=current_user.id).first_or_404()
        deleted_snapshot = snapshot_transaction(expense)

        # Update wallet balance
        wallet = Wallet.query.filter_by(id=expense.wallet_id, user_id=current_user.id).first_or_404()
        apply_transaction_to_wallet(wallet, expense.transaction_type, expense.amount, reverse=True)

        # A creditor payment is represented by both an expense and a payment
        # record.  Removing the expense must restore the amount owed as well.
        debt_payment = DebtPayment.query.filter_by(expense_id=expense.id, user_id=current_user.id).first()
        if debt_payment:
            creditor = debt_payment.creditor
            if creditor:
                creditor.amount += debt_payment.amount
                creditor.status = 'active'
            db.session.delete(debt_payment)

        record_audit(current_user.id, 'delete', 'expense', expense.id,
                     before=deleted_snapshot,
                     reason=(request.form.get('change_reason') or '').strip() or None)
        db.session.delete(expense)
        db.session.commit()
        flash('Transaction deleted successfully!', 'success')
        return redirect(url_for('main.all_expenses'))

    @main.route('/expenses')
    @main.route('/transactions')
    @login_required
    def all_expenses():
        # Search and filter
        search_query = request.args.get('search', '')
        category_filter = request.args.get('category', '')
        wallet_filter = request.args.get('wallet', '')
        type_filter = request.args.get('type', '')
        date_from = request.args.get('from', '')
        date_to = request.args.get('to', '')

        query = Expense.query.filter_by(user_id=current_user.id)
        if request.args.get('scope'):
            query = query.filter(scope_filter(current_user.id, request.args['scope']))
        if request.args.get('project_id', type=int):
            query = query.filter(Expense.project_id == request.args.get('project_id', type=int))

        if search_query:
            query = query.filter(or_(
                Expense.description.contains(search_query),
                Expense.income_source.contains(search_query),
                Expense.project_type.contains(search_query),
                Expense.notes.contains(search_query),
                Expense.tags.contains(search_query)
            ))

        if category_filter:
            query = query.filter_by(category_id=int(category_filter))
        else:
            # Exclude Transfer category by default unless specifically filtered for it
            if type_filter != 'transfer':
                transfer_cat = Category.query.filter_by(name='Transfer', user_id=current_user.id).first()
                if transfer_cat:
                    query = query.filter(Expense.category_id != transfer_cat.id)

        if wallet_filter:
            query = query.filter_by(wallet_id=int(wallet_filter))

        if type_filter:
            if type_filter == 'transfer':
                query = query.filter(Expense.transaction_type.in_(['transfer', 'transfer_out', 'transfer_in', 'expense', 'income']))
            else:
                query = query.filter_by(transaction_type=type_filter)

        if date_from:
            query = query.filter(Expense.date >= datetime.strptime(date_from, '%Y-%m-%d'))

        if date_to:
            query = query.filter(Expense.date < datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1))

        # Sorting
        sort_by = request.args.get('sort', 'date')
        sort_order = request.args.get('order', 'desc')

        if sort_by == 'date':
            if sort_order == 'asc':
                query = query.order_by(Expense.date.asc())
            else:
                query = query.order_by(Expense.date.desc())
        elif sort_by == 'description':
            if sort_order == 'asc':
                query = query.order_by(Expense.description.asc())
            else:
                query = query.order_by(Expense.description.desc())
        elif sort_by == 'category':
            query = query.join(Category)
            if sort_order == 'asc':
                query = query.order_by(Category.name.asc())
            else:
                query = query.order_by(Category.name.desc())
        elif sort_by == 'amount':
            if sort_order == 'asc':
                query = query.order_by(Expense.amount.asc())
            else:
                query = query.order_by(Expense.amount.desc())
        else:
            # Default fallback
            query = query.order_by(Expense.date.desc())

        query = query.options(
            joinedload(Expense.wallet),
            joinedload(Expense.category),
            joinedload(Expense.project),
            joinedload(Expense.capital_allocation).joinedload(CapitalAllocation.equity_capital)
        )
        expenses = query.all()
        categories = Category.query.filter_by(user_id=current_user.id).all()
        wallets = Wallet.query.filter_by(user_id=current_user.id).all()
        total_currency = _normalize_currency(current_user.default_currency, fallback='GHS')
        convert_amount = _build_currency_converter(total_currency)
        filtered_total = sum(
            _expense_amount_in_currency(expense, convert_amount, total_currency)
            for expense in expenses
        )
        filtered_total_display = _format_currency_amount(filtered_total, total_currency)

        # AJAX live search: return JSON with rendered partial
        if request.args.get('ajax') == '1':
            html = render_template('_partials/expense_rows.html', expenses=expenses, list_args=_transaction_list_args())
            return jsonify({
                'html': html,
                'count': len(expenses),
                'total_display': filtered_total_display,
                'total_currency': total_currency
            })

        return render_template('all_expenses.html', list_args=_transaction_list_args(),
                             expenses=expenses,
                             categories=categories,
                             wallets=wallets,
                             filtered_total_display=filtered_total_display,
                             filtered_total_currency=total_currency,
                             filters={
                                 'search': search_query,
                                 'category': category_filter,
                                 'wallet': wallet_filter,
                                 'type': type_filter,
                                 'from': date_from,
                                 'to': date_to,
                                 'sort': sort_by,
                                 'order': sort_order
                             })
