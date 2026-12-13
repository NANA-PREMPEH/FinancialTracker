"""Explicit per-account in-app reminder refresh for a local scheduler."""
import click
from flask.cli import with_appcontext
from .. import db
from ..finance_findings import refresh_reminders
from ..models import User


@click.command('finance-reminders')
@click.option('--user-id',type=int,required=True,help='Account whose enabled in-app reminders should be refreshed.')
@with_appcontext
def finance_reminders(user_id):
    if db.session.get(User,user_id) is None:
        raise click.ClickException('Account not found.')
    count=refresh_reminders(user_id)
    db.session.commit()
    click.echo(f'Created {count} in-app reminders. No email or webhook delivery is used.')
