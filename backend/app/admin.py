"""Administrative account provisioning CLI."""
import argparse
import getpass
import os
from uuid import uuid4

from sqlalchemy import select

from .database import User, database


def main():
    parser = argparse.ArgumentParser(description='Provision internal career catalogue administrators.')
    parser.add_argument('action', choices=['create', 'promote', 'revoke'])
    parser.add_argument('username')
    args = parser.parse_args()
    engine, sessions = database()
    try:
        with sessions() as session:
            user = session.scalar(select(User).where(User.email == args.username.strip().lower()))
            if args.action == 'create':
                if user is not None:
                    parser.error('account already exists; existing passwords are never overwritten')
                from .modules.auth.schemas import Account
                from .modules.auth.security import password_hash
                password = os.getenv('CAREER_ADMIN_PASSWORD') or getpass.getpass('Administrator password (10+ characters): ')
                account = Account(username=args.username, password=password, name='内部管理员')
                session.add(User(id=str(uuid4()), email=account.username, name=account.name,
                                 password_hash=password_hash(account.password), is_admin=True))
                session.commit()
                print(f'Created administrator account: {account.username}')
                return
            if user is None:
                parser.error('account not found; the account must register before provisioning')
            user.is_admin = args.action == 'promote'
            session.commit()
            print(f"{args.action}d administrator role for account {user.email}")
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
