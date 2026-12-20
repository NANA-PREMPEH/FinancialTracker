from app.models import Expense, User, WishlistItem


def test_wishlist_price_history(authenticated_client, db, test_user, test_wallet, test_category):
    user_id = test_user.id
    other = User(name='Other', email='other@example.test')
    other.set_password('test-password')
    db.session.add(other)
    db.session.flush()
    for name, amount, owner in [('Rice', 18, user_id), ('Rice flour', 12, user_id),
                                ('Rice noodles', 35, other.id)]:
        db.session.add(WishlistItem(user_id=owner, name=name, amount=amount))
    for kind, amount in [('expense', 19), ('expense', 21), ('income', 99)]:
        db.session.add(Expense(user_id=user_id, wallet_id=test_wallet.id,
                               category_id=test_category.id, description='Rice',
                               transaction_type=kind, amount=amount))
    db.session.commit()

    def suggestions(term, **params):
        return authenticated_client.get('/wishlist/price-suggestions',
                                        query_string=dict(q=term, **params)).get_json()

    assert suggestions(' RIC ') == [
        {'name': 'Rice', 'amount': '21.00', 'source': 'Purchase'},
        {'name': 'Rice flour', 'amount': '12.00', 'source': 'Wishlist estimate'},
    ]
    flour = WishlistItem.query.filter_by(name='Rice flour').one()
    assert suggestions('Rice flour', editing=flour.id) == []
    assert suggestions('%') == []
    assert b'GHS 30.00' in authenticated_client.get('/wishlist').data
