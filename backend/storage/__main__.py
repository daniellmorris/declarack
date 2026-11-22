"""Operator commands for schema migration, legacy import and backend transfer."""

import argparse
import json
import sqlite3
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from backend.configuration_types import read_credential
from backend.errors import ConfigError, OperationError
from backend.runtime_settings import data_directory
from backend.storage import Storage
from backend.storage.transfer import import_legacy, transfer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    migrate = sub.add_parser("upgrade")
    migrate.add_argument("--data", type=Path, default=data_directory())
    legacy = sub.add_parser("import-legacy")
    legacy.add_argument("--source", type=Path, required=True)
    legacy.add_argument("--data", type=Path, default=data_directory())
    copy = sub.add_parser("transfer")
    copy.add_argument("--source-url-file", type=Path, required=True)
    copy.add_argument("--destination-url-file", type=Path, required=True)
    copy.add_argument("--data", type=Path, default=data_directory())
    args = parser.parse_args()
    try:
        if args.command == "transfer":
            source = Storage(
                args.data,
                read_credential(str(args.source_url_file)),
                allow_legacy=True,
                initialize=False,
            )
            destination = Storage(
                args.data,
                read_credential(str(args.destination_url_file)),
                allow_legacy=True,
            )
            print(json.dumps(transfer(source, destination)))
        else:
            storage = Storage(args.data, allow_legacy=args.command == "import-legacy")
            if args.command == "import-legacy":
                print(json.dumps(import_legacy(storage, args.source)))
            else:
                print(
                    "Storage schema is current (" + storage.engine.dialect.name + ")."
                )
    except (ConfigError, OperationError) as error:
        parser.exit(1, str(error) + "\n")
    except (SQLAlchemyError, sqlite3.Error):
        parser.exit(
            1, "Database import/transfer failed. No copied data was committed.\n"
        )
    except (ValueError, OSError):
        parser.exit(
            1,
            "Could not read source records or URL files. No copied data was committed.\n",
        )


if __name__ == "__main__":
    main()
