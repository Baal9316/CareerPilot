"""Create the CareerPilot database at settings.DATABASE_PATH.

Usage::

    python scripts/init_db.py

Prints the database path and the list of tables it contains.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

# Allow running as ``python scripts/init_db.py`` (sys.path[0] = scripts/).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from careerpilot.config import load_settings  # noqa: E402
from careerpilot.db import init_db  # noqa: E402


def main() -> int:
    """Initialize the database and print its path and table list."""
    db_path = Path(load_settings().database_path)
    init_db(db_path)
    print(f"Database created at: {db_path.absolute()}")
    connection = sqlite3.connect(db_path)
    try:
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            )
        ]
    finally:
        connection.close()
    print("Tables: " + ", ".join(tables))
    return 0


if __name__ == "__main__":
    sys.exit(main())
