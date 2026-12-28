from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from .mail import mail
import os

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()

def create_app(config_name=None):
    app = Flask(__name__)

    # Load configuration
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
    from .config import config_by_name
    if isinstance(config_name, str):
        app.config.from_object(config_by_name.get(config_name, config_by_name['development']))
    else:
        # Tests and integrations may supply a configuration class directly.
        app.config.from_object(config_name)

    db.init_app(app)
    migrate.init_app(app, db)
    mail.init_app(app)

    # Add max and min to Jinja2 globals
    app.jinja_env.globals.update(max=max, min=min, int=int)
    from .finance import transaction_scope
    app.jinja_env.globals['transaction_scope'] = transaction_scope

    from .oauth import init_oauth
    init_oauth(app)

    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'error'

    from .models import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    # Register all blueprints
    from .routes import main
    from .auth import auth
    from .routes_settings import settings_bp
    from .routes_goals import goals_bp
    from .routes_calendar import calendar_bp
    from .routes_investments import investments_bp
    from .routes_networth import networth_bp
    from .routes_cashflow import cashflow_bp
    from .routes_commitments import commitments_bp
    from .routes_notifications import notifications_bp
    from .routes_ai_insights import ai_insights_bp
    from .routes_automation import automation_bp
    from .routes_banking import banking_bp
    from .routes_accounting import accounting_bp
    from .routes_security import security_bp
    from .routes_backup import backup_bp
    from .routes_admin import admin_bp
    from .routes_fixed_assets import fixed_assets_bp
    from .routes_budget_planning import budget_planning_bp
    from .routes_newsletter import newsletter_bp
    from .routes_api_keys import api_keys_bp
    from .routes_domain import domain_bp
    from .routes_advanced import advanced_bp
    from .routes_calculator import calculator_bp
    from .api import api_bp
    from .api.auth import auth_bp
    from .routes_push import push_bp
    from .routes_shared_wallets import shared_wallets_bp
    from .routes_equity import equity_bp

    app.register_blueprint(main)
    app.register_blueprint(auth)
    app.register_blueprint(settings_bp)
    app.register_blueprint(goals_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(investments_bp)
    app.register_blueprint(networth_bp)
    app.register_blueprint(cashflow_bp)
    app.register_blueprint(commitments_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(ai_insights_bp)
    app.register_blueprint(automation_bp)
    app.register_blueprint(banking_bp)
    app.register_blueprint(accounting_bp)
    app.register_blueprint(security_bp)
    app.register_blueprint(backup_bp)
    from .routes_account_archive import portable
    app.register_blueprint(portable)
    app.register_blueprint(admin_bp)
    app.register_blueprint(fixed_assets_bp)
    app.register_blueprint(budget_planning_bp)
    app.register_blueprint(newsletter_bp)
    app.register_blueprint(api_keys_bp)
    app.register_blueprint(domain_bp)
    app.register_blueprint(advanced_bp)
    app.register_blueprint(calculator_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(push_bp)
    app.register_blueprint(shared_wallets_bp)
    app.register_blueprint(equity_bp)
    from .routes_financial_controls import finance_controls_bp
    from .financial_controls import ClosedPeriodError, LinkedFinancialRecordError
    app.register_blueprint(finance_controls_bp)
    from .routes_finance_planning import planning_bp
    app.register_blueprint(planning_bp)
    from .routes_finance_trade import trade_bp
    app.register_blueprint(trade_bp)
    from .routes_finance_reconciliation import reconciliation_bp
    app.register_blueprint(reconciliation_bp)
    from .routes_finance_findings import findings_bp
    app.register_blueprint(findings_bp)
    from .routes_finance_reports import finance_reports_bp
    app.register_blueprint(finance_reports_bp)
    from .routes_finance_projects import project_finance_bp
    app.register_blueprint(project_finance_bp)
    from .routes_finance_rules import rule_review_bp
    app.register_blueprint(rule_review_bp)
    from .routes_finance_currency import currency_finance_bp
    app.register_blueprint(currency_finance_bp)
    from .routes_finance_funding import funding_bp
    app.register_blueprint(funding_bp)
    from .utils import MissingExchangeRateError

    @app.errorhandler(MissingExchangeRateError)
    def missing_exchange_rate(error):
        from flask import jsonify,request,render_template
        db.session.rollback()
        if request.is_json or request.path.startswith('/api/'):
            return jsonify(error=str(error),source=error.source,target=error.target),422
        return render_template('finance_rate_error.html',error=error),422

    @app.errorhandler(ClosedPeriodError)
    @app.errorhandler(LinkedFinancialRecordError)
    def closed_period_error(error):
        from flask import jsonify, request, flash, redirect, url_for
        db.session.rollback()
        if request.is_json or request.path.startswith('/api/'):
            return jsonify(error=str(error)), 409
        flash(str(error), 'error')
        return redirect(url_for('finance_controls.review'))

    # Serve service worker from root scope
    @app.route('/sw.js')
    def service_worker():
        return app.send_static_file('sw.js'), 200, {
            'Content-Type': 'application/javascript',
            'Service-Worker-Allowed': '/'
        }

    # Register management CLI commands
    from .management import db_commands
    app.cli.add_command(db_commands)
    from .management.finance import finance_reminders
    app.cli.add_command(finance_reminders)

    return app
