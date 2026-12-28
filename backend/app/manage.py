"""Recovery tool: python -m app.manage reset-password <login>"""
import secrets
import sys

from .config import Settings
from .db import Database, hash_password


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[1] != "reset-password":
        sys.exit(__doc__)
    db = Database(Settings().data_dir)
    user = db.user_by_name(sys.argv[2])
    if not user:
        sys.exit("User not found")
    password = secrets.token_urlsafe(12)
    db.update_user(user["id"], password=hash_password(password), active=1, must_change=1)
    db.delete_user_sessions(user["id"])
    print(f"New temporary password for {user['username']}: {password}")


if __name__ == "__main__":
    main()
