"""Record manual outreach milestones locally. No messaging or network access."""

import argparse
from contextlib import contextmanager
from datetime import date as calendar_date
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

if __package__:
    from .prospects import domain as normalize
else:
    from prospects import domain as normalize


EVENTS = {"draft": "drafts", "sent": "sent", "replied": "replies", "opt_out": "opt_outs"}
DIRECTORY_STATES = ("unknown", "pending", "published")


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
                conn.execute("""CREATE TABLE IF NOT EXISTS directories (
                    domain TEXT NOT NULL, status TEXT NOT NULL, day TEXT NOT NULL,
                    url TEXT, rel TEXT)""")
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
        if event != "opt_out":
            check_opt_out(conn, name)
        elif "opt_out" in history:
            raise ValueError("domain opted out")
        if event == "draft" and conn.execute(
                "SELECT 1 FROM directories WHERE domain=?", (name,)).fetchone():
            raise ValueError("directory already tracked")
        if event in history or (event == "draft" and history):
            raise ValueError("duplicate outreach milestone")
        if event != "opt_out" and day < max(history.values(), default=""):
            raise ValueError("event predates recorded history")
        if event == "replied" and "sent" not in history:
            raise ValueError("record the actual send before a reply")
        conn.execute("INSERT INTO events (domain,event,day) VALUES (?,?,?)", (name, event, day))
    return {"domain": name, "event": event, "date": day}


def check_opt_out(conn, name):
    labels = name.split(".")
    for i in range(len(labels) - 1):
        if conn.execute("SELECT 1 FROM events WHERE domain=? AND event='opt_out'",
                        (".".join(labels[i:]),)).fetchone():
            raise ValueError("domain opted out")


def directory(root, domain, status, date, *, url=None, rel=None):
    """Record observed listing progress without assuming publication implies a link."""
    name = normalize(domain)
    day = checked_date(date)
    if status not in DIRECTORY_STATES:
        raise ValueError("invalid directory status")
    if status == "published":
        page = urlsplit(url or "")
        if (page.scheme != "https" or not page.hostname or page.netloc != page.hostname
                or normalize(page.hostname) != name or "?" in url or "#" in url
                or any(c.isspace() or not c.isprintable() for c in url)):
            raise ValueError("expected a public HTTPS listing URL on the directory domain")
    elif url is not None or rel is not None:
        raise ValueError("only published listings can include public link evidence")
    if rel is not None:
        tokens = sorted(set(rel.lower().split()))
        if not all(re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", token) for token in tokens):
            raise ValueError("expected space-separated rel tokens")
        rel = " ".join(tokens)
    with database(root, write=True) as conn:
        check_opt_out(conn, name)
        last = conn.execute("""SELECT status,day,url,rel FROM directories
            WHERE domain=? ORDER BY rowid DESC LIMIT 1""", (name,)).fetchone()
        if last:
            if day < last[1] or DIRECTORY_STATES.index(status) < DIRECTORY_STATES.index(last[0]):
                raise ValueError("directory history cannot go backwards")
            if (status, url, rel) == (last[0], last[2], last[3]):
                raise ValueError("duplicate directory record")
        conn.execute("INSERT INTO directories (domain,status,day,url,rel) VALUES (?,?,?,?,?)",
                     (name, status, day, url, rel))
    return listing(name, status, day, url, rel)


def listing(domain, status, day, url, rel):
    return dict(domain=domain, status=status, date=day, url=url,
                rel=None if rel is None else rel.split())


def has_directories(conn):
    # A read of an older project must not upgrade or create its database.
    return conn is not None and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='directories'").fetchone()


def directories(root):
    with database(root) as conn:
        if not has_directories(conn):
            return []
        rows = conn.execute("SELECT domain,status,day,url,rel FROM directories ORDER BY day,rowid")
        return [listing(*row) for row in rows]


def blocked(root):
    """Suppress every previously seen domain from new prospecting, including drafts."""
    with database(root) as conn:
        if conn is None:
            return set()
        domains = {row[0] for row in conn.execute("SELECT DISTINCT domain FROM events")}
        if has_directories(conn):
            domains.update(row[0] for row in conn.execute("SELECT DISTINCT domain FROM directories"))
        return domains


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
    add_dir = commands.add_parser("directory", help="record a manual directory observation")
    add_dir.add_argument("domain")
    add_dir.add_argument("status", choices=DIRECTORY_STATES)
    add_dir.add_argument("--date", required=True, help="YYYY-MM-DD")
    add_dir.add_argument("--url", help="public listing URL for a published entry")
    add_dir.add_argument("--rel", help="observed link rel tokens, or an empty string for none")
    commands.add_parser("directories", help="list directory history")
    args = cli.parse_args()
    try:
        if args.command == "record":
            result = record(args.root, args.domain, args.event, args.date)
        elif args.command == "directory":
            result = directory(args.root, args.domain, args.status, args.date, url=args.url, rel=args.rel)
        elif args.command == "directories":
            result = directories(args.root)
        elif args.command == "summary":
            result = summary(args.root, args.start, args.end)
        else:
            result = history(args.root)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, sqlite3.Error) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
