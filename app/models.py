from . import db
from datetime import datetime
from sqlalchemy.dialects import mysql
import secrets
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash


# PostgreSQL and Python preserve binary64 amounts and microsecond timestamps.
# Specify matching storage on MySQL for cross-database account restores.
financial_float = db.Float().with_variant(mysql.DOUBLE(asdecimal=False), 'mysql', 'mariadb')
financial_datetime = db.DateTime().with_variant(mysql.DATETIME(fsp=6), 'mysql', 'mariadb')


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(20), default='user')  # user, admin
    default_currency = db.Column(db.String(10), default='GHS')
    theme_preference = db.Column(db.String(10), default='system')  # light, dark, system
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)
    email_verified = db.Column(db.Boolean, default=False)
    totp_secret = db.Column(db.String(32), nullable=True)
    totp_enabled = db.Column(db.Boolean, default=False)
    oauth_provider = db.Column(db.String(20), nullable=True)
    oauth_id = db.Column(db.String(200), nullable=True)
    push_prefs = db.Column(db.JSON, default=lambda: {
        'budget_alerts': True,
        'goal_milestones': True,
        'large_transactions': True,
        'payment_due': True,
        'recurring_processed': True,
    })

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.email}>'

class Wallet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    balance = db.Column(db.Numeric(20, 2), default=0.0)
    currency = db.Column(db.String(10), default='GHS')
    icon = db.Column(db.String(10), default='💰')
    wallet_type = db.Column(db.String(20), default='cash')  # cash, bank, crypto, ewallet
    account_number = db.Column(db.String(50), nullable=True)  # For bank accounts
    is_shared = db.Column(db.Boolean, default=False)
    user = db.relationship('User', backref=db.backref('wallets', cascade='all, delete-orphan'), lazy=True)
    expenses = db.relationship('Expense', backref='wallet', lazy=True)

    def __repr__(self):
        return f'<Wallet {self.name}>'


class WalletShare(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    shared_with_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    permission = db.Column(db.String(20), default='view')  # view, contribute, manage
    accepted = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    wallet = db.relationship('Wallet', backref=db.backref('shares', cascade='all, delete-orphan', lazy=True))
    owner = db.relationship('User', foreign_keys=[owner_id], backref=db.backref('wallet_shares_sent', lazy=True))
    shared_with = db.relationship('User', foreign_keys=[shared_with_id], backref=db.backref('wallet_shares_received', lazy=True))

    def __repr__(self):
        return f'<WalletShare wallet={self.wallet_id} to user={self.shared_with_id} ({self.permission})>'


class Category(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(50), nullable=False)
    icon = db.Column(db.String(10), default='📝')
    is_custom = db.Column(db.Boolean, default=False)
    user = db.relationship('User', backref=db.backref('categories', cascade='all, delete-orphan'), lazy=True)
    expenses = db.relationship('Expense', backref='category', lazy=True)
    budgets = db.relationship('Budget', backref='category', lazy=True)

    def __repr__(self):
        return f'<Category {self.name}>'

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    description = db.Column(db.String(200), nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    tags = db.Column(db.String(200), nullable=True)
    capital_reused_amount = db.Column(db.Numeric(20, 2))
    capital_top_up_amount = db.Column(db.Numeric(20, 2))
    capital_role = db.Column(db.String(24))
    capital_pool_id = db.Column(db.Integer, db.ForeignKey('equity_capital.id'), index=True)
    capital_pool = db.relationship('EquityCapital', backref='recorded_contributions')
    income_source = db.Column(db.String(150), nullable=True)
    receipt_path = db.Column(db.String(300), nullable=True)
    transaction_type = db.Column(db.String(20), default='expense')
    original_amount = db.Column(financial_float, nullable=True)
    original_currency = db.Column(db.String(10), nullable=True)
    reporting_rate = db.Column(db.Numeric(24,10), nullable=True)
    wallet_exchange_rate = db.Column(db.Numeric(24,10), nullable=True)
    rate_date = db.Column(financial_datetime, nullable=True)
    rate_source = db.Column(db.String(30), nullable=True)
    project_type = db.Column(db.String(50), nullable=True)
    # Optional traceability link when this transaction belongs to a specific project.
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=True)
    # Creditor-originated receipts and payments are ordinary transactions too.
    # Keep an explicit link so changing either record cannot leave the other stale.
    creditor_id = db.Column(db.Integer, db.ForeignKey('creditor.id'), nullable=True)

    user = db.relationship('User', backref=db.backref('_user_expenses', cascade='all, delete-orphan'), lazy=True)
    project = db.relationship('Project', backref=db.backref('linked_expenses', lazy=True))

    @property
    def capital_role_label(self):
        return {'initial': 'Initial capital', 'top_up': 'Owner top-up', 'reinvest': 'Reinvested profit', 'mixed': 'Split funding'}.get(self.capital_role)

    def capital_amount_for(self, role):
        from .finance import reporting_amount
        if self.capital_role == role:
            return reporting_amount(self)
        if self.capital_role != 'mixed' or role not in ('top_up', 'reused', 'reinvest'):
            return 0
        total = reporting_amount(self)
        owner = round(total * float(self.capital_top_up_amount) / self.amount, 2)
        principal = round(total * float(self.capital_top_up_amount + (self.capital_reused_amount or 0)) / self.amount, 2)
        if role == 'top_up':
            return owner
        if role == 'reused':
            return round(principal - owner, 2)
        return round(total - principal, 2)

    def __repr__(self):
        return f'<Expense {self.amount} - {self.description}>'

class Budget(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    period = db.Column(db.String(20), default='monthly')  # weekly, monthly, yearly
    start_date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    end_date = db.Column(financial_datetime, nullable=True)
    notify_at_75 = db.Column(db.Boolean, default=True)
    notify_at_90 = db.Column(db.Boolean, default=True)
    notify_at_100 = db.Column(db.Boolean, default=True)
    is_active = db.Column(db.Boolean, default=True)

    user = db.relationship('User', backref=db.backref('_user_budgets', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Budget {self.category.name} - {self.amount}>'

    @property
    def spent(self):
        from .finance import summarize
        from dateutil.relativedelta import relativedelta
        now=datetime.utcnow()
        if self.period=='monthly':
            start=datetime(now.year,now.month,1)
            end=start+relativedelta(months=1)
        elif self.period=='weekly':
            start=(now-relativedelta(days=now.weekday())).replace(hour=0,minute=0,second=0,microsecond=0)
            end=start+relativedelta(weeks=1)
        elif self.period=='yearly':
            start=datetime(now.year,1,1)
            end=start+relativedelta(years=1)
        else:
            start=self.start_date
            end=self.end_date
        # Calendar-period limits recur until deactivated. Older forms populated
        # end_date with the first cycle's end; it is not a recurring expiry.
        if self.period in ('weekly','monthly','yearly'):
            if self.start_date and self.start_date>=end:
                return 0.
        else:
            start=max(start,self.start_date) if self.start_date else start
            end=min(end,self.end_date) if end and self.end_date else (end or self.end_date)
        result=summarize(self.user_id,'personal',start,end)
        return sum(result.converted_amounts[t.id] for t in result.expense_transactions if t.category_id==self.category_id)

class RecurringTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    description = db.Column(db.String(200), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=False)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    transaction_type = db.Column(db.String(20), default='expense')
    frequency = db.Column(db.String(20), nullable=False)  # daily, weekly, monthly, yearly
    start_date = db.Column(financial_datetime, nullable=False)
    end_date = db.Column(financial_datetime, nullable=True)
    last_created = db.Column(financial_datetime, nullable=True)
    next_due = db.Column(financial_datetime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    notes = db.Column(db.Text, nullable=True)
    
    # Relationships
    category = db.relationship('Category', backref='recurring_transactions', lazy=True)
    wallet = db.relationship('Wallet', backref='recurring_transactions', lazy=True)

    user = db.relationship('User', backref=db.backref('_user_recurringtransactions', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<RecurringTransaction {self.description} - {self.frequency}>'

class ExchangeRate(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    from_currency = db.Column(db.String(10), nullable=False)
    to_currency = db.Column(db.String(10), nullable=False)
    rate = db.Column(db.Float, nullable=False)
    date = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<ExchangeRate {self.from_currency}/{self.to_currency} = {self.rate}>'


class ProjectCategory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    # Relationships
    expenses = db.relationship('ProjectCategoryExpense', backref='category', lazy=True, cascade='all, delete-orphan')
    user = db.relationship('User', backref=db.backref('project_categories', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ProjectCategory {self.name}>'

    @property
    def total_paid_income(self):
        return sum(self._realized_cash(p)[0] for p in self.projects)

    @property
    def total_paid_expense(self):
        return sum(self._realized_cash(p)[1] for p in self.projects)

    def _realized_cash(self,project):
        from .finance import summarize
        result=summarize(self.user_id,'projects',project_id=project.id)
        if result.income_transactions or result.expense_transactions:
            return result.income,result.expenses
        return project.paid_income,project.paid_expense

    @property
    def total_operational_expense(self):
        return sum(e.amount for e in self.expenses)

    @property
    def total_cost(self):
        return sum(p.total_cost for p in self.projects)

    @property
    def total_income(self):
        return sum(p.total_income for p in self.projects)

    @property
    def current_profit(self):
        """Current Profit = Paid Project Income - (Paid Project Item Expenses + Category Operational Expenses)"""
        return self.total_paid_income - (self.total_paid_expense + self.total_operational_expense)

    @property
    def projected_profit(self):
        return self.total_income - (self.total_cost + self.total_operational_expense)


class ProjectCategoryExpense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('project_category.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False, default=0.0)
    expense_name = db.Column(db.String(200), nullable=False)
    notes = db.Column(db.Text, nullable=True)
    date = db.Column(financial_datetime, default=datetime.utcnow)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    # Relationships
    wallet = db.relationship('Wallet', lazy=True)
    user = db.relationship('User', lazy=True)

    def __repr__(self):
        return f'<ProjectCategoryExpense {self.expense_name} - {self.amount}>'


DEFAULT_PROJECT_CATEGORIES = ['Coconut', 'Electric Lunch Box', 'Cloth']


def get_or_seed_project_categories(user_id):
    """Ensure user has default project categories and return all categories for user."""
    categories = ProjectCategory.query.filter_by(user_id=user_id).order_by(ProjectCategory.name.asc()).all()
    if not categories:
        for cat_name in DEFAULT_PROJECT_CATEGORIES:
            cat = ProjectCategory(user_id=user_id, name=cat_name)
            db.session.add(cat)
        db.session.commit()
        categories = ProjectCategory.query.filter_by(user_id=user_id).order_by(ProjectCategory.name.asc()).all()
    return categories


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('project_category.id'), nullable=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)  # Optional description
    funding_source = db.Column(db.String(100), nullable=False)  # Predefined or custom
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=True)  # If funded from wallet
    custom_funding_source = db.Column(db.String(200), nullable=True)  # Custom funding source
    created_date = db.Column(financial_datetime, default=datetime.utcnow)
    is_completed = db.Column(db.Boolean, default=False)
    
    # Relationships
    category = db.relationship('ProjectCategory', backref=db.backref('projects', lazy=True), lazy=True)
    items = db.relationship('ProjectItem', backref='project', lazy=True, cascade='all, delete-orphan')
    wallet = db.relationship('Wallet', backref='projects', lazy=True)
    
    user = db.relationship('User', backref=db.backref('_user_projects', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Project {self.name}>'
    
    @property
    def direct_cost(self):
        """Projected costs directly attributable to delivering this project."""
        return sum(item.cost for item in self.items if getattr(item, 'item_type', 'expense') == 'expense')

    @property
    def overhead_cost(self):
        """Projected indirect or operating costs allocated to this project."""
        return sum(item.cost for item in self.items if getattr(item, 'item_type', 'expense') == 'overhead')

    @property
    def total_cost(self):
        """Total projected outlay, including direct costs and allocated overhead."""
        return self.direct_cost + self.overhead_cost

    @property
    def total_income(self):
        """Total Projected Income"""
        return sum(item.cost for item in self.items if getattr(item, 'item_type', 'expense') == 'income')

    @property
    def gross_profit(self):
        """Expected profit before allocated overhead."""
        return self.total_income - self.direct_cost

    @property
    def net_profit(self):
        """Expected profit after direct costs and allocated overhead."""
        return self.gross_profit - self.overhead_cost

    @property
    def projected_profit(self):
        """Backward-compatible name for expected net profit."""
        return self.net_profit

    @property
    def paid_direct_cost(self):
        """Direct project costs paid to date."""
        return sum(item.total_paid for item in self.items if getattr(item, 'item_type', 'expense') == 'expense')

    @property
    def paid_overhead(self):
        """Allocated overhead paid to date."""
        return sum(item.total_paid for item in self.items if getattr(item, 'item_type', 'expense') == 'overhead')

    @property
    def paid_expense(self):
        """Total project outlay paid to date, including allocated overhead."""
        return self.paid_direct_cost + self.paid_overhead

    @property
    def paid_income(self):
        """Total Received Income"""
        return sum(item.total_paid for item in self.items if getattr(item, 'item_type', 'expense') == 'income')

    @property
    def current_gross_profit(self):
        """Realized profit before overhead, based on payments received and paid."""
        return self.paid_income - self.paid_direct_cost

    @property
    def current_net_profit(self):
        """Realized profit after direct costs and allocated overhead."""
        return self.current_gross_profit - self.paid_overhead

    @property
    def current_profit(self):
        """Backward-compatible name for realized net profit."""
        return self.current_net_profit

    def _classified_spending(self, roles):
        return sum(row.capital_amount_for(role) for row in self.linked_expenses
                   if row.transaction_type == 'expense' for role in roles)

    @property
    def total_capital_allocated(self):
        return self.capital_from_contributions + self.capital_from_retained

    @property
    def capital_from_contributions(self):
        return sum(allocation.amount for allocation in self.capital_allocations if allocation.funding_source == 'capital') + self._classified_spending(('initial', 'top_up', 'reused'))

    @property
    def capital_from_retained(self):
        return sum(allocation.amount for allocation in self.capital_allocations if allocation.funding_source == 'retained') + self._classified_spending(('reinvest',))

    @property
    def capital_utilization(self):
        return round(self.paid_expense / self.total_capital_allocated * 100, 1) if self.total_capital_allocated else 0

class ProjectItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=False)
    item_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    cost = db.Column(financial_float, nullable=False, default=0.0)
    item_type = db.Column(db.String(20), default='expense')  # 'expense', 'income', or 'overhead'
    is_completed = db.Column(db.Boolean, default=False)
    created_date = db.Column(financial_datetime, default=datetime.utcnow)
    
    # Relationship for payments
    payments = db.relationship('ProjectItemPayment', backref='project_item', lazy=True, cascade='all, delete-orphan')
    
    def __repr__(self):
        return f'<ProjectItem {self.item_name} - {self.cost}>'
    
    @property
    def total_paid(self):
        """Calculate total amount paid for this item"""
        return sum(payment.amount for payment in self.payments if payment.is_paid)

    @property
    def sorted_payments(self):
        """Return payments newest-first without failing on missing payment dates."""
        return sorted(
            self.payments,
            key=lambda payment: (
                payment.payment_date is not None,
                payment.payment_date or payment.created_date or datetime.min,
            ),
            reverse=True,
        )

class ProjectItemPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    project_item_id = db.Column(db.Integer, db.ForeignKey('project_item.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    description = db.Column(db.String(200), nullable=True)
    is_paid = db.Column(db.Boolean, default=False)
    payment_date = db.Column(financial_datetime, nullable=True)
    created_date = db.Column(financial_datetime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<ProjectItemPayment {self.amount} - {self.description}>'

# ===== EQUITY CAPITAL TRACKING =====
class EquityCapital(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('project_category.id'), nullable=False, unique=True)
    initial_capital = db.Column(financial_float, default=0.0)
    initial_capital_date = db.Column(financial_datetime, nullable=True)
    business_name = db.Column(db.String(200), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    updated_at = db.Column(financial_datetime, default=datetime.utcnow, onupdate=datetime.utcnow)
    category = db.relationship('ProjectCategory', backref=db.backref('equity_capital', uselist=False), lazy=True)
    transactions = db.relationship('EquityTransaction', backref='equity_capital', lazy=True, cascade='all, delete-orphan', order_by='EquityTransaction.date.desc()')
    allocations = db.relationship('CapitalAllocation', backref='equity_capital', lazy=True, cascade='all, delete-orphan', order_by='CapitalAllocation.date.desc()')
    user = db.relationship('User', backref=db.backref('_user_equity_capitals', cascade='all, delete-orphan'), lazy=True)

    def recorded_amount(self, role, expenses_only=False):
        return sum(row.capital_amount_for(role) for row in self.recorded_contributions
                   if not expenses_only or row.transaction_type == 'expense')

    @property
    def total_initial_capital(self):
        return (self.initial_capital or 0) + self.recorded_amount('initial')

    @property
    def total_additional_injections(self): return self.recorded_amount('top_up') + sum(t.amount for t in self.transactions if t.transaction_type == 'injection')
    @property
    def total_partner_contributions(self): return sum(t.amount for t in self.transactions if t.transaction_type == 'partner_contribution')
    @property
    def total_drawings(self): return sum(t.amount for t in self.transactions if t.transaction_type == 'drawing')
    @property
    def total_distributions(self): return sum(t.amount for t in self.transactions if t.transaction_type == 'distribution')
    @property
    def contributed_capital(self): return self.total_initial_capital + self.total_additional_injections + self.total_partner_contributions - self.total_drawings
    @property
    def retained_earnings(self): return (self.category.current_profit if self.category else 0.0)-self.total_distributions
    @property
    def total_allocated_to_projects(self):
        from .finance import reporting_amount
        return (sum(a.amount for a in self.allocations if a.project_id is not None)
                + sum(reporting_amount(row) for row in self.recorded_contributions
                      if row.transaction_type == 'expense' and row.project_id is not None))
    @property
    def total_reinvestment_earmarks(self): return sum(a.amount for a in self.allocations if a.allocation_type == 'reinvestment')
    @property
    def total_allocated(self): return self.allocated_from_contributions + self.allocated_from_retained_earnings + self.recorded_amount('reused')
    @property
    def allocated_from_contributions(self):
        return (sum(a.amount for a in self.allocations if a.funding_source == 'capital')
                + self.recorded_amount('initial', expenses_only=True) + self.recorded_amount('top_up', expenses_only=True))
    @property
    def allocated_from_retained_earnings(self): return self.recorded_amount('reinvest') + sum(a.amount for a in self.allocations if a.funding_source == 'retained')
    @property
    def available_contributed_capital(self): return self.contributed_capital - self.allocated_from_contributions
    @property
    def available_retained_earnings(self): return self.retained_earnings - self.allocated_from_retained_earnings
    @property
    def unallocated_capital(self): return self.available_contributed_capital + self.available_retained_earnings
    @property
    def total_equity(self): return self.contributed_capital + self.retained_earnings


class EquityTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    equity_capital_id = db.Column(db.Integer, db.ForeignKey('equity_capital.id'), nullable=False)
    transaction_type = db.Column(db.String(30), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    description = db.Column(db.String(300), nullable=True)
    partner_name = db.Column(db.String(150), nullable=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    # Historical contribution records may document capital whose cash movement
    # is already present in the transaction history.
    affects_wallet = db.Column(db.Boolean, nullable=False, default=True)
    journal_entry_id = db.Column(db.Integer, db.ForeignKey('journal_entry.id'), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    wallet = db.relationship('Wallet', lazy=True)
    journal_entry = db.relationship('JournalEntry', lazy=True)
    user = db.relationship('User', backref=db.backref('_user_equity_transactions', cascade='all, delete-orphan'), lazy=True)
    @property
    def is_inflow(self): return self.transaction_type in ('injection', 'partner_contribution')


class CapitalAllocation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    equity_capital_id = db.Column(db.Integer, db.ForeignKey('equity_capital.id'), nullable=False)
    allocation_type = db.Column(db.String(30), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    description = db.Column(db.String(300), nullable=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'), nullable=True)
    expense_id = db.Column(db.Integer, db.ForeignKey('expense.id'), nullable=True, unique=True)
    equity_transaction_id = db.Column(db.Integer, db.ForeignKey('equity_transaction.id'), nullable=True)
    funding_source = db.Column(db.String(30), nullable=False, default='capital')
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    project = db.relationship('Project', backref=db.backref('capital_allocations', lazy=True))
    expense = db.relationship('Expense', backref=db.backref('capital_allocation', uselist=False))
    equity_transaction = db.relationship('EquityTransaction', backref=db.backref('capital_allocations', lazy=True))
    user = db.relationship('User', backref=db.backref('_user_capital_allocations', cascade='all, delete-orphan'), lazy=True)


class FinancialSummary(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=True)  # 1-12, or None for yearly summary
    total_income = db.Column(financial_float, default=0.0)
    total_expense = db.Column(financial_float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_financialsummaries', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        period = f"{self.year}-{self.month}" if self.month else str(self.year)
        return f'<FinancialSummary {period}: +{self.total_income} / -{self.total_expense}>'

class WishlistItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'), nullable=True)
    priority = db.Column(db.String(20), default='Medium') # Low, Medium, High
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    
    # Relationship
    category = db.relationship('Category', backref='wishlist_items')

    user = db.relationship('User', backref=db.backref('_user_wishlistitems', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<WishlistItem {self.name}: {self.amount}>'

class Creditor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    amount = db.Column(financial_float, nullable=False, default=0.0)
    currency = db.Column(db.String(10), default='GHS')
    description = db.Column(db.String(200), nullable=True)
    debt_type = db.Column(db.String(50), default='Personal Loan')
    interest_rate = db.Column(financial_float, default=0.0)
    original_amount = db.Column(financial_float, nullable=True)
    due_date = db.Column(financial_datetime, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='active')
    payment_frequency = db.Column(db.String(20), nullable=True)
    minimum_payment = db.Column(financial_float, default=0.0)
    contact_info = db.Column(db.String(200), nullable=True)
    priority = db.Column(db.Integer, default=3)
    notes = db.Column(db.Text, nullable=True)
    updated_at = db.Column(financial_datetime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_creditors', cascade='all, delete-orphan'), lazy=True)

    @property
    def computed_status(self):
        if self.amount <= 0:
            return 'paid_off'
        if self.due_date and self.due_date < datetime.utcnow():
            return 'overdue'
        return self.status or 'active'

    @property
    def progress_percent(self):
        if not self.original_amount or self.original_amount <= 0:
            return 0
        paid = self.original_amount - self.amount
        return min(round((paid / self.original_amount) * 100, 1), 100)

    @property
    def days_until_due(self):
        if not self.due_date:
            return None
        return (self.due_date - datetime.utcnow()).days

    def __repr__(self):
        return f'<Creditor {self.name}: {self.amount}>'

class Debtor(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    amount = db.Column(financial_float, nullable=False, default=0.0)
    currency = db.Column(db.String(10), default='GHS')
    description = db.Column(db.String(200), nullable=True)
    debt_type = db.Column(db.String(50), default='Money Lent')
    interest_rate = db.Column(financial_float, default=0.0)
    original_amount = db.Column(financial_float, nullable=True)
    due_date = db.Column(financial_datetime, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='active')
    payment_frequency = db.Column(db.String(20), nullable=True)
    minimum_payment = db.Column(financial_float, default=0.0)
    contact_info = db.Column(db.String(200), nullable=True)
    priority = db.Column(db.Integer, default=3)
    notes = db.Column(db.Text, nullable=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=True)
    updated_at = db.Column(financial_datetime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_debtors', cascade='all, delete-orphan'), lazy=True)
    wallet = db.relationship('Wallet', backref='debtors', lazy=True)

    @property
    def computed_status(self):
        if self.status == 'bad_debt':
            return 'bad_debt'
        if self.amount <= 0:
            return 'paid_off'
        if self.due_date and self.due_date < datetime.utcnow():
            return 'overdue'
        return self.status or 'active'

    @property
    def progress_percent(self):
        if not self.original_amount or self.original_amount <= 0:
            return 0
        collected = self.original_amount - self.amount
        return min(round((collected / self.original_amount) * 100, 1), 100)

    @property
    def days_until_due(self):
        if not self.due_date:
            return None
        return (self.due_date - datetime.utcnow()).days

    def __repr__(self):
        return f'<Debtor {self.name}: {self.amount}>'


# ===== PHASE 2: Financial Goals =====
class Goal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    target_amount = db.Column(financial_float, nullable=False)
    current_amount = db.Column(financial_float, default=0.0)
    deadline = db.Column(financial_datetime, nullable=True)
    goal_type = db.Column(db.String(50), default='Custom')
    icon = db.Column(db.String(10), default='🎯')
    color = db.Column(db.String(20), default='#6366f1')
    priority = db.Column(db.Integer, default=3)
    notes = db.Column(db.Text, nullable=True)
    is_completed = db.Column(db.Boolean, default=False)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    @property
    def progress(self):
        if self.target_amount <= 0:
            return 100
        return min(round((self.current_amount / self.target_amount) * 100, 1), 100)

    user = db.relationship('User', backref=db.backref('_user_goals', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Goal {self.name}: {self.current_amount}/{self.target_amount}>'


class GoalTask(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    goal_id = db.Column(db.Integer, db.ForeignKey('goal.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    due_date = db.Column(financial_datetime, nullable=True)
    priority = db.Column(db.Integer, default=3)
    is_completed = db.Column(db.Boolean, default=False)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    
    goal = db.relationship('Goal', backref=db.backref('tasks', lazy=True, cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<GoalTask {self.title}>'


class GoalMilestone(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    goal_id = db.Column(db.Integer, db.ForeignKey('goal.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    target_amount = db.Column(financial_float, nullable=False)
    is_completed = db.Column(db.Boolean, default=False)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    
    goal = db.relationship('Goal', backref=db.backref('milestones', lazy=True, cascade='all, delete-orphan'))

    def __repr__(self):
        return f'<GoalMilestone {self.title}>'


# ===== PHASE 3: Investments & Net Worth =====
class Investment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    investment_type = db.Column(db.String(50), nullable=False)  # Stocks, Bonds, Mutual Fund, ETF, Real Estate, Crypto, Fixed Deposit, Treasury Bill
    amount_invested = db.Column(financial_float, nullable=False, default=0.0)
    current_value = db.Column(financial_float, nullable=False, default=0.0)
    purchase_date = db.Column(financial_datetime, nullable=True)
    platform = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    dividends = db.relationship('Dividend', backref='investment', lazy=True, cascade='all, delete-orphan')

    @property
    def roi(self):
        if self.amount_invested <= 0:
            return 0
        return round(((self.current_value - self.amount_invested) / self.amount_invested) * 100, 2)

    user = db.relationship('User', backref=db.backref('_user_investments', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Investment {self.name}: {self.current_value}>'


class Dividend(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    investment_id = db.Column(db.Integer, db.ForeignKey('investment.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    date = db.Column(financial_datetime, nullable=False)
    notes = db.Column(db.String(200), nullable=True)

    def __repr__(self):
        return f'<Dividend {self.amount}>'


class InsurancePolicy(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    provider = db.Column(db.String(150), nullable=False)
    policy_number = db.Column(db.String(100), nullable=True)
    policy_type = db.Column(db.String(50), nullable=False)  # Life, Health, Auto, Home, Other
    premium = db.Column(financial_float, nullable=False, default=0.0)
    coverage = db.Column(financial_float, nullable=True)
    start_date = db.Column(financial_datetime, nullable=True)
    end_date = db.Column(financial_datetime, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_insurancepolicies', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<InsurancePolicy {self.provider}: {self.policy_type}>'


class PensionScheme(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    scheme_type = db.Column(db.String(50), nullable=False)  # SSNIT, Tier2, Tier3, Private, Employer
    contributions = db.Column(financial_float, default=0.0)
    employer_match = db.Column(financial_float, default=0.0)
    balance = db.Column(financial_float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_pensionschemes', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<PensionScheme {self.name}: {self.balance}>'


class SSNITContribution(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    amount = db.Column(financial_float, nullable=False)
    employer = db.Column(db.String(150), nullable=True)
    employee_number = db.Column(db.String(50), nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_ssnitcontributions', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<SSNITContribution {self.year}-{self.month}: {self.amount}>'


class NetWorthSnapshot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    total_assets = db.Column(financial_float, default=0.0)
    total_liabilities = db.Column(financial_float, default=0.0)
    net_worth = db.Column(financial_float, default=0.0)
    breakdown_json = db.Column(db.Text, nullable=True)  # JSON string of detailed breakdown

    user = db.relationship('User', backref=db.backref('_user_networthsnapshots', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<NetWorthSnapshot {self.date}: {self.net_worth}>'


class FixedAsset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    asset_category = db.Column(db.String(50), nullable=False)  # Land, Buildings, Vehicles, Equipment
    purchase_date = db.Column(financial_datetime, nullable=True)
    purchase_price = db.Column(financial_float, nullable=False, default=0.0)
    current_value = db.Column(financial_float, nullable=False, default=0.0)
    location = db.Column(db.String(200), nullable=True)
    condition = db.Column(db.String(50), default='Good')  # Excellent, Good, Fair, Poor
    depreciation_rate = db.Column(financial_float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_fixedassets', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<FixedAsset {self.name}: {self.current_value}>'


# ===== PHASE 4: Cash Flow & Budget Planning =====
class CashFlowProjection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    projected_income = db.Column(financial_float, default=0.0)
    projected_expenses = db.Column(financial_float, default=0.0)
    actual_income = db.Column(financial_float, default=0.0)
    actual_expenses = db.Column(financial_float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_cashflowprojections', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<CashFlowProjection {self.year}-{self.month}>'


class CashFlowAlert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    alert_type = db.Column(db.String(50), nullable=False)  # negative_cashflow, spending_spike, low_balance
    threshold = db.Column(financial_float, nullable=True)
    message = db.Column(db.String(300), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_cashflowalerts', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<CashFlowAlert {self.alert_type}>'


class BudgetPeriod(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    start_date = db.Column(financial_datetime, nullable=False)
    end_date = db.Column(financial_datetime, nullable=False)
    total_budget = db.Column(financial_float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_budgetperiods', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<BudgetPeriod {self.name}>'


# ===== PHASE 5: Calendar =====
class CalendarEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    event_type = db.Column(db.String(50), default='Custom')  # Bill Due, Income Expected, Goal Deadline, Budget Review, Custom
    event_date = db.Column(financial_datetime, nullable=False)
    amount = db.Column(financial_float, nullable=True)
    reminder_date = db.Column(financial_datetime, nullable=True)
    reminder_enabled = db.Column(db.Boolean, default=False)
    is_recurring = db.Column(db.Boolean, default=False)
    color = db.Column(db.String(20), default='#6366f1')
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_calendarevents', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<CalendarEvent {self.title}: {self.event_date}>'


# ===== PHASE 6: Automation =====
class AutomationRule(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    trigger_type = db.Column(db.String(50), nullable=False)  # transaction_created, budget_exceeded, goal_progress, recurring_processed
    condition = db.Column(db.Text, nullable=True)  # JSON conditions
    action_type = db.Column(db.String(50), nullable=False)  # send_notification, add_tags, auto_categorize, call_webhook
    action_params = db.Column(db.Text, nullable=True)  # JSON params
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_automationrules', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<AutomationRule {self.name}>'


class WebhookEndpoint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    url = db.Column(db.String(500), nullable=False)
    events = db.Column(db.String(500), nullable=True)  # Comma-separated event types
    secret = db.Column(db.String(200), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_webhookendpoints', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<WebhookEndpoint {self.name}>'


# ===== PHASE 7: Banking & Accounting =====
class BankReconciliation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    statement_balance = db.Column(financial_float, nullable=False)
    reconciled_balance = db.Column(financial_float, nullable=True)
    date = db.Column(financial_datetime, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, reconciled, discrepancy
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    wallet = db.relationship('Wallet', backref='reconciliations', lazy=True)

    user = db.relationship('User', backref=db.backref('_user_bankreconciliations', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<BankReconciliation {self.date}: {self.status}>'


class ImportHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    filename = db.Column(db.String(200), nullable=False)
    date = db.Column(financial_datetime, default=datetime.utcnow)
    records_imported = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), default='completed')  # completed, failed, partial
    notes = db.Column(db.Text, nullable=True)

    user = db.relationship('User', backref=db.backref('_user_importhistories', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ImportHistory {self.filename}: {self.records_imported}>'


class ChartOfAccount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    code = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    account_type = db.Column(db.String(50), nullable=False)  # Asset, Liability, Equity, Revenue, Expense
    parent_id = db.Column(db.Integer, db.ForeignKey('chart_of_account.id'), nullable=True)
    balance = db.Column(financial_float, default=0.0)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    children = db.relationship('ChartOfAccount', backref=db.backref('parent', remote_side='ChartOfAccount.id'), lazy=True)

    user = db.relationship('User', backref=db.backref('_user_chartofaccounts', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ChartOfAccount {self.code}: {self.name}>'


class JournalEntry(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    description = db.Column(db.String(300), nullable=False)
    debit_account_id = db.Column(db.Integer, db.ForeignKey('chart_of_account.id'), nullable=False)
    credit_account_id = db.Column(db.Integer, db.ForeignKey('chart_of_account.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    reference = db.Column(db.String(100), nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    debit_account = db.relationship('ChartOfAccount', foreign_keys=[debit_account_id], backref='debit_entries')
    credit_account = db.relationship('ChartOfAccount', foreign_keys=[credit_account_id], backref='credit_entries')

    user = db.relationship('User', backref=db.backref('_user_journalentries', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<JournalEntry {self.date}: {self.amount}>'


# ===== PHASE 8: Commitments & Debts =====
class Commitment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    commitment_category = db.Column(db.String(50), nullable=False)  # Church Levy, Church Group, Ceremony, Donation, Dues, Family Support, Harvest, Custom
    amount = db.Column(financial_float, nullable=False, default=0.0)
    frequency = db.Column(db.String(20), default='one_time')  # one_time, weekly, monthly, yearly
    due_date = db.Column(financial_datetime, nullable=True)
    status = db.Column(db.String(20), default='pending')  # pending, paid, overdue
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_commitments', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Commitment {self.name}: {self.amount}>'


class DebtPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    creditor_id = db.Column(db.Integer, db.ForeignKey('creditor.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    notes = db.Column(db.String(200), nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    expense_id = db.Column(db.Integer, db.ForeignKey('expense.id'), nullable=True, unique=True)
    creditor = db.relationship('Creditor', backref=db.backref('payments', cascade='all, delete-orphan'), lazy=True)
    expense = db.relationship('Expense', backref=db.backref('debt_payment', uselist=False), lazy=True)

    def __repr__(self):
        return f'<DebtPayment {self.amount}>'


class DebtorPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    debtor_id = db.Column(db.Integer, db.ForeignKey('debtor.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    date = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    notes = db.Column(db.String(200), nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    debtor = db.relationship('Debtor', backref=db.backref('payments', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<DebtorPayment {self.amount}>'


# ===== PHASE 9: Notifications =====
class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(50), default='info')  # info, budget_alert, goal_milestone, bill_reminder, spending_alert
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_notifications', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<Notification {self.title}>'


class NotificationPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    notification_type = db.Column(db.String(50), nullable=False)
    enabled = db.Column(db.Boolean, default=True)

    user = db.relationship('User', backref=db.backref('_user_notificationpreferences', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<NotificationPreference {self.notification_type}: {self.enabled}>'


# ===== PHASE 1.2: Security =====
class SecurityEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    event_type = db.Column(db.String(50), nullable=False)  # login, logout, password_change, failed_login, data_export
    ip_address = db.Column(db.String(50), nullable=True)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_securityevents', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<SecurityEvent {self.event_type}: {self.created_at}>'


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    action = db.Column(db.String(100), nullable=False)
    table_name = db.Column(db.String(50), nullable=True)
    record_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_auditlogs', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<AuditLog {self.action}: {self.table_name}>'


class FinancialPeriod(db.Model):
    __table_args__ = (db.UniqueConstraint('user_id', 'year', 'month', name='uq_financial_period_owner_month'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='open')
    closed_at = db.Column(financial_datetime)
    reason = db.Column(db.Text)


class MoneyBucket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    wallet_id = db.Column(db.Integer, db.ForeignKey('wallet.id'), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    name = db.Column(db.String(150), nullable=False)
    purpose = db.Column(db.String(30), nullable=False, default='custom')
    target_amount = db.Column(db.Numeric(20, 2), nullable=False, default=0)
    allocated_amount = db.Column(db.Numeric(20, 2), nullable=False, default=0)
    due_date = db.Column(db.Date)
    contribution_frequency = db.Column(db.String(20), nullable=False, default='monthly')
    archived = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    wallet = db.relationship('Wallet')
    project = db.relationship('Project')


class BucketMovement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    bucket_id = db.Column(db.Integer, db.ForeignKey('money_bucket.id'), nullable=False)
    amount = db.Column(db.Numeric(20, 2), nullable=False)
    reason = db.Column(db.String(300), nullable=False)
    created_at = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    bucket = db.relationship('MoneyBucket', backref='movements')


class PlanningPreference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    eligible_wallet_ids = db.Column(db.JSON, nullable=False, default=list)
    essential_category_ids = db.Column(db.JSON, nullable=False, default=list)
    emergency_target_months = db.Column(db.Integer, nullable=False, default=6)


class TradeDocument(db.Model):
    __table_args__ = (db.UniqueConstraint('user_id', 'number', name='uq_trade_document_owner_number'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    category_id = db.Column(db.Integer, db.ForeignKey('category.id'))
    kind = db.Column(db.String(20), nullable=False)  # invoice or bill
    number = db.Column(db.String(50), nullable=False)
    counterparty = db.Column(db.String(200), nullable=False)
    currency = db.Column(db.String(10), nullable=False, default='GHS')
    reporting_rate = db.Column(db.Numeric(24, 10), nullable=False, default=1)
    issue_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='issued')
    notes = db.Column(db.Text)
    attachment_path = db.Column(db.String(255))
    attachment_name = db.Column(db.String(150))
    attachment_sha256 = db.Column(db.String(64))
    created_at = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    project = db.relationship('Project')
    category = db.relationship('Category')
    lines = db.relationship('TradeLine', backref='document', cascade='all, delete-orphan')
    payments = db.relationship('TradePayment', backref='document')

    @property
    def total(self):
        from decimal import Decimal, ROUND_HALF_UP
        return sum((line.total for line in self.lines), Decimal(0)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)

    @property
    def paid(self):
        from decimal import Decimal
        return sum((payment.amount for payment in self.payments), Decimal(0))

    @property
    def outstanding(self):
        return self.total - self.paid


class TradeLine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey('trade_document.id'), nullable=False)
    description = db.Column(db.String(300), nullable=False)
    quantity = db.Column(db.Numeric(16,4), nullable=False)
    unit_price = db.Column(db.Numeric(20,2), nullable=False)

    @property
    def total(self):
        from decimal import Decimal,ROUND_HALF_UP
        return (self.quantity*self.unit_price).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)


class TradePayment(db.Model):
    __table_args__ = (db.UniqueConstraint('user_id','idempotency_key',name='uq_trade_payment_idempotency'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey('trade_document.id'), nullable=False)
    expense_id = db.Column(db.Integer, db.ForeignKey('expense.id'), nullable=False, unique=True)
    amount = db.Column(db.Numeric(20,2), nullable=False)  # document currency
    date = db.Column(db.Date, nullable=False)
    idempotency_key = db.Column(db.String(64), nullable=False)
    expense = db.relationship('Expense', backref=db.backref('trade_payment',uselist=False))


class StatementImport(db.Model):
    __table_args__=(db.UniqueConstraint('user_id','wallet_id','file_hash',name='uq_statement_file'),)
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    wallet_id=db.Column(db.Integer,db.ForeignKey('wallet.id'),nullable=False)
    filename=db.Column(db.String(200),nullable=False)
    file_hash=db.Column(db.String(64),nullable=False)
    opening_balance=db.Column(db.Numeric(20,2),nullable=False)
    closing_balance=db.Column(db.Numeric(20,2),nullable=False)
    start_date=db.Column(db.Date,nullable=False)
    end_date=db.Column(db.Date,nullable=False)
    status=db.Column(db.String(20),nullable=False,default='review')
    created_at=db.Column(financial_datetime,nullable=False,default=datetime.utcnow)
    wallet=db.relationship('Wallet')
    lines=db.relationship('StatementLine',backref='statement',cascade='all,delete-orphan')


class StatementLine(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    statement_id=db.Column(db.Integer,db.ForeignKey('statement_import.id'),nullable=False)
    date=db.Column(db.Date,nullable=False)
    description=db.Column(db.String(300),nullable=False)
    amount=db.Column(db.Numeric(20,2),nullable=False)
    status=db.Column(db.String(20),nullable=False,default='unmatched')
    matches=db.relationship('StatementMatch',backref='line',cascade='all,delete-orphan')


class StatementMatch(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    line_id=db.Column(db.Integer,db.ForeignKey('statement_line.id'),nullable=False)
    expense_id=db.Column(db.Integer,db.ForeignKey('expense.id'),nullable=False,unique=True)
    expense=db.relationship('Expense',backref=db.backref('statement_match',uselist=False))


class FinancialFindingState(db.Model):
    __table_args__=(db.UniqueConstraint('user_id','finding_key',name='uq_financial_finding_state'),)
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    finding_key=db.Column(db.String(150),nullable=False)
    status=db.Column(db.String(20),nullable=False)
    reason=db.Column(db.String(500),nullable=False)
    updated_at=db.Column(financial_datetime,nullable=False,default=datetime.utcnow,onupdate=datetime.utcnow)


class SavedFinancialReport(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    name=db.Column(db.String(150),nullable=False)
    filters=db.Column(db.JSON,nullable=False)
    created_at=db.Column(financial_datetime,nullable=False,default=datetime.utcnow)


class ProjectBudgetLine(db.Model):
    __table_args__=(db.UniqueConstraint('project_id','category_id',name='uq_project_budget_category'),)
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    project_id=db.Column(db.Integer,db.ForeignKey('project.id'),nullable=False)
    category_id=db.Column(db.Integer,db.ForeignKey('category.id'),nullable=False)
    amount=db.Column(db.Numeric(20,2),nullable=False)
    warning_percent=db.Column(db.Integer,nullable=False,default=90)
    is_overhead=db.Column(db.Boolean,nullable=False,default=False)
    project=db.relationship('Project')
    category=db.relationship('Category')


class WalletValuation(db.Model):
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    wallet_id=db.Column(db.Integer,db.ForeignKey('wallet.id'),nullable=False)
    recorded_at=db.Column(financial_datetime,nullable=False,default=datetime.utcnow)
    units=db.Column(db.Numeric(20,2),nullable=False)
    currency=db.Column(db.String(10),nullable=False)
    rate=db.Column(db.Numeric(24,10),nullable=False)
    rate_date=db.Column(financial_datetime,nullable=False)
    reporting_value=db.Column(db.Numeric(24,2),nullable=False)
    wallet=db.relationship('Wallet')


class ProjectFundingFlow(db.Model):
    __table_args__=(db.UniqueConstraint('user_id','reference_key',name='uq_project_funding_reference'),)
    id=db.Column(db.Integer,primary_key=True)
    user_id=db.Column(db.Integer,db.ForeignKey('user.id'),nullable=False,index=True)
    project_id=db.Column(db.Integer,db.ForeignKey('project.id'),nullable=False)
    wallet_id=db.Column(db.Integer,db.ForeignKey('wallet.id'),nullable=False)
    counter_wallet_id=db.Column(db.Integer,db.ForeignKey('wallet.id'))
    kind=db.Column(db.String(30),nullable=False)
    mode=db.Column(db.String(20),nullable=False)
    amount=db.Column(db.Numeric(20,2),nullable=False)
    currency=db.Column(db.String(10),nullable=False)
    reporting_rate=db.Column(db.Numeric(24,10),nullable=False)
    date=db.Column(financial_datetime,nullable=False)
    counterparty=db.Column(db.String(150))
    description=db.Column(db.String(300),nullable=False)
    reference_key=db.Column(db.String(64),nullable=False,default=lambda:secrets.token_urlsafe(24))
    reversal_of=db.Column(db.Integer,db.ForeignKey('project_funding_flow.id'),unique=True)
    expense_id=db.Column(db.Integer,db.ForeignKey('expense.id'),nullable=False,unique=True)
    counter_expense_id=db.Column(db.Integer,db.ForeignKey('expense.id'),unique=True)
    equity_transaction_id=db.Column(db.Integer,db.ForeignKey('equity_transaction.id'),unique=True)
    capital_allocation_id=db.Column(db.Integer,db.ForeignKey('capital_allocation.id'),unique=True)
    creditor_id=db.Column(db.Integer,db.ForeignKey('creditor.id'))
    project=db.relationship('Project')
    wallet=db.relationship('Wallet',foreign_keys=[wallet_id])
    expense=db.relationship('Expense',foreign_keys=[expense_id])

    @property
    def is_inflow(self):
        return self.kind in ('owner_contribution','partner_contribution','project_loan')


class TransactionClassification(db.Model):
    """An explicit review decision without modifying the original category."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    expense_id = db.Column(db.Integer, db.ForeignKey('expense.id'), nullable=False, unique=True)
    scope = db.Column(db.String(20), nullable=False)
    reviewed_at = db.Column(financial_datetime, nullable=False, default=datetime.utcnow)
    expense = db.relationship('Expense', backref=db.backref('scope_decision', uselist=False, cascade='all, delete-orphan'))


# ===== PHASE 10.3: API Keys =====
class ApiKey(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    key_hash = db.Column(db.String(256), nullable=False)
    permissions = db.Column(db.String(500), default='read')  # Comma-separated: read, write_transactions, write_budgets, write_goals
    is_active = db.Column(db.Boolean, default=True)
    last_used = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_apikeies', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ApiKey {self.name}>'

    def set_key(self, key):
        self.key_hash = generate_password_hash(key)


# ===== PHASE 12: Domain-Specific =====
class SMCContract(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    contract_number = db.Column(db.String(50), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    contract_value = db.Column(financial_float, default=0.0)
    start_date = db.Column(financial_datetime, nullable=True)
    end_date = db.Column(financial_datetime, nullable=True)
    status = db.Column(db.String(30), default='active')  # active, completed, suspended
    location = db.Column(db.String(200), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_smccontracts', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<SMCContract {self.contract_number}>'


class ContractPayment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    contract_id = db.Column(db.Integer, db.ForeignKey('smc_contract.id'), nullable=False)
    amount = db.Column(financial_float, nullable=False)
    description = db.Column(db.String(200), nullable=True)
    payment_date = db.Column(financial_datetime, nullable=False)
    status = db.Column(db.String(20), default='pending')  # pending, paid, processing
    created_at = db.Column(financial_datetime, default=datetime.utcnow)
    contract = db.relationship('SMCContract', backref=db.backref('payments', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ContractPayment {self.amount}>'


class ConstructionWork(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    project_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    location = db.Column(db.String(200), nullable=True)
    budget = db.Column(financial_float, default=0.0)
    spent = db.Column(financial_float, default=0.0)
    status = db.Column(db.String(30), default='planning')  # planning, in_progress, completed, on_hold
    start_date = db.Column(financial_datetime, nullable=True)
    end_date = db.Column(financial_datetime, nullable=True)
    contractor = db.Column(db.String(200), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_constructionworks', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<ConstructionWork {self.project_name}>'


class GlobalEntity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    name = db.Column(db.String(150), nullable=False)
    entity_type = db.Column(db.String(50), nullable=False)  # Business, Partnership, Shareholding
    ownership_percent = db.Column(financial_float, default=100.0)
    value = db.Column(financial_float, default=0.0)
    description = db.Column(db.Text, nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(financial_datetime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_globalentities', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<GlobalEntity {self.name}>'


class PasswordResetToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    token = db.Column(db.String(256), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)
    user = db.relationship('User', backref=db.backref('reset_tokens', cascade='all, delete-orphan'), lazy=True)

    def is_expired(self):
        return datetime.utcnow() > self.expires_at

    def __repr__(self):
        return f'<PasswordResetToken {self.id}>'


class EmailVerificationToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    token = db.Column(db.String(256), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used = db.Column(db.Boolean, default=False)
    user = db.relationship('User', backref=db.backref('verification_tokens', cascade='all, delete-orphan'), lazy=True)

    def is_expired(self):
        return datetime.utcnow() > self.expires_at

    def __repr__(self):
        return f'<EmailVerificationToken {self.id}>'


class PushSubscription(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    endpoint = db.Column(db.Text, nullable=False)
    p256dh = db.Column(db.String(256), nullable=False)
    auth = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship('User', backref=db.backref('push_subscriptions', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<PushSubscription {self.id}>'


class BackupHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    backup_type = db.Column(db.String(20), nullable=False)  # manual, pre_restore, scheduled
    file_name = db.Column(db.String(200), nullable=False)
    file_size = db.Column(db.Integer, default=0)
    record_count = db.Column(db.Integer, default=0)
    checksum = db.Column(db.String(64), nullable=True)
    status = db.Column(db.String(20), default='completed')  # completed, failed
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('_user_backuphistories', cascade='all, delete-orphan'), lazy=True)

    def __repr__(self):
        return f'<BackupHistory {self.file_name}: {self.backup_type}>'
