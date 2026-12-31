"""Who sees and may change which sources and stations.

A source without an owner is common (made by editors and administrators). A source with an
owner is personal. Addresses added by a listener are only ever opened on the public internet.
"""
from .db import Database
from .errors import AppError
from .store import Store


def is_editor(user: dict) -> bool:
    return user["role"] in ("admin", "editor")


def can_see(source: dict, user: dict) -> bool:
    return source.get("owner") in (None, user["id"])


def can_edit(source: dict, user: dict) -> bool:
    return source.get("owner") == user["id"] or (source.get("owner") is None and is_editor(user))


def restricted(source: dict, db: Database) -> bool:
    """True when the server must not open local network addresses for this source."""
    if source.get("owner") is None:
        return False
    owner = db.user(source["owner"])
    return not owner or not is_editor(owner)


def station_for(store: Store, db: Database, station_id: str, user: dict) -> tuple[dict, dict]:
    """A station this user may use, with its source.

    Visible sources, and personal stations that someone shares with the user as a favorite.
    """
    station = store.index.get(station_id)
    if station:
        source = store.owner[station_id]
        if can_see(source, user) or any(
            other["id"] == source["owner"] and station_id in db.favorites(other["id"])
            for other in db.shared_with(user["id"])
        ):
            return station, source
    raise AppError("station_not_found", 404)
