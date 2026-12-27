"""Staff accounts and starting data.

  python -m app.manage add-staff --role reviewer --login asha --speciality entomology
  python -m app.manage add-staff --role reviewer --login demo --speciality "practice" --practice
  python -m app.manage load-sources
"""
import argparse
import getpass
import json
import os
import secrets
from datetime import date
from pathlib import Path

from sqlalchemy import select

from .db import SessionLocal
from .models import SourcePassage, User
from .security import hash_password, random_code


def add_staff(args):
    password = os.environ.get("STAFF_PASSWORD") or getpass.getpass("Password (leave empty to make one): ")
    made = not password
    password = password or secrets.token_urlsafe(12)
    if len(password) < 10:
        raise SystemExit("Use at least 10 characters.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.login == args.login.lower())):
            raise SystemExit("That login already exists.")
        user = User(role=args.role, code=("R-" if args.role == "reviewer" else "C-") + random_code(5),
                    login=args.login.lower(), password_hash=hash_password(password), language="en",
                    speciality=args.speciality, is_practice=args.practice)
        db.add(user)
        db.commit()
        print(f"Added {args.role} {user.code}, login {user.login}" + (f", password {password}" if made else ""))


def load_sources(_):
    rows = json.loads((Path(__file__).parent / "sources.json").read_text())
    with SessionLocal() as db:
        for row in rows:
            row["checked_on"] = date.fromisoformat(row["checked_on"])
            old = db.scalar(select(SourcePassage).where(SourcePassage.key == row["key"]))
            if not old:
                db.add(SourcePassage(**row))
        db.commit()
    print(f"{len(rows)} passages in the list. A curator has to approve each one before reviewers see it.")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(required=True)
    a = sub.add_parser("add-staff")
    a.add_argument("--role", choices=["reviewer", "curator"], required=True)
    a.add_argument("--login", required=True)
    a.add_argument("--speciality")
    a.add_argument("--practice", action="store_true", help="only sees practice cases; reviews are labelled practice")
    a.set_defaults(run=add_staff)
    sub.add_parser("load-sources").set_defaults(run=load_sources)
    args = p.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
