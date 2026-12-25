"""Commands for the person who runs the system.

python -m kshetra.manage add-user kshetra_admin admin "Kshetra admin"
"""

from __future__ import annotations

import argparse

from kshetra.bootstrap import make_deps
from kshetra.config import get_settings
from kshetra.domain.types import Role
from kshetra.services.accounts import add_user


def main() -> None:
    parser = argparse.ArgumentParser(prog="kshetra.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add-user", help="make an account; prints its first password once")
    add.add_argument("username")
    add.add_argument("role", type=Role, choices=list(Role))
    add.add_argument("display_name")
    add.add_argument("--language", choices=["en", "hi"], default="en")
    args = parser.parse_args()
    _, password = add_user(
        make_deps(get_settings()),
        None,
        args.username,
        args.display_name,
        args.role,
        args.language,
        None,
    )
    print(f"{args.username} {password}")


if __name__ == "__main__":
    main()
