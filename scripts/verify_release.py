"""Check saved live samples against the installed skill without network requests."""
import argparse
from pathlib import Path

if __package__:
    from . import research
else:
    import research


def verify(folders):
    if len(folders) != 2:
        raise ValueError("supply English and Korean output directories")
    build = research.fingerprint()
    runs = [research.verify_saved(folder) for folder in folders]
    if {r["language"] for r in runs} != {"en", "ko"} or len({r["site"] for r in runs}) != 2:
        raise ValueError("need distinct domains and both languages")
    for run in runs:
        if run["build"] != build:
            raise ValueError("installed code or guidance has changed since the run")
        if not run["audit"] or not any(p.get("checked_at") for p in run["audit"]["pages"]):
            raise ValueError("missing live source observations")
        if not run["recovery"] or not run["recovery"]["destinations"] or not run["sitemaps"] or not run["ideas"]:
            raise ValueError("insufficient sample for release review")
    return build


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs=2, type=Path)
    args = parser.parse_args()
    try:
        print(verify(args.folders))
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        parser.error("check both reports, sample coverage, languages and installed build")
