"""One table of who may do what. Anything that is not listed is refused."""

from __future__ import annotations

from kshetra.domain.types import Role, User

ANYONE = frozenset(Role)
STAFF = frozenset({Role.CENTRE, Role.ADMIN})
ADMIN = frozenset({Role.ADMIN})

# action: (roles that may do it, whether the item must be the user's own)
RULES: dict[str, tuple[frozenset[Role], bool]] = {
    "field.create": (ANYONE, False),
    "field.change": (ANYONE, True),
    "field.share": (ANYONE, True),
    "prediction.request": (ANYONE, True),
    "sample.add": (frozenset({Role.CENTRE}), False),
    "sample.compare": (frozenset({Role.CENTRE}), False),
    "crop.sources": (STAFF, False),
    "crop.propose": (STAFF, False),
    "crop.approve": (ADMIN, False),
    "user.manage": (ADMIN, False),
    "system.view": (ADMIN, False),
}


def can(user: User, action: str, owner: object = None) -> bool:
    """`owner` is the item's owner ID, needed for actions on one's own items."""
    if user.disabled or action not in RULES:
        return False
    roles, own = RULES[action]
    return user.role in roles and (not own or owner == user.id)
