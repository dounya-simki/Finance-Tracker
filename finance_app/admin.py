"""Local maintenance commands; password entry never appears in arguments."""
import argparse
import getpass

from finance_app.auth import AuthRepository
from finance_app.config import get_db_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['assign-legacy', 'reset-password', 'backup'])
    parser.add_argument('--email')
    args = parser.parse_args()
    store = AuthRepository(get_db_path())
    try:
        if args.command == 'backup':
            print(f'Backup saved: {store.backup()}')
        elif not args.email:
            parser.error('--email is required for this command')
        elif args.command == 'assign-legacy':
            print('Legacy records assigned.' if store.assign_legacy(args.email) else 'No unassigned records remain.')
        else:
            password = getpass.getpass('New password (15–128 characters): ')
            if password != getpass.getpass('Confirm password: '):
                raise ValueError('Passwords do not match.')
            store.reset_password(args.email, password)
            print('Password reset. Existing sessions have been revoked.')
    except ValueError as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
