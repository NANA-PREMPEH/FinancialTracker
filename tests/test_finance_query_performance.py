from datetime import datetime
from sqlalchemy import event
from app.finance import summarize
from app.models import Expense
from test_finance_scopes import _seed


def test_large_report_serialization_has_bounded_query_count(app,db):
    with app.app_context():
        uid,rows=_seed(db)
        db.session.execute(Expense.__table__.insert(),[
            dict(user_id=uid,category_id=rows[0].category_id,wallet_id=rows[0].wallet_id,amount=10.,description=f'Bulk {i}',transaction_type='expense',date=datetime(2026,1,10)) for i in range(3000)])
        db.session.commit()
        queries=[]
        def count(conn,cursor,statement,parameters,context,executemany):
            queries.append(statement)
        event.listen(db.engine,'before_cursor_execute',count)
        try:
            result=summarize(uid,'personal').as_dict(True)
        finally:
            event.remove(db.engine,'before_cursor_execute',count)
        assert result['expenses']==30025
        assert len(result['expense_transactions'])==3001
        assert len(queries)<=5
