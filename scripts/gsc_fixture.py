"""Validate one external-links CSV offline and write a synthetic regression fixture."""
import argparse
import csv
import json
from pathlib import Path
import tempfile

if __package__:
    from . import gsc
else:
    import gsc

SITE = "site.example"
LABELS = {gsc.key(label): label for labels in gsc.LABELS.values() for label in labels}


def convert(site, source, output):
    """Never copy raw cells. Check the synthetic graph before creating output."""
    observed = gsc.load(site, [source])
    if not observed["rows"]:
        raise ValueError("empty sample")
    with source.open("rb") as file:
        bom = file.read(3) == b"\xef\xbb\xbf"
    encoding = "utf-8-sig" if bom else "utf-8"
    with source.open(encoding=encoding, newline="") as file:
        sep = max((",", "\t", ";"), key=file.readline().count)
        file.seek(0)
        header = next(csv.reader(file, delimiter=sep, strict=True))
    roles = gsc.columns(header)
    safe_header = [LABELS.get(gsc.key(name), "Ignored") for name in header]
    names, pages = {}, {}

    def publisher(name):
        name = gsc.domain(name)
        return names.setdefault(name, f"ref{len(names) + 1}.example")

    def page(url):
        host = gsc.checked_url(url)
        base = SITE if host == observed["site"] else publisher(host)
        return pages.setdefault(url, f"https://{base}/page-{len(pages) + 1}")

    rows = list(gsc.table(source))
    totals = sorted({int(r["incoming"].replace(",", "")) for r in rows
                     if r.get("incoming") and r["incoming"].replace(",", "").isascii()
                     and r["incoming"].replace(",", "").isdigit()})
    ranks = {n: 1001 + i for i, n in enumerate(totals)}
    with tempfile.TemporaryDirectory() as work:
        fixture = Path(work) / "links.csv"
        with fixture.open("x", encoding=encoding, newline="") as stream:
            writer = csv.writer(stream, delimiter=sep)
            writer.writerow(safe_header)
            for row in rows:
                cells = [""] * len(header)
                for role, index in roles.items():
                    value = row.get(role)
                    if value is None:
                        # A localized row-count column was dropped by gsc.table.
                        cells[index] = "1"
                    elif not value:
                        continue
                    elif role == "domain":
                        cells[index] = (f"https://{publisher(gsc.checked_url(value))}/"
                                        if "://" in value else publisher(value))
                    elif role == "incoming":
                        digits = value.replace(",", "")
                        if digits.isascii() and digits.isdigit():
                            count = ranks[int(digits)]
                            cells[index] = f"{count:,}" if "," in value else str(count)
                    else:
                        cells[index] = page(value)
                writer.writerow(cells)
        replay = gsc.load(SITE, [fixture])
        expected = {
            "site": SITE, "coverage": observed["coverage"], "rows": observed["rows"],
            "sources": sorted(page(x) for x in observed["sources"]),
            "targets": sorted(page(x) for x in observed["targets"]),
            "existing": sorted(publisher(x) for x in observed["existing"]),
            "incoming_links": {page(url): ranks[n] for url, n in observed["incoming_links"].items()},
            "links": sorted((dict(source_url=page(pair["source_url"]), target_url=page(pair["target_url"]))
                             for pair in observed["links"]), key=lambda x: (x["source_url"], x["target_url"])),
        }
        if any(replay[key] != value for key, value in expected.items()):
            raise ValueError("round-trip mismatch")
        with output.open("xb") as dest:
            dest.write(fixture.read_bytes())
    return {"site": SITE, "rows": replay["rows"], "coverage": replay["coverage"],
            "round_trip": True}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--site", required=True)
    cli.add_argument("source", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(convert(args.site, args.source, args.output)))
    except (OSError, ValueError, csv.Error, StopIteration):
        cli.error("check the site, supported CSV format, round trip and unused output path")


if __name__ == "__main__":
    main()
