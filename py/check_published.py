"""check_published.py -- read-only check of published datasets (production
jobs, increment 2; docs/production.md).

For each dataset in products/*/datasets.tsv, at <public_base>/<dataset>/ of
its product.json:

- fetches plan.vrt, store.sqlite and flat/ (the window list of verify.py);
- runs py/verify.py --published on the published forms, read anonymously,
  with the plan's sources read through the store's own `gdal` remap rules
  (--plan-remap), so no mount and no credentials are needed;
- records the store's facts: generator and build time, sources, applied
  assertions, and source paths that name a local or private directory
  (a home directory, a scratch directory, a build's work/);
- reads stac/collection.json: present, a viewer link, renders.

Writes OUT/<dataset>/ (the fetched files, verify.log, result.json) and, with
--report, OUT/report.json ({generated, datasets: [result, with its status]})
and OUT/report.md over every result.json in OUT
after the checks; --report-only writes them from the results already in OUT
(the workflow's last job, over the matrix's results).
Nothing is written anywhere but OUT. Run in the image (GDAL, the R-free
Python of verify.py):

  python py/check_published.py --list                  datasets, one per line
  python py/check_published.py --out work/check [DATASET ...]   (none: all)
  python py/check_published.py --out work/check --report        all, then report
  python py/check_published.py --out work/check --report-only
"""
import argparse
import csv
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENDPOINT = "data.source.coop"
ANON = {"AWS_NO_SIGN_REQUEST": "YES", "AWS_S3_ENDPOINT": ENDPOINT, "AWS_HTTPS": "YES",
        "AWS_VIRTUAL_HOSTING": "FALSE", "AWS_REGION": "us-west-2",
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "5",
        "GDAL_HTTP_RETRY_DELAY": "2"}
# a source path that names a machine's own directory rather than a shared
# or public location
PRIVATE = re.compile(r"^(/perm_storage/home/|/home/|/Users/|/scratch/|/tmp/)|/work/")


def rows(tsv):
    with open(tsv, newline="") as f:
        lines = [ln for ln in f if ln.strip() and not ln.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t"))


def datasets():
    """[{dataset, product, base, s3, owner, update_model}] from products/."""
    out = []
    pdir = os.path.join(HERE, "products")
    for prod in sorted(os.listdir(pdir)):
        pj, dt = os.path.join(pdir, prod, "product.json"), os.path.join(pdir, prod, "datasets.tsv")
        if not (os.path.isfile(pj) and os.path.isfile(dt)):
            continue
        base = json.load(open(pj)).get("public_base", "").rstrip("/")
        if not base.startswith(f"https://{ENDPOINT}/"):
            continue
        for r in rows(dt):
            url = f"{base}/{r['dataset']}"
            out.append({"dataset": r["dataset"], "product": prod, "base": url,
                        "s3": "/vsis3/" + url[len(f"https://{ENDPOINT}/"):],
                        "owner": r.get("owner", ""), "update_model": r.get("update_model", "")})
    return out


def fetch(url, path):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "raad-check/0.1"}),
                                timeout=120) as r, open(path, "wb") as f:
        while (b := r.read(1 << 20)):
            f.write(b)


def store_facts(path):
    con = sqlite3.connect(path)
    meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
    srcs = [s for (s,) in con.execute("SELECT source FROM sources")]
    rules = con.execute("SELECT * FROM remap").fetchall()
    cols = [c[1] for c in con.execute("PRAGMA table_info(remap)")]
    rules = [dict(zip(cols, r)) for r in rules]
    roots = sorted({r["prefix"] for r in rules})
    unmatched = [s for s in srcs if not any(s.startswith(p) for p in roots)]
    asserted = json.loads(meta["assertions"]) if meta.get("assertions") else []
    return {
        "generator": meta.get("generator", ""), "created": meta.get("created", ""),
        "sources": len(srcs), "source_roots": roots,
        "sources_outside_remap": len(unmatched),
        "private_paths": sorted({p for p in roots if PRIVATE.search(p)}
                                | {s.rsplit("/", 1)[0] for s in unmatched if PRIVATE.search(s)})[:5],
        "assertions": len(asserted),
        "plan_remap": [f"{r['prefix']}={r['replacement']}" for r in rules
                       if r["target"] == "gdal" and r["prefix"] != r["replacement"]],
    }


def check(d, out, timeout):
    w = os.path.join(out, d["dataset"])
    os.makedirs(os.path.join(w, "out", "flat"), exist_ok=True)
    res = {k: d[k] for k in ("dataset", "product", "base", "owner", "update_model")}
    res["checked_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    t0 = time.time()
    try:
        for f in ("plan.vrt", "store.sqlite"):
            fetch(f"{d['base']}/{f}", os.path.join(w, f))
        from osgeo import gdal
        for k, v in ANON.items():
            gdal.SetConfigOption(k, v)
        # a store of subgroups keeps its refs in a folder per group
        # (meop-ctd-tags: 27,434 files); directories are listed with a
        # trailing slash
        flat = [f for f in (gdal.ReadDirRecursive(f"{d['s3']}/flat/") or []) if not f.endswith("/")]
        for f in {os.path.dirname(f) for f in flat if "/" in f}:
            os.makedirs(os.path.join(w, "out", "flat", f), exist_ok=True)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(16) as ex:
            list(ex.map(lambda f: fetch(f"{d['base']}/flat/{f}", os.path.join(w, "out", "flat", f)), flat))
        if "arrays.json" not in flat:
            raise RuntimeError("no flat/arrays.json published")
        res["store"] = store_facts(os.path.join(w, "store.sqlite"))
    except Exception as e:  # the dataset is unreadable as published: report it
        res["error"] = f"fetch: {e}"
        json.dump(res, open(os.path.join(w, "result.json"), "w"), indent=1)
        return res
    try:
        c = json.load(urllib.request.urlopen(f"{d['base']}/stac/collection.json", timeout=60))
        res["stac"] = {"collection": True,
                       "viewer_link": any(lk.get("rel") == "alternate" for lk in c.get("links", [])),
                       "renders": sorted((c.get("renders") or {}).keys())}
    except Exception as e:
        res["stac"] = {"collection": False, "error": str(e)[:200]}
    cmd = [sys.executable, os.path.join(HERE, "py", "verify.py"), "--plan", os.path.join(w, "plan.vrt"),
           "--out", os.path.join(w, "out"), "--published", d["s3"]]
    cmd += [f"--plan-remap={r}" for r in res["store"]["plan_remap"]]
    env = dict(os.environ, **ANON, PYTHONUNBUFFERED="1")
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
        log, rc = p.stdout + p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        # the partial output comes as bytes, whatever text= says
        txt = lambda x: x.decode(errors="replace") if isinstance(x, bytes) else (x or "")
        log, rc = txt(e.stdout) + txt(e.stderr), "timeout"
    open(os.path.join(w, "verify.log"), "w").write(log)
    res["verify"] = {"exit": rc, **parse_verify(log), "seconds": round(time.time() - t0)}
    json.dump(res, open(os.path.join(w, "result.json"), "w"), indent=1)
    return res


def parse_verify(log):
    """Counts from a verify.py log, by window. A window whose reference read
    (the `plan` line) failed was not compared: its readers are counted as
    unchecked, not as DIFFERENT."""
    wins, cur = [], None
    for ln in log.splitlines():
        if ln and not ln.startswith(" ") and " start=" in ln:
            cur = {"ref_error": False, "same": 0, "different": 0}
            wins.append(cur)
        elif cur is not None and ln.startswith("  ") and ln.split():
            if ln.split()[0] == "plan":
                cur["ref_error"] = " ERROR " in ln
            elif ln.rstrip().endswith("SAME"):
                cur["same"] += 1
            elif ln.rstrip().endswith("DIFFERENT"):
                cur["different"] += 1
    ref_err = [w for w in wins if w["ref_error"]]
    first = re.search(r"^  plan\s+ERROR (.*?)\s{2,}", log, re.M)
    return {"windows": len(wins), "same": sum(w["same"] for w in wins),
            "different": sum(w["different"] for w in wins if not w["ref_error"]),
            "unchecked_windows": len(ref_err),
            "reference_error": first.group(1)[:160] if first else "",
            "agree": "verify: all readers agree" in log}


def status(r):
    if "error" in r:
        return "unreadable"
    v = r["verify"]
    if v["different"]:
        return "FAIL"
    if v.get("unchecked_windows"):
        return "partial"
    return "pass" if v["agree"] and v["exit"] == 0 else "FAIL"


def report(out):
    res = []
    for d in sorted(os.listdir(out)):
        f = os.path.join(out, d, "result.json")
        if os.path.isfile(f):
            r = json.load(open(f))
            lf = os.path.join(out, d, "verify.log")
            if "verify" in r and os.path.isfile(lf):
                r["verify"].update(parse_verify(open(lf).read()))
            res.append(r)
    for r in res:
        r["status"] = status(r)
    generated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    json.dump({"generated": generated, "datasets": res}, open(os.path.join(out, "report.json"), "w"), indent=1)
    lines = ["| Dataset | Owner | Verify | Windows | Assertions | Built | Viewer link | Private source paths |",
             "|---|---|---|---|---|---|---|---|"]
    for r in res:
        s, v, st = r.get("store", {}), r.get("verify", {}), r.get("stac", {})
        built = " ".join(s.get("generator", "").split()[-1:]) + (f", {s['created'][:10]}" if s.get("created") else "")
        lines.append(f"| {r['dataset']} | {r.get('owner') or '-'} | {status(r)} | "
                     f"{v.get('same', '-')} SAME, {v.get('different', '-')} DIFFERENT"
                     + (f", {v['unchecked_windows']} unchecked ({v.get('reference_error', '')[:60]})"
                        if v.get("unchecked_windows") else "")
                     + f" | {s.get('assertions', '-')} | "
                     f"{built or '-'} | {'yes' if st.get('viewer_link') else 'no'} | "
                     f"{', '.join(f'`{p}`' for p in s.get('private_paths', [])) or '-'} |")
    n = {k: sum(status(r) == k for r in res) for k in ("pass", "partial", "FAIL", "unreadable")}
    head = [f"Published datasets checked: {len(res)}; pass {n['pass']}, partial {n['partial']}, "
            f"fail {n['FAIL']}, unreadable {n['unreadable']}. Partial: windows whose sources this run "
            "could not read, so they were not compared.", ""]
    open(os.path.join(out, "report.md"), "w").write("\n".join(head + lines) + "\n")
    print("\n".join(head + lines))
    return n["FAIL"] + n["unreadable"]   # partial is reported, not failed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the datasets and exit")
    ap.add_argument("--list-json", action="store_true", help="print the datasets as a JSON array and exit")
    ap.add_argument("--out", default=os.path.join(HERE, "work", "check"))
    ap.add_argument("--report", action="store_true", help="after the checks, write report.json and report.md over OUT")
    ap.add_argument("--report-only", action="store_true", help="write the report from the results in OUT; check nothing")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds for one dataset's verify")
    ap.add_argument("dataset", nargs="*")
    a = ap.parse_args()
    ds = datasets()
    if a.list or a.list_json:
        print(json.dumps([d["dataset"] for d in ds]) if a.list_json else "\n".join(d["dataset"] for d in ds))
        return 0
    if a.report_only:
        return 1 if report(a.out) else 0
    want = set(a.dataset) or {d["dataset"] for d in ds}
    unknown = want - {d["dataset"] for d in ds}
    if unknown:
        sys.exit(f"check_published: not in products/*/datasets.tsv: {', '.join(sorted(unknown))}")
    bad = 0
    for d in ds:
        if d["dataset"] in want:
            r = check(d, a.out, a.timeout)
            print(f"{d['dataset']}: {status(r)}"
                  + (f" ({r['verify']['same']} SAME, {r['verify']['different']} DIFFERENT, "
                     f"{r['verify']['unchecked_windows']} unchecked, {r['verify']['seconds']} s)"
                     if "verify" in r else f" ({r.get('error')})"), flush=True)
            bad += status(r) in ("FAIL", "unreadable")
    if a.report:
        report(a.out)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
