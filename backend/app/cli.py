"""Maintenance CLI.

    python -m app.cli migrate        # apply pending SQL migrations
    python -m app.cli reset-demo     # delete every judge demo workspace (kind=demo) and its files
    python -m app.cli status         # print readiness summary
"""
from __future__ import annotations

import sys

from . import storage
from .config import get_settings
from .db import connect, migrate, rows, schema_version


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    s = get_settings()
    conn = connect()
    if cmd == "migrate":
        done = migrate(conn)
        print(f"[{s.env}] {s.db_path}: applied {done or 'nothing'}; schema={schema_version(conn)}")
    elif cmd == "reset-demo":
        migrate(conn)
        demos = rows(conn, "SELECT id, demo_code FROM workspaces WHERE kind='demo'")
        for d in demos:
            conn.execute("DELETE FROM workspaces WHERE id=?", (d["id"],))  # cascades to every table
            storage.remove_workspace_files(d["id"])
        print(f"[{s.env}] removed {len(demos)} demo workspace(s): {', '.join(d['demo_code'] or d['id'] for d in demos) or '-'}")
    elif cmd == "status":
        print(f"env={s.env} db={s.db_path} schema={schema_version(conn)} data={s.data_dir}")
    else:
        print(__doc__)
        sys.exit(2)


if __name__ == "__main__":
    main()
