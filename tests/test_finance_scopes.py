from datetime import datetime

from app.finance import normalize_scope, summarize, transaction_scope
from app.models import Category, Expense, Project, Wallet


def _seed(db):
    from app.models import User
    user = User(email='scope@example.com', name='Scope User')
    user.set_password('password')
    db.session.add(user)
    db.session.flush()
    personal = Category(user_id=user.id, name='Food')
    project_cat = Category(user_id=user.id, name='Project')
    wallet = Wallet(user_id=user.id, name='Cash', balance=0, currency='GHS')
    project = Project(user_id=user.id, name='Job', funding_source='Personal')
    db.session.add_all([personal, project_cat, wallet, project])
    db.session.flush()
    rows = [
        Expense(user_id=user.id, amount=100, description='Salary', date=datetime(2026, 1, 1), category_id=personal.id, wallet_id=wallet.id, transaction_type='income'),
        Expense(user_id=user.id, amount=25, description='Lunch', date=datetime(2026, 1, 2), category_id=personal.id, wallet_id=wallet.id, transaction_type='expense'),
        Expense(user_id=user.id, amount=500, description='Project receipt', date=datetime(2026, 1, 3), category_id=project_cat.id, wallet_id=wallet.id, project_id=project.id, transaction_type='income'),
        Expense(user_id=user.id, amount=200, description='Materials', date=datetime(2026, 1, 4), category_id=project_cat.id, wallet_id=wallet.id, project_id=project.id, transaction_type='expense'),
        Expense(user_id=user.id, amount=10, description='Old project row', date=datetime(2026, 1, 5), category_id=project_cat.id, wallet_id=wallet.id, transaction_type='expense'),
        Expense(user_id=user.id, amount=50, description='Transfer to Bank', date=datetime(2026, 1, 6), category_id=personal.id, wallet_id=wallet.id, transaction_type='transfer_out', tags='transfer'),
    ]
    db.session.add_all(rows)
    db.session.commit()
    return user.id, rows


def test_scope_summaries(app, db):
    with app.app_context():
        user_id, rows = _seed(db)
        personal = summarize(user_id, 'personal')
        projects = summarize(user_id, 'projects')
        combined = summarize(user_id, 'combined')
        unclassified = summarize(user_id, 'unclassified')
        assert (personal.income, personal.expenses, personal.result) == (100, 25, 75)
        assert (projects.income, projects.expenses, projects.result) == (500, 200, 300)
        assert combined.result == 375
        assert unclassified.expenses == 10
        assert personal.excluded == 50
        assert transaction_scope(rows[4]) == 'unclassified'


def test_invalid_scope_defaults_to_personal():
    assert normalize_scope('wrong') == 'personal'


def test_reporting_conversion_and_drilldown_agree(app, db, monkeypatch):
    from app.finance import analytics_projection
    with app.app_context():
        uid, rows = _seed(db)
        wallet = rows[0].wallet
        wallet.currency = 'USD'
        db.session.commit()
        for row in rows:
            row.reporting_rate=None
        db.session.commit()
        monkeypatch.setattr('app.finance.get_exchange_rate', lambda source, target: 12.)
        summary = summarize(uid, 'personal')
        assert summary.result == 900
        data = summary.as_dict(True)
        assert sum(t['reporting_amount'] for t in data['income_transactions']) == data['income']
        projection = analytics_projection(uid, 'personal', today=datetime(2026, 1, 31))
        assert projection['yearly_data'][-1]['actual_income'] == 1200
        assert projection['yearly_data'][-1]['project_profit'] == (500 - 200 - 10) * 12
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        response = client.get('/analytics/drilldown?scope=personal&start=2026-01-01&end=2026-02-01')
        assert response.status_code == 200
        assert response.json['result'] == 900
        profit = client.get('/analytics/drilldown?metric=project_profit&start=2026-01-01&end=2026-02-01')
        assert profit.json['result'] == projection['yearly_data'][-1]['project_profit']
        assert client.get('/analytics/drilldown?format=html').status_code == 200
        assert client.get('/analytics/drilldown?start=2026-02-01&end=2026-01-01').status_code == 400


def test_drilldown_requires_authentication_and_project_ownership(app, db):
    from app.models import User
    with app.app_context():
        uid, rows = _seed(db)
        project_id = rows[2].project_id
        stranger = User(name='Other', email='other@example.com', password_hash='unused')
        db.session.add(stranger)
        db.session.commit()
        client = app.test_client()
        assert client.get('/analytics/drilldown').status_code == 302
        from flask import g
        g.pop('_login_user', None)
        with client.session_transaction() as session:
            session['_user_id'] = str(stranger.id)
        assert client.get('/analytics/drilldown').json['income'] == 0
        assert client.get(f'/analytics/drilldown?scope=projects&project_id={project_id}').status_code == 404

def test_annual_overview_shows_summary_only_year(authenticated_client, db, test_user):
    from app.models import FinancialSummary

    db.session.add_all([
        FinancialSummary(user_id=test_user.id, year=2024, total_income=102745, total_expense=51235),
        FinancialSummary(user_id=test_user.id, year=2024, month=1, total_income=100),
    ])
    db.session.commit()
    page = authenticated_client.get('/analytics')
    assert page.status_code == 200
    assert b'2024<small' in page.data
    assert b'GHS 102,745.00' in page.data
    assert b'GHS 51,235.00' in page.data
    annual_table = page.data.split(b'id="annual-overview"', 1)[1].split(b'</table>', 1)[0]
    assert annual_table.count(b'51,510.00') == 2
    assert b'Unavailable' not in annual_table
    for scope in ('projects', 'unclassified'):
        filtered = authenticated_client.get('/analytics?scope=' + scope)
        assert b'2024<small' in filtered.data
        assert b'102,745.00' in filtered.data


def test_overlapping_historical_and_transaction_years(app, db):
    from app.finance import analytics_projection
    from app.models import FinancialSummary

    with app.app_context():
        uid, rows = _seed(db)
        rows[0].date = datetime(2024, 6, 1)
        rows[1].date = datetime(2025, 1, 1)
        rows[2].date = datetime(2025, 2, 1)
        rows[4].date = datetime(2025, 3, 1)
        db.session.add_all([
            FinancialSummary(user_id=uid, year=2024, total_income=1000, total_expense=400),
            FinancialSummary(user_id=uid, year=2025, month=1, total_income=200, total_expense=50),
        ])
        db.session.commit()
        years = {row['year']: row for row in analytics_projection(uid, 'combined')['annual_data']}
        assert (years[2024]['income'], years[2024]['expense']) == (1000, 400)
        assert (years[2025]['income'], years[2025]['expense']) == (700, 60)


def test_monthly_gross_includes_lending_and_repayments_but_excludes_transfers(app, db):
    from app.finance import analytics_projection

    with app.app_context():
        uid, rows = _seed(db)
        for tag, amount in [('debt_lent', 40), ('debt_payment', 10), ('transfer', 70)]:
            db.session.add(Expense(user_id=uid, date=datetime(2026, 1, 7), amount=amount,
                                   description=tag, tags=tag, transaction_type='expense',
                                   category_id=rows[1].category_id, wallet_id=rows[1].wallet_id))
        db.session.commit()
        report = analytics_projection(uid, 'personal', today=datetime(2026, 1, 31))
        for series in ('monthly_data', 'yearly_data'):
            january = report[series][-1]
            assert january['actual_expense'] == 25
            assert january['expense'] == 75


def test_analytics_trend_income_includes_collections(app, db):
    from flask import template_rendered
    from app.models import Debtor, DebtorPayment
    with app.app_context():
        uid, rows = _seed(db)
        now = datetime.utcnow()
        rows[0].date = now
        debtor = Debtor(user_id=uid, name='Borrower', amount=50)
        db.session.add(debtor)
        db.session.flush()
        db.session.add(DebtorPayment(user_id=uid, debtor_id=debtor.id, amount=50, date=now))
        db.session.add(Expense(user_id=uid, category_id=rows[0].category_id, wallet_id=rows[0].wallet_id,
                               date=now, amount=50, description='Collection', transaction_type='debt_recovery'))
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session['_user_id'] = str(uid)
        contexts = []
        def capture(sender, template, context, **extra):
            contexts.append(context)
        with template_rendered.connected_to(capture, app):
            for query in ['', '?scope=personal', '?scope=projects']:
                assert client.get('/analytics' + query).status_code == 200
        for context, gap in zip(contexts, [50, 50, 0]):
            month = context['trend_months'][-1]
            assert month['income'] - month['actual_income'] == gap
