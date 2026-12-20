"""Browser acceptance checks against an isolated, synthetic in-memory account.

Requires playwright plus an installed Chrome. No production records are used.
Run: python scripts/verify_finance_ui.py
"""
from datetime import datetime, timedelta
from pathlib import Path
import argparse
import base64
import hashlib
from tempfile import TemporaryDirectory
import json
import sys
from flask import render_template
from threading import Thread
from urllib.parse import urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from app import create_app,db
from app.config import TestingConfig
from app.models import (
    AuditLog, Budget, Goal, Investment, PasswordResetToken, ProjectCategory, ProjectItem,
    RecurringTransaction, StatementImport, User,
)
from app.finance_trade import issue_document
from test_finance_scopes import _seed
from werkzeug.serving import make_server, make_ssl_devcert
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright


def verify_theme(page, origin, theme):
    page.goto(origin, wait_until='domcontentloaded')
    page.goto(origin + '/static/offline.html', wait_until='domcontentloaded')
    # Remove the test's initial explicit choice so that media changes drive the theme.
    page.evaluate("""() => {
        localStorage.removeItem('theme');
        window.dispatchEvent(new StorageEvent('storage', {key: 'theme'}));
    }""")
    for scheme in ('light', 'dark'):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_function("scheme => document.documentElement.dataset.theme === scheme", arg=scheme)
        assert page.locator('html').evaluate("el => getComputedStyle(el).colorScheme") == scheme
        assert page.locator('body').evaluate("el => getComputedStyle(el).backgroundColor") == (
            'rgb(244, 244, 244)' if scheme == 'light' else 'rgb(22, 22, 22)'
        )
    page.context.clear_cookies()
    page.goto(origin + '/auth/login', wait_until='domcontentloaded')
    assert page.locator('html').get_attribute('data-theme') == theme
    toggle = page.locator('[data-theme-toggle]')
    toggle.focus()
    assert toggle.evaluate("el => getComputedStyle(el).outline") == (
        'rgb(15, 98, 254) solid 2px' if theme == 'light' else 'rgb(255, 255, 255) solid 2px'
    )
    toggle.click()
    expected = 'dark' if theme == 'light' else 'light'
    assert page.locator('html').get_attribute('data-theme') == expected
    assert page.evaluate("localStorage.getItem('theme')") == expected


def verify_interactions(page, origin, theme):
    page.goto(origin, wait_until='domcontentloaded')
    mobile_menu = page.get_by_role('button', name='Open full navigation menu')
    if mobile_menu.is_visible():
        mobile_menu.click()
    nav_filter = page.locator('#sidebarNavFilter')
    nav_filter.fill('pension')
    assert page.locator('#sidebar .cds-nav-link:visible').count() == 1
    nav_filter.fill('no matching destination')
    assert page.locator('#sidebarNavEmpty').is_visible()
    page.locator('#sidebarNavClear').click()
    assert not page.locator('#sidebarNavEmpty').is_visible()
    if mobile_menu.is_visible():
        page.locator('#sidebarToggle').click()
    page.keyboard.press('Control+k')
    assert page.locator('#commandSearchModal').is_visible()
    page.locator('#commandSearchInput').fill('Wallets')
    assert page.locator('#commandSearchResults a').first.is_visible()
    page.keyboard.press('Escape')
    assert not page.locator('#commandSearchModal').is_visible()

    page.locator('#notificationToggle').click()
    assert page.locator('#notificationPanel').is_visible()
    page.keyboard.press('Escape')
    page.locator('#privacyToggle').click()
    assert page.locator('#privacyToggle').get_attribute('aria-pressed') == 'true'
    page.locator('#privacyToggle').click()

    page.goto(origin + '/analytics', wait_until='domcontentloaded')
    canvas = page.locator('#categoryChart')
    initial = canvas.evaluate("el => Chart.getChart(el).data.datasets[0].backgroundColor[0]")
    page.locator('#themeToggleHeader').click()
    page.wait_for_function(
        "color => Chart.getChart('categoryChart').data.datasets[0].backgroundColor[0] !== color",
        arg=initial,
    )
    assert page.locator('html').get_attribute('data-theme') != theme

    for chart_id in ('trendChart', 'yearlyTrendChart'):
        assert page.locator('#' + chart_id).evaluate("""canvas => {
            const chart = Chart.getChart(canvas);
            chart.update('none');
            const index = chart.data.datasets.findIndex(series => series.label === 'Actual Income');
            const series = chart.data.datasets[index];
            const income = chart.data.datasets.find(series => series.label === 'Income');
            const overlapping = series.data.findIndex((value, i) => i > 0 && value === income.data[i]);
            const point = chart.getDatasetMeta(index).data[overlapping];
            if (!point || !chart.isDatasetVisible(index)) return false;
            const scale = chart.currentDevicePixelRatio;
            const pixel = chart.ctx.getImageData(Math.round(point.x * scale), Math.round((point.y - 1) * scale), 1, 1).data;
            const rgb = parseInt(series.borderColor.slice(1), 16);
            return pixel[0] === (rgb >> 16) && pixel[1] === ((rgb >> 8) & 255) && pixel[2] === (rgb & 255);
        }"""), chart_id

    page.goto(origin + '/transactions', wait_until='domcontentloaded')
    page.locator('#filterForm #search').fill('Lunch')
    page.wait_for_function("document.querySelector('#resultCount').textContent.startsWith('1 ')")
    page.get_by_role('checkbox', name='Select transactions on this page').check()
    assert page.locator('[data-selected-count]').inner_text() == '1 selected'
    with page.expect_download() as download:
        page.get_by_role('button', name='Export selected CSV').click()
    assert download.value.suggested_filename == 'selected-transactions.csv'
    page.get_by_role('button', name='Remove filter Search: Lunch').click()
    page.wait_for_function("!document.querySelector('#resultCount').textContent.startsWith('1 ')")

    page.goto(origin + '/cash-flow', wait_until='domcontentloaded')
    page.get_by_role('button', name='Add Projection').click()
    assert page.get_by_role('dialog', name='Add Projection').is_visible()
    page.keyboard.press('Escape')
    assert not page.get_by_role('dialog', name='Add Projection').is_visible()


def audit_accessibility(page, axe_path):
    if not axe_path:
        return []
    page.add_script_tag(path=str(axe_path))
    return page.evaluate("""async () => {
        const {violations} = await axe.run(document, {
            runOnly: {type: 'tag', values: ['wcag2a','wcag2aa','wcag21a','wcag21aa']}
        });
        return violations.map(rule => ({
            id: rule.id, targets: rule.nodes.map(node => node.target)
        }));
    }""")


def missing_focus_indicators(page):
    page.keyboard.press('Tab')
    return page.evaluate("""() => {
        const controls = document.querySelectorAll(
            'a[href], button, input:not([type=hidden]), select, textarea, summary, [tabindex]'
        );
        const missing = [];
        for (const el of controls) {
            if (el.tabIndex < 0 || el.disabled || !el.checkVisibility()) continue;
            el.focus({preventScroll: true});
            if (document.activeElement !== el) continue;
            const outlined = element => {
                const style = getComputedStyle(element);
                return style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2;
            };
            if (!outlined(el) && !Array.from(el.labels || []).some(outlined)) {
                missing.push(el.id || el.name || el.textContent.trim().slice(0, 50));
            }
        }
        document.activeElement.blur();
        return missing;
    }""")


def check_state(page, theme, viewport, state, axe_path):
    return dict(theme=theme, viewport=viewport, state=state,
                overflow=page.evaluate('document.documentElement.scrollWidth > innerWidth'),
                violations=audit_accessibility(page, axe_path),
                missing_focus=missing_focus_indicators(page))


def verify_states(page, origin, theme, viewport, axe_path):
    def check(state):
        return check_state(page, theme, viewport, state, axe_path)

    page.goto(origin + '/calculator')
    for tab in page.get_by_role('tab').all():
        tab.click()
        assert tab.get_attribute('aria-selected') == 'true'
        yield check(tab.get_attribute('id'))

    page.goto(origin + '/cash-flow')
    for button, name in [('Add Projection', 'Add Projection'), ('Add Alert', 'Add Cash Flow Alert')]:
        page.get_by_role('button', name=button).click()
        assert page.get_by_role('dialog', name=name).is_visible()
        yield check(name)
        page.keyboard.press('Escape')

    for route, buttons in [
        ('/goals', ['Add Goal', 'Add Progress', 'Tasks', 'Milestones']),
        ('/projects/add', ['+ New Category']),
    ]:
        page.goto(origin + route)
        for name in buttons:
            opener = page.get_by_role('button', name=name, exact=True).first
            opener.click()
            dialog = page.locator('dialog[open]')
            assert dialog.is_visible()
            yield check(name)
            page.keyboard.press('Escape')
            assert not dialog.count()
            assert opener.evaluate('el => document.activeElement === el')

    page.goto(origin + '/finance/rule-review')
    page.get_by_role('checkbox', name='Select suggestion', exact=False).first.check()
    assert page.get_by_role('button', name='Apply selected').is_enabled()
    yield check('selected classification suggestion')

    page.goto(origin + '/newsletter')
    page.locator('form[action$="/newsletter/generate"]').evaluate('form => form.requestSubmit()')
    page.wait_for_url('**/newsletter/generate')
    yield check('generated newsletter')

    page.goto(origin + '/static/offline.html')
    yield check('offline fallback')

    for fixture in ['legacy-reports', 'rate-error', 'verify-email', 'verify-2fa', 'reset-password', 'email-reset', 'email-verify']:
        page.goto(origin + '/_audit/' + fixture)
        yield check(fixture)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--interactions-only', action='store_true')
    parser.add_argument('--axe', type=Path, metavar='AXE_JS',
                        help='Run axe-core WCAG A/AA checks using a local axe.min.js')
    parser.add_argument('--states-only', action='store_true', help='Check conditional views and dialogs')
    parser.add_argument('--path', action='append', help='Recheck a particular route in all four configurations')
    parser.add_argument('--https', action=argparse.BooleanOptionalAction, default=True,
                        help='Serve the fixture over HTTPS with an ephemeral local certificate (default)')
    args = parser.parse_args()
    app=create_app(TestingConfig)
    app.config['SECRET_KEY']='isolated-ui-verification'
    output=Path(app.instance_path)/'verification'
    output.mkdir(parents=True,exist_ok=True)
    with app.app_context():
        db.create_all()
        uid,rows=_seed(db)
        document=issue_document(uid,dict(kind='invoice',counterparty='Synthetic customer',currency='GHS',issue_date='2026-01-01',due_date='2026-01-15'),[dict(description='Design work',quantity=2,unit_price=500)])
        db.session.commit()
        document_id=document.id
        db.session.add(AuditLog(user_id=uid, action='automation_suggestion', table_name='expense',
                                record_id=rows[0].id, details=json.dumps({'after': {'changes': {'tags': 'Review'}}})))
        user = db.session.get(User, uid)
        user.role = 'admin'
        wallet_id = rows[0].wallet_id
        project_id = rows[2].project_id
        expense_id = rows[0].id
        category_id = rows[0].category_id
        budget = Budget(user_id=uid, category_id=category_id, amount=100)
        goal = Goal(user_id=uid, name='Reserve', target_amount=300)
        investment = Investment(user_id=uid, name='Test holding', investment_type='Stocks')
        recurring = RecurringTransaction(user_id=uid, wallet_id=wallet_id, category_id=category_id,
                                         amount=10, description='Subscription', frequency='monthly',
                                         start_date=datetime.utcnow())
        category = ProjectCategory(user_id=uid, name='Design work')
        item = ProjectItem(user_id=uid, project_id=project_id, item_name='Design fee')
        statement = StatementImport(user_id=uid, wallet_id=wallet_id, filename='demo.csv',
                                    file_hash='synthetic', opening_balance=0, closing_balance=0,
                                    start_date=rows[0].date.date(), end_date=rows[-1].date.date())
        token = PasswordResetToken(user_id=uid, token='browser-test', expires_at=datetime.utcnow()+timedelta(hours=1))
        db.session.add_all([budget, goal, investment, recurring, category, item, statement, token])
        db.session.commit()
        detail_paths = [
            f'/edit/{expense_id}', '/wallets/add', f'/wallets/edit/{wallet_id}',
            f'/wallets/{wallet_id}/activity', '/wallets/shared', '/budgets/add',
            f'/budgets/edit/{budget.id}', '/goals/add', f'/goals/edit/{goal.id}',
            '/investments/add', f'/investments/edit/{investment.id}', '/recurring/add',
            f'/recurring/edit/{recurring.id}', f'/projects/edit/{project_id}',
            f'/projects/{project_id}', f'/projects/{project_id}/items/{item.id}/edit',
            f'/projects/category/{category.id}', f'/finance/reconciliation/{statement.id}',
            '/notifications/preferences', '/push/preferences', '/settings/exchange-rates',
            '/auth/setup-2fa', '/finance/forecast?view=scenario',
            '/analytics/drilldown?format=html&view=excluded',
        ]
    # Conditional templates without an independently navigable GET route.
    fixtures = {
        'legacy-reports': ('reports.html', {
            'weekly': [('Food', 50)], 'weekly_total': 50, 'monthly': [], 'quarterly': [], 'yearly': [],
        }),
        'rate-error': ('finance_rate_error.html', {'error': 'Missing USD exchange rate'}),
        'verify-email': ('auth/verify_email.html', {'email': 'audit@example.test'}),
        'verify-2fa': ('auth/verify_2fa.html', {}),
        'reset-password': ('auth/reset_password.html', {}),
        'email-reset': ('email/reset.html', {'user': {'name': 'Demo'}, 'token': 'example'}),
        'email-verify': ('email/verify.html', {'user': {'name': 'Demo'}, 'token': 'example'}),
    }
    @app.get('/_audit/<fixture>')
    def audit_fixture(fixture):
        template, values = fixtures[fixture]
        return render_template(template, **values)

    client=app.test_client()
    with client.session_transaction() as session:
        session['_user_id']=str(uid)
        session['_fresh']=True
    cookie=client.get_cookie('session').value
    # Pin only this fixture's ephemeral certificate in the isolated test browser.
    certificate_dir = TemporaryDirectory()
    tls = None
    chrome_args = []
    if args.https:
        tls = make_ssl_devcert(str(Path(certificate_dir.name) / 'fixture'), host='localhost')
        certificate = x509.load_pem_x509_certificate(Path(tls[0]).read_bytes())
        public_key = certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        pin = base64.b64encode(hashlib.sha256(public_key).digest()).decode('ascii')
        chrome_args.append('--ignore-certificate-errors-spki-list=' + pin)
    server=make_server('127.0.0.1',0,app,ssl_context=tls)
    thread=Thread(target=server.serve_forever,daemon=True)
    thread.start()
    scheme = 'https' if args.https else 'http'
    origin=f'{scheme}://127.0.0.1:{server.server_port}'
    paths=['/analytics','/finance/reports','/finance/planning','/finance/forecast','/finance/debt-plan','/finance/insights','/finance/projects','/finance/funding','/finance/documents','/finance/documents?kind=bill',f'/finance/documents/{document_id}','/finance/basis-report','/finance/reconciliation','/finance/review','/finance/monthly-close','/finance/rule-review','/finance/findings','/finance/currency','/finance/household','/analytics/drilldown?format=html']
    paths.extend(['/', '/transactions', '/wallets', '/budgets', '/settings'])
    paths.extend(detail_paths)
    public_paths = ['/auth/login', '/auth/register', '/auth/reset-password', '/auth/reset/browser-test']
    paths.extend(public_paths)
    results=[]
    try:
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(channel='chrome', headless=True, args=chrome_args)
            for theme in ('light', 'dark'):
                for name,width,height in [('desktop',1440,1000),('mobile',390,844)]:
                    context=browser.new_context(color_scheme=theme, viewport={'width':width,'height':height})
                    context.add_init_script(f"localStorage.setItem('theme', '{theme}')")
                    context.add_cookies([{'name':'session','value':cookie,'url':origin}])
                    page=context.new_page()
                    if args.states_only:
                        for state in verify_states(page, origin, theme, name, args.axe):
                            results.append(state)
                            if state['overflow'] or state['violations'] or state['missing_focus']:
                                print(json.dumps(state), flush=True)
                        context.close()
                        continue
                    if args.interactions_only:
                        verify_interactions(page, origin, theme)
                        verify_theme(page, origin, theme)
                        print(f'{theme} {name} interactions passed')
                        context.close()
                        continue
                    if theme == 'light' and name == 'desktop':
                        page.goto(origin, wait_until='domcontentloaded')
                        destinations = page.locator('#sidebar .cds-nav-link').evaluate_all(
                            "links => links.map(link => link.pathname + link.search)"
                        )
                        existing = {urlsplit(path).path for path in paths}
                        paths[-len(public_paths):] = [path for path in dict.fromkeys(destinations)
                                      if urlsplit(path).path not in existing] + public_paths
                    browser_errors = []
                    page.on('pageerror', lambda error: browser_errors.append(str(error)))
                    page.on('console', lambda message: browser_errors.append(message.text) if message.type == 'error' else None)
                    for index,path in enumerate(args.path or paths):
                        browser_errors.clear()
                        if path in public_paths:
                            context.clear_cookies()
                        response=page.goto(origin+path,wait_until='domcontentloaded',timeout=45000)
                        page.wait_for_timeout(250)
                        check=page.evaluate('''() => ({title:document.title, h1:document.querySelectorAll('h1').length===1, overflow:document.documentElement.scrollWidth>innerWidth, unnamedFields:[...document.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(e=>!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!(e.id&&document.querySelector('label[for="'+e.id+'"]'))).map(e=>e.name||e.id)})''')
                        check['browser_errors'] = list(browser_errors)
                        check['active_theme'] = page.locator('html').get_attribute('data-theme')
                        if check['overflow']:
                            check['overflow_elements'] = page.evaluate('''() => [...document.querySelectorAll('main *')].filter(el => el.getBoundingClientRect().right > innerWidth && !el.closest('.cds-table-wrap,.overflow-x-auto')).slice(0, 6).map(el => el.tagName + '.' + el.className)''')
                        if args.axe:
                            check['violations'] = audit_accessibility(page, args.axe)
                        if check.get('violations'):
                            print(json.dumps({'theme': theme, 'viewport': name, 'path': path,
                                              'violations': check['violations']}), flush=True)
                        results.append(dict(theme=theme,viewport=name,path=path,status=response.status,**check))
                        if not args.path and (index in (0,1,2,3,6,18,20,21) or path == '/auth/login'):
                            page.screenshot(path=str(output/f'{theme}-{name}-{index}.png'),full_page=True)
                        page.keyboard.press('Tab')
                        results[-1]['keyboard_focus']=page.evaluate("document.activeElement!==document.body")
                        results[-1]['missing_focus']=missing_focus_indicators(page)
                        results[-1]['main_landmark']=page.locator('main').count()==1
                    context.close()
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        certificate_dir.cleanup()
    if args.states_only:
        (output/'conditional-checks.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
        failures = [row for row in results if row['overflow'] or row['violations'] or row['missing_focus']]
        print(f'{len(results)} conditional states checked, {len(failures)} failures')
        if failures:
            raise SystemExit(1)
        return
    if args.interactions_only:
        return
    report_name = 'selected-checks.json' if args.path else ('accessibility-checks.json' if args.axe else 'browser-checks.json')
    (output/report_name).write_text(json.dumps(results,indent=2),encoding='utf-8')
    failures=[row for row in results if row['browser_errors'] or row['status']!=200 or row['theme']!=row['active_theme'] or not row['h1'] or row['overflow'] or row['unnamedFields'] or not row['keyboard_focus'] or not row['main_landmark'] or row.get('violations') or row['missing_focus']]
    print(json.dumps({'pages_checked':len(results),'failures':failures,'evidence':str(output)},indent=2))
    if failures:
        raise SystemExit(1)


if __name__=='__main__':
    main()
