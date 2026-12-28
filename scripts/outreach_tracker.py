"""Record manual outreach milestones locally. No messaging or network access."""

import argparse
from contextlib import contextmanager
from datetime import date as calendar_date
import json
import os
from pathlib import Path
import sqlite3

if __package__:
    from .prospects import domain as normalize
else:
    from prospects import domain as normalize


EVENTS = {"draft": "drafts", "sent": "sent", "replied": "replies", "opt_out": "opt_outs"}


def checked_date(value):
    if not isinstance(value, str) or calendar_date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return value


@contextmanager
def database(root, *, write=False):
    path = Path(root).resolve() / "outreach.sqlite3"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("invalid outreach database path")
    if not path.exists():
        if not write:
            yield None
            return
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            if path.is_symlink() or not path.is_file():
                raise ValueError("invalid outreach database path")
    mode = "rw" if write else "ro"
    conn = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)
    try:
        with conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            if write:
                conn.execute("""CREATE TABLE IF NOT EXISTS events (
                    domain TEXT NOT NULL, event TEXT NOT NULL, day TEXT NOT NULL,
                    PRIMARY KEY (domain, event))""")
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def record(root, domain, event, date):
    """Advance a domain's initial outreach once per milestone, with permanent suppression."""
    name = normalize(domain)
    day = checked_date(date)
    if event not in EVENTS:
        raise ValueError("unknown event")
    with database(root, write=True) as conn:
        history = dict(conn.execute("SELECT event,day FROM events WHERE domain=?", (name,)))
        parents = [".".join(name.split(".")[i:]) for i in range(1, name.count("."))]
        if event != "opt_out" and any(conn.execute(
                "SELECT 1 FROM events WHERE domain=? AND event='opt_out'", (parent,)
                ).fetchone() for parent in parents):
            raise ValueError("parent domain opted out")
        if "opt_out" in history:
            raise ValueError("domain opted out")
        if event in history or (event == "draft" and history):
            raise ValueError("duplicate outreach milestone")
        if event != "opt_out" and day < max(history.values(), default=""):
            raise ValueError("event predates recorded history")
        if event == "replied" and "sent" not in history:
            raise ValueError("record the actual send before a reply")
        conn.execute("INSERT INTO events (domain,event,day) VALUES (?,?,?)", (name, event, day))
    return {"domain": name, "event": event, "date": day}


def blocked(root):
    """Suppress every previously seen domain from new prospecting, including drafts."""
    with database(root) as conn:
        if conn is None:
            return set()
        return {row[0] for row in conn.execute("SELECT DISTINCT domain FROM events")}


def history(root):
    with database(root) as conn:
        if conn is None:
            return []
        rows = conn.execute("SELECT domain,event,day FROM events ORDER BY day,rowid")
        return [dict(domain=name, event=event, date=day) for name, event, day in rows]


def summary(root, start, end):
    if checked_date(start) > checked_date(end):
        raise ValueError("end date precedes start date")
    totals = dict.fromkeys(EVENTS.values(), 0)
    with database(root) as conn:
        if conn is not None:
            rows = conn.execute("""SELECT event,COUNT(*) FROM events
                WHERE day BETWEEN ? AND ? GROUP BY event""", (start, end))
            for event, count in rows:
                totals[EVENTS[event]] = count
        recorded = conn is not None and bool(conn.execute("SELECT 1 FROM events LIMIT 1").fetchone())
        return {"recorded": recorded, **totals}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="existing private project directory")
    commands = cli.add_subparsers(dest="command", required=True)
    add = commands.add_parser("record")
    add.add_argument("domain")
    add.add_argument("event", choices=EVENTS)
    add.add_argument("--date", required=True, help="YYYY-MM-DD")
    report = commands.add_parser("summary")
    report.add_argument("start")
    report.add_argument("end")
    commands.add_parser("list")
    args = cli.parse_args()
    try:
        if args.command == "record":
            result = record(args.root, args.domain, args.event, args.date)
        elif args.command == "summary":
            result = summary(args.root, args.start, args.end)
        else:
            result = history(args.root)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, sqlite3.Error) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
