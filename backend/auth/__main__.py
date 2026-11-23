"""Host-operator password recovery; never accepts a password as a command argument."""

import argparse

from backend.auth.store import Accounts
from backend.configuration_types import read_credential
from backend.runtime_settings import data_directory
from backend.storage import get_storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["reset-password"])
    parser.add_argument("username")
    parser.add_argument("--password-file", required=True)
    args = parser.parse_args()
    store = Accounts(get_storage(data_directory()))
    store.recover(args.username, read_credential(args.password_file))
    print("Administrator password reset; all account sessions were revoked.")


if __name__ == "__main__":
    main()
