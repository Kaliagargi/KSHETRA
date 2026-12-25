"""Commands for the person who runs the system.

python -m kshetra.manage add-user kshetra_admin admin "Kshetra admin"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import SecretStr

from kshetra.api.app import create_app
from kshetra.bootstrap import make_deps
from kshetra.config import Env, Settings, get_settings
from kshetra.domain.errors import NameTaken
from kshetra.domain.types import Role
from kshetra.services.accounts import add_user

DEMO = (
    ("farmer_demo", Role.FARMER, "Demo farmer"),
    ("centre_demo", Role.CENTRE, "Demo researcher"),
    ("kshetra_admin", Role.ADMIN, "Kshetra admin"),
)


def add_demo_users() -> None:
    settings = get_settings()
    if not settings.is_local:
        raise SystemExit("demo users are for APP_ENV=local only")
    deps = make_deps(settings)
    for username, role, name in DEMO:
        try:
            _, password = add_user(deps, None, username, name, role, "en", None)
            print(f"{username} {password}")
        except NameTaken:
            print(f"{username} exists already", file=sys.stderr)


def openapi_text() -> str:
    settings = Settings(
        app_env=Env.LOCAL,
        app_base_url="http://localhost",
        database_host="unused",
        database_user="unused",
        csrf_secret=SecretStr("unused" * 6),
        local_data_key=SecretStr("dW51c2Vk" * 4),
    )
    text = json.dumps(create_app(settings, make_deps(settings)).openapi(), indent=1)
    return text + "\n"


def write_openapi(file: Path) -> None:
    file.write_text(openapi_text())


def main() -> None:
    parser = argparse.ArgumentParser(prog="kshetra.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add-user", help="make an account; prints its first password once")
    add.add_argument("username")
    add.add_argument("role", type=Role, choices=list(Role))
    add.add_argument("display_name")
    add.add_argument("--language", choices=["en", "hi"], default="en")
    commands.add_parser("demo-users", help="one account of each kind, on your own machine")
    write = commands.add_parser("write-openapi", help="the API description the website uses")
    write.add_argument("file", type=Path)
    args = parser.parse_args()
    if args.command == "write-openapi":
        write_openapi(args.file)
        return
    if args.command == "demo-users":
        add_demo_users()
        return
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
