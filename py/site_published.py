"""Write docs/published.md: a freshness table across every dataset, then one
table per product listing every dataset and the URL of each published form.

Run by Quarto before rendering the site (project pre-render in
docs/_quarto.yml). Reads products/*/product.json and datasets.tsv, and
docs/_freshness.json where it exists; no network access. A product without
"public_base" in product.json is listed without URLs.

The freshness table joins two kinds of field. Declared facts come from the
datasets.tsv columns update_model, upstream_cadence, bytes_owner,
bytes_at and owner. Computed values (index extent, upstream extent, stale files, build
record) come from docs/_freshness.json, written weekly by
mdsumner/bowerbird-byterefs (freshness/freshness.py) and fetched by the
Pages workflow before the render. Without it the computed columns are empty.
"""

import csv
import datetime
import json
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "published.md"
FRESHNESS = ROOT / "docs" / "_freshness.json"
FRESHNESS_SRC = "https://github.com/mdsumner/bowerbird-byterefs/releases/download/freshness/freshness.json"
CHECKS = ROOT / "docs" / "_checks.json"
CHECKS_SRC = "https://github.com/mdsumner/raad.virtualize/releases/download/published-check/report.json"

# form label, path under <public_base>/<dataset>/
FORMS = [
    ("mdim VRT", "mdim.vrt"),
    ("kerchunk", "kerchunk/"),
    ("Icechunk", "icechunk/"),
    ("flat refs", "flat/"),
    ("grist", "grist/catalog.parquet"),
    ("STAC", "stac/collection.json"),
]


def rows(tsv):
    with open(tsv, newline="") as f:
        lines = [ln for ln in f if ln.strip() and not ln.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t"))


def ymd(v):
    """YYYYMMDD or YYYYMM (or an ISO time) as YYYY-MM-DD or YYYY-MM."""
    if not v:
        return ""
    v = str(v).replace("-", "")[:8]
    return f"{v[:4]}-{v[4:6]}-{v[6:8]}" if len(v) == 8 else f"{v[:4]}-{v[4:6]}"


def behind(index_to, upstream_to):
    """Days from the index's last date to the upstream's, both daily."""
    a, b = (str(x or "").replace("-", "")[:8] for x in (index_to, upstream_to))
    if len(a) != 8 or len(b) != 8:
        return ""
    d = (datetime.date(int(b[:4]), int(b[4:6]), int(b[6:])) - datetime.date(int(a[:4]), int(a[4:6]), int(a[6:]))).days
    return f"{d} d" if d > 0 else "0"


def freshness(products):
    """The freshness section: declared facts and computed values per dataset."""
    comp = json.loads(FRESHNESS.read_text()) if FRESHNESS.exists() else None
    out = ["## Freshness {#freshness}", "",
           "Each store runs on three clocks: the publisher adds or rewrites files"
           " (upstream), the aad-filelist corpus lists them (weekly), and the store is"
           " rebuilt (by hand, today). *Update model* states what a new upstream file"
           " does to a store: `fixed` (the sources never change; a new release is a"
           " new dataset), `append` (new files only), `append-rewrite` (new files, and"
           " the newest are rewritten in place for a while, so the dataset config"
           " holds those days back) or `rewrite` (files rewritten in place at any"
           " time). *Index to* is the last date in the published store, *upstream to*"
           " the last date the corpus lists for the same files, and *stale* the"
           " referenced files the corpus lists with another size or ETag, or no"
           " longer lists: their byte references are wrong.", "",
           "*Owner* is `research` (the research team builds and publishes the"
           " store), `production` (the production team does, from its product"
           " repo) or `designated` (research today; decided on 2026-11-22 to move to"
           " production). A designated store moves when it passes four criteria:"
           " metadata declared in the store (CRS, units, attributes), codecs that a"
           " GDAL release, xarray and R all read, a settled shape (grouping), and a"
           " frozen backlog, so that ongoing work is appends from public URLs.", ""]
    if comp:
        out += [f"Computed {ymd(comp.get('generated'))} from the corpus run"
                f" `{comp.get('corpus_run')}` ([freshness.json]({FRESHNESS_SRC})).", ""]
    else:
        out += ["Computed values are not available in this build of the site.", ""]
    out += ["| Dataset | Owner | Update model | Upstream cadence | Bytes | Index to | Upstream to | Behind | Stale | Build record |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for prod, rows in products:
        for r in rows:
            c = (comp or {}).get("datasets", {}).get(r["dataset"], {})
            ix, up, st = c.get("index") or {}, c.get("upstream") or {}, c.get("stale")
            owner, at = r.get("bytes_owner") or "", r.get("bytes_at") or ""
            idx_to = ix.get("interval_end")
            up_to = up.get("newest_date") if r.get("update_model", "").startswith("append") else None
            stale = "" if not c else ("not in corpus" if st is None else str(st["changed"] + st["removed"]))
            rec = "" if not c else ("yes" if ix.get("build_record") else "no")
            out.append(f"| [`{r['dataset']}`](#{r['dataset']}) | {r.get('owner', '')} | {r.get('update_model', '')} |"
                       f" {r.get('upstream_cadence', '')} | {f'[{owner}]({at})' if at else owner} |"
                       f" {ymd(idx_to)} | {ymd(up_to)} | {behind(idx_to, up_to) if up_to else ''} |"
                       f" {stale} | {rec} |")
    return out + [""]


def checks(products):
    """The published check section: the weekly read-only check of every
    published dataset (.github/workflows/published-check.yml)."""
    rep = json.loads(CHECKS.read_text()) if CHECKS.exists() else None
    out = ["## Published check {#check}", "",
           "Each week every dataset is checked as a reader finds it, with no"
           " credentials: `py/check_published.py` fetches the published plan, store"
           " and refs and runs `py/verify.py --published`, which compares windows"
           " read through each published form with GDAL on the source files, read"
           " where the published GDAL form points. *Result* is `pass` (every"
           " compared window agrees), `partial` (no window differs, but some were"
           " not compared because the check could not read their sources), `FAIL`"
           " or `unreadable` (the published files could not be fetched).", ""]
    if not rep:
        return out + ["The check report is not available in this build of the site.", ""]
    out += [f"Checked {ymd(rep.get('generated'))} ([report.json]({CHECKS_SRC})).", "",
            "| Dataset | Result | Windows | Assertions | Built from | Viewer link | Checked |",
            "|---|---|---|---|---|---|---|"]
    by = {r["dataset"]: r for r in rep.get("datasets", [])}
    for prod, rows_ in products:
        for r in rows_:
            c = by.get(r["dataset"])
            if not c:
                out.append(f"| [`{r['dataset']}`](#{r['dataset']}) | not checked | | | | | |")
                continue
            v, s = c.get("verify") or {}, c.get("store") or {}
            win = (f"{v.get('same', 0)} same, {v.get('different', 0)} different"
                   + (f", {v['unchecked_windows']} not compared" if v.get("unchecked_windows") else "")) if v else ""
            built = " ".join(s.get("generator", "").split()[-1:])
            out.append(f"| [`{r['dataset']}`](#{r['dataset']}) | {c.get('status', '')} | {win} |"
                       f" {s.get('assertions', '')} | {f'`{built}`' if built else ''} {ymd(s.get('created'))} |"
                       f" {'yes' if (c.get('stac') or {}).get('viewer_link') else 'no'} | {ymd(c.get('checked_at'))} |")
    return out + [""]


def main():
    out = [
        "---",
        'title: "Datasets"',
        "---",
        "",
        "<!-- generated by py/site_published.py from products/*/; do not edit -->",
        "",
        "Datasets as listed in `products/*/datasets.tsv`;",
        "`catalog.sh products/<product> config/source-coop.sh check` confirms",
        "that each one is published. All forms of a dataset are rendered from",
        "one byte-reference store and read the same source files; which",
        "readers open which form is on the [Readers](readers.qmd) page.",
        "",
    ]
    products = [(json.loads(pj.read_text()), rows(pj.parent / "datasets.tsv"))
                 for pj in sorted(ROOT.glob("products/*/product.json"))]
    out += freshness(products)
    out += checks(products)
    for pj in sorted(ROOT.glob("products/*/product.json")):
        prod = json.loads(pj.read_text())
        base = prod.get("public_base", "").rstrip("/")
        # anchors: #<group> on the heading, #<dataset> on each row (linked
        # from the READMEs that catalog.py publishes)
        out += [f"## {prod.get('title', prod['id'])} {{#{pj.parent.name}}}", "",
                prod.get("description", ""), ""]
        if base:
            out += [f"Base: `{base}/<dataset>/`", ""]
        # Map: docs/viewer (one field in the array's own CRS, from the STAC
        # collection); it says why when a dataset cannot be drawn
        head = "| Dataset | Title |" + "".join(f" {f} |" for f, _ in FORMS) + " Map |"
        out += [head, "|---|---|" + "---|" * len(FORMS) + "---|"]
        for r in rows(pj.parent / "datasets.tsv"):
            ds = r["dataset"]
            cells = "".join(f" [{f}]({base}/{ds}/{p}) |" if base else " |" for f, p in FORMS)
            coll = urllib.parse.quote(f"{base}/{ds}/stac/collection.json", safe="")
            cells += f" [view](viewer/index.html?collection={coll}) |" if base else " |"
            out.append(f"| [`{ds}`]{{#{ds}}} | {r['title']} |{cells}")
        out.append("")
    OUT.write_text("\n".join(out))
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
