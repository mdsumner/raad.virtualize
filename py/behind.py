"""behind.py -- a published store against its upstream listing now (production
jobs, increment 3; docs/production.md).

Compares the sources a config lists now (run.sh sources: sources.txt, and
sources.meta.tsv where the lister writes one) with the sources table of the
published store.sqlite. Both sides are compared as public URLs: the store's
`public` remap rules are applied to each, so a date read from a mirror in one
build and from the server in the next is the same source.

- new: listed now, not in the store (the store is behind)
- gone: in the store, not listed now (removed or renamed upstream)
- changed: in both, with a different size (the listing's sources.meta.tsv
  against the store's recorded size), so the byte references are stale

Decision: `current` when all three are empty, else `rebuild`. Writes the
result as JSON (--out) and prints a summary line.

  python py/behind.py --store store.sqlite --listing sources.txt [--meta sources.meta.tsv] --out behind.json
"""
import argparse
import csv
import json
import re
import sqlite3
import sys


def public_rules(con):
    cols = [c[1] for c in con.execute("PRAGMA table_info(remap)")]
    rows = [dict(zip(cols, r)) for r in con.execute("SELECT * FROM remap")]
    # longest prefix first, as the render applies them
    return sorted(((r["prefix"], r["replacement"]) for r in rows if r["target"] == "public"),
                  key=lambda pr: -len(pr[0]))


def public(path, rules):
    for p, r in rules:
        if path.startswith(p):
            return r + path[len(p):]
    return path


# YYYYMM or YYYYMMDD, and a time HHMMSS after a full date (GHRSST MUR names
# start 20261209090000-JPL-...); the time is not part of the date read
DATE = re.compile(r"(?<![0-9])((?:19|20)[0-9]{2})(0[1-9]|1[0-2])"
                  r"(?:([0-3][0-9])(?:[0-2][0-9][0-5][0-9][0-5][0-9])?)?(?![0-9])")


def newest_date(paths):
    """The latest YYYYMM[DD] in the file names, as YYYY-MM[-DD], or None."""
    best = None
    for p in paths:
        for m in DATE.finditer(p.rsplit("/", 1)[-1]):
            d = m.group(1) + m.group(2) + (m.group(3) or "")
            if best is None or d > best:
                best = d
    if best is None:
        return None
    return f"{best[:4]}-{best[4:6]}" + (f"-{best[6:]}" if len(best) == 8 else "")


def meta_sizes(path, rules):
    """{public url: size} from a sources.meta.tsv, where it has both columns."""
    out = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            src = r.get("source") or r.get("path") or r.get("url")
            size = r.get("size")
            if src and size not in (None, "", "NA"):
                try:
                    out[public(src, rules)] = int(float(size))
                except ValueError:
                    pass
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--store", required=True, help="the published store.sqlite")
    ap.add_argument("--listing", required=True, help="sources.txt from run.sh sources")
    ap.add_argument("--meta", help="sources.meta.tsv from the same listing, if any")
    ap.add_argument("--out", help="write the result here as JSON")
    a = ap.parse_args()
    con = sqlite3.connect(a.store)
    rules = public_rules(con)
    stored = {public(s, rules): size for s, size in con.execute("SELECT source, size FROM sources")}
    listed = [public(s.strip(), rules) for s in open(a.listing) if s.strip()]
    lset = set(listed)
    new = sorted(lset - set(stored))
    gone = sorted(set(stored) - lset)
    changed = []
    if a.meta:
        sizes = meta_sizes(a.meta, rules)
        changed = sorted(s for s in lset & set(stored)
                         if s in sizes and stored[s] is not None and int(stored[s]) != sizes[s])
    res = {"listed": len(lset), "published": len(stored), "new": len(new), "gone": len(gone),
           "changed": len(changed), "newest_listed": newest_date(lset), "newest_published": newest_date(stored),
           "sizes_compared": bool(a.meta), "decision": "current" if not (new or gone or changed) else "rebuild",
           "examples": {"new": new[:5], "gone": gone[:5], "changed": changed[:5]}}
    if a.out:
        json.dump(res, open(a.out, "w"), indent=1)
    print(f"behind: {res['decision']}: {res['listed']} listed, {res['published']} published; "
          f"{res['new']} new, {res['gone']} gone, {res['changed']} changed"
          f" (newest listed {res['newest_listed']}, published {res['newest_published']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
