"""Create a private site workspace or inspect its saved profile and runs."""
import argparse
from datetime import date
from decimal import InvalidOperation
from itertools import combinations
import json
from pathlib import Path

if __package__:
    from . import plan
    from .prospects import domain, domains, require, scope_match
    from .audit import host
else:
    import plan
    from prospects import domain, domains, require, scope_match
    from audit import host


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, obj):
    with path.open("x", encoding="utf-8") as file:
        json.dump(obj, file, ensure_ascii=False, allow_nan=False, indent=2)
        file.write("\n")


def readiness(config):
    """Optional publisher fit heuristic. Never convert third-party scores to DR."""
    value = config.get("ahrefs_dr")
    if value is None:
        return "unmeasured"
    require(type(value) in (int, float) and 0 <= value <= 100, "invalid Ahrefs DR")
    return "build resources" if value < 10 else "citation" if value < 20 else "contribution"


def validate(config):
    require(isinstance(config, dict), "profile must be an object")
    readiness(config)
    require(type(config.get("use_dr_grid", False)) is bool, "use_dr_grid must be boolean")
    site = host(config["site"])
    rivals = sorted(domains(config.get("competitors", [])))
    require(len(rivals) <= 10, "provide at most 10 competitors")
    for a, b in combinations([domain(site), *rivals], 2):
        require(not scope_match(a, [b]) and not scope_match(b, [a]), "overlapping domains")
    known = sorted(set(domains(config.get("existing", []))))
    for field in ("keywords", "pages", "resources"):
        items = config.get(field, [])
        require(isinstance(items, list) and all(isinstance(x, str) for x in items),
                f"{field} must be a list of strings")
    return {**config, "site": site, "competitors": rivals, "existing": known}


def init(root, profile):
    config = validate(profile)
    root = root.resolve()
    require(not root.is_relative_to(Path(__file__).resolve().parents[1]),
            "choose a private location outside the skill")
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / "runs").mkdir(mode=0o700)
    save(root / "config.json", config)
    return config


def history(root):
    folder = root / "runs"
    return sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")
                  and (p / "run.json").is_file() and date.fromisoformat(p.name).isoformat() == p.name)


def recheck(root, config):
    """Collect historical audit sources, including those last seen as unknown."""
    pages = {}
    for folder in reversed(history(root)):
        snapshot = read(folder / "run.json")
        require(snapshot["site"] == config["site"], "site mismatch")
        for page in (snapshot.get("audit") or {}).get("pages", []):
            pages.setdefault(page["url"], None)
            if pages[page["url"]] is None and page["state"] != "unknown":
                pages[page["url"]] = page["state"] == "live"
    require(pages, "no previously audited URLs")
    return {**{k: config[k] for k in ("site", "brand", "keywords") if k in config},
            "pages": [{"url": k, "prior_live": bool(v)} for k, v in sorted(pages.items())]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init").add_argument("profile", type=Path)
    commands.add_parser("show")
    commands.add_parser("recheck")
    quote = commands.add_parser("plan")
    quote.add_argument("--provider", choices=["seranking", "dataforseo"], required=True)
    quote.add_argument("--limit", type=int, required=True)
    for name in ("fee", "rate", "budget"):
        quote.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        config = (init(args.root, read(args.profile)) if args.command == "init"
                  else validate(read(args.root / "config.json")))
        if args.command == "recheck":
            output = recheck(args.root, config)
        elif args.command == "plan":
            output = plan.plan(config["site"], config["competitors"], args.limit, args.fee,
                               args.rate, args.budget, args.provider)
        else:
            output = {"config": config, "readiness": readiness(config), "runs": [p.name for p in history(args.root)]}
        print(json.dumps(output, indent=2))
    except (OSError, TypeError, ValueError, KeyError, InvalidOperation) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
