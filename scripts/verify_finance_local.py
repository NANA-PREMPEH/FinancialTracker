"""Read-only local release smoke checks against the configured database."""
from pathlib import Path
from datetime import datetime
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from app import create_app,db
from app.models import User,Expense
from app.finance import summarize
from sqlalchemy import text


def main():
    app=create_app()
    app.config['TESTING']=True
    paths=['/analytics','/finance/reports','/finance/planning','/finance/forecast','/finance/debt-plan','/finance/insights','/finance/projects','/finance/funding','/finance/documents','/finance/basis-report','/finance/reconciliation','/finance/review','/finance/monthly-close','/finance/rule-review','/finance/findings','/finance/currency','/finance/household','/analytics/drilldown?format=html','/export/csv','/export/excel','/export/pdf']
    with app.app_context():
        uid=db.session.query(User.id).order_by(User.id).first()[0]
        version=db.session.execute(text('SELECT version_num FROM alembic_version')).scalar_one()
        before=Expense.query.count()
        totals={scope:summarize(uid,scope,datetime(2026,11,1),datetime(2026,12,1)).as_dict() for scope in ('personal','projects','combined','unclassified')}
    client=app.test_client()
    with client.session_transaction() as session:
        session['_user_id']=str(uid)
        session['_fresh']=True
    results=[]
    for path in paths:
        response=client.get(path)
        results.append(dict(path=path,status=response.status_code))
        response.close()
    with app.app_context():
        assert Expense.query.count()==before,'Read-only smoke checks must not create transactions.'
    output=Path(app.instance_path)/'verification'
    output.mkdir(parents=True,exist_ok=True)
    evidence=dict(version=version,transaction_count=before,november_2026=totals,routes=results)
    (output/'local-smoke.json').write_text(json.dumps(evidence,indent=2,default=str),encoding='utf-8')
    print(json.dumps(evidence,indent=2,default=str))
    if any(row['status']!=200 for row in results):
        raise SystemExit(1)


if __name__=='__main__':
    main()
