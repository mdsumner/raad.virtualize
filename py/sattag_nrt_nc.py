"""sattag_nrt_nc.py -- classic netCDF files, one per tag, from the near real
time CTD CSVs of the IMOS Animal Tracking Facility.

IMOS publishes the profiles of tags that are still at sea, or not yet through
MEOP quality control, as one CSV per campaign:

  IMOS/AATAMS/satellite_tagging/ATF_Location_QC_NRT/ct189/
    IMOS_ATF-SATTAG_Location-QC_ctd_ct189_nrt.csv

A row is one profile, and its levels are comma separated text in one field
(temp_dbar "4,6,8", temp_vals "6.480,6.480,6.439"), so no byte range of the
CSV is an array. This writes the values to CDF-1 files that
py/plan_groups.py plans and py/harvest.py (engine cdf) references, with the
variable names of the MEOP files (PRES, TEMP, PSAL, JULD, LATITUDE,
LONGITUDE).

- Rows are kept one to one and in time order; CSV_ROW is the row in the CSV
  (0 for the first after the header).
- A fluorescence tag reports fluorescence in rows of its own, with its own
  pressures: TEMP and PSAL are fill there, and FLUO is fill elsewhere.
- LATITUDE and LONGITUDE are the state-space model positions (ssm_lat,
  ssm_lon), or the reported ones (LATITUDE_REPORTED, LONGITUDE_REPORTED)
  where the model has none; SSM_X_SE and SSM_Y_SE are fill there.
- The CSV quality flags are all 0 (not assessed) and its corrected salinity
  equals the salinity, so neither is written. Either one changing stops the
  conversion.
- No value is removed or changed. Values are Float32; the global attributes
  are the tag's row of the campaign's metadata CSV.

The files hold no creation time: the same CSV gives the same bytes.

  python sattag_nrt_nc.py --raw DIR --out DIR ct189 ct190

DIR (--raw) holds ctd_<campaign>.csv and metadata_<campaign>.csv; a missing
one is fetched. fetch.tsv there records the URL, size and ETag of each CTD
CSV (the columns of sources.meta.tsv), for config/imos-sattag-nrt.sh stale.
"""
import argparse
import os
import sys
import urllib.request

import netCDF4
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from corpus import write_meta  # noqa: E402

BASE = "https://imos-data.s3.ap-southeast-2.amazonaws.com/IMOS/AATAMS/satellite_tagging/ATF_Location_QC_NRT/"
URL = BASE + "{c}/IMOS_ATF-SATTAG_Location-QC_{k}_{c}_nrt.csv"
FILL = 99999.0
EPOCH = pd.Timestamp("1950-01-01", tz="UTC")
# name: (values column, pressure column, long_name, units)
LEVELS = {"TEMP": ("temp_vals", "temp_dbar", "SEA TEMPERATURE IN SITU ITS-90 SCALE", "degree_Celsius"),
          "PSAL": ("sal_vals", "sal_dbar", "PRACTICAL SALINITY", "psu"),
          "FLUO": ("fluoro_vals", "fluoro_dbar", "FLUORESCENCE AS REPORTED BY THE TAG", None)}
NOT_ATTRS = {"qc_run_date"}


def fetch(raw, campaigns):
    """The CSVs, fetched where missing, and the record of the CTD ones."""
    os.makedirs(raw, exist_ok=True)
    rec = []
    for c in campaigns:
        for k in ("metadata", "ctd"):
            f = os.path.join(raw, f"{k}_{c}.csv")
            u = URL.format(c=c, k=k)
            if not os.path.exists(f):
                with urllib.request.urlopen(u, timeout=120) as r, open(f + ".part", "wb") as o:
                    o.write(r.read())
                os.replace(f + ".part", f)
        with urllib.request.urlopen(urllib.request.Request(u, method="HEAD"), timeout=60) as r:
            size, etag, lm = int(r.headers["Content-Length"]), r.headers["ETag"].strip('"'), r.headers["Last-Modified"]
        if size != os.path.getsize(f):
            sys.exit(f"sattag_nrt_nc: {f} is {os.path.getsize(f)} bytes, {u} is {size}: remove it to fetch again")
        t = pd.Timestamp(lm).strftime("%Y-%m-%dT%H:%M:%SZ")
        rec.append({"source_id": "imos_atf_location_qc_nrt", "source": "/vsicurl/" + u, "url": u,
                    "size": size, "mtime": t, "etag": etag, "last_changed": t})
    write_meta(os.path.join(raw, "fetch.tsv"), rec)


def split(col):
    """Lists of floats of a column of comma separated text (None where empty)."""
    return [None if pd.isna(v) else np.array(str(v).split(","), dtype="f8") for v in col]


def check(d, c):
    """Stop where the CSV holds something this conversion leaves out."""
    def digits(col):
        return d[col].dropna().astype(str).str.replace(",", "", regex=False).str.strip("0.").ne("").any()
    for col in ("qc_profile", "qc_temp", "qc_sal"):
        if digits(col):
            sys.exit(f"sattag_nrt_nc: {c}: {col} holds flags other than 0; add them to the files")
    s = d.sal_vals.notna()
    if (d.sal_vals[s] != d.sal_corrected_vals[s]).any():
        sys.exit(f"sattag_nrt_nc: {c}: sal_corrected_vals differs from sal_vals; add it to the files")
    for col in ("cond_vals", "oxy_vals", "photo_vals"):
        if d[col].notna().any():
            sys.exit(f"sattag_nrt_nc: {c}: {col} holds values; add them to the files")


def convert(raw, out, c):
    d = pd.read_csv(os.path.join(raw, f"ctd_{c}.csv"), low_memory=False,
                    dtype={k: str for v in LEVELS.values() for k in v[:2]} | {"sal_corrected_vals": str})
    m = pd.read_csv(os.path.join(raw, f"metadata_{c}.csv"), dtype=str).set_index("device_id")
    check(d, c)
    d["row"] = np.arange(len(d))
    d["juld"] = (pd.to_datetime(d.end_date, utc=True) - EPOCH) / pd.Timedelta(days=1)
    lv = {k: (split(d[v]), split(d[p])) for k, (v, p, _, _) in LEVELS.items()}
    nlev = 0
    pres = [None] * len(d)
    for k, (vals, prs) in lv.items():
        for i, (v, p) in enumerate(zip(vals, prs)):
            if v is None:
                continue
            if len(v) != len(p):
                sys.exit(f"sattag_nrt_nc: {c} row {i}: {len(v)} {k} values at {len(p)} pressures")
            if pres[i] is not None and not np.array_equal(pres[i], p):
                sys.exit(f"sattag_nrt_nc: {c} row {i}: two sets of pressures")
            pres[i] = p
            nlev = max(nlev, len(p))
    n = 0
    for tag, g in d.groupby("ref"):
        g = g.sort_values(["juld", "row"], kind="stable")
        f = os.path.join(out, f"{tag}_nrt_prof.nc")
        with netCDF4.Dataset(f + ".part", "w", format="NETCDF3_CLASSIC") as nc:
            nc.createDimension("N_PROF", len(g))
            nc.createDimension("N_LEVELS", nlev)

            def var(name, typ, dims, values, fill, **at):
                v = nc.createVariable(name, typ, dims, fill_value=fill)
                v.setncatts({k: x for k, x in at.items() if x is not None})
                v.set_auto_mask(False)
                v[:] = values

            def lev(lists):
                a = np.full((len(g), nlev), FILL, "f4")
                for j, i in enumerate(g.row):
                    if lists[i] is not None:
                        a[j, :len(lists[i])] = lists[i]
                return a
            num = {k: g[k].astype("f8").fillna(FILL).values for k in ("lat", "lon", "ssm_x_se", "ssm_y_se", "max_dbar")}
            has = g.ssm_lat.notna().values & g.ssm_lon.notna().values
            var("JULD", "f8", ("N_PROF",), g.juld.values, FILL, long_name="Time of the end of the profile (end_date)",
                units="days since 1950-01-01 00:00:00 UTC", calendar="standard")
            for nm, s, r, u in (("LATITUDE", "ssm_lat", "lat", "degree_north"),
                                ("LONGITUDE", "ssm_lon", "lon", "degree_east")):
                var(nm, "f8", ("N_PROF",), np.where(has, g[s].astype("f8").values, num[r]), FILL, units=u,
                    standard_name=nm.lower(), long_name=f"{nm.capitalize()} of the profile ({s}, or {r} where {s} is missing)")
            for nm, r, u in (("LATITUDE_REPORTED", "lat", "degree_north"), ("LONGITUDE_REPORTED", "lon", "degree_east")):
                var(nm, "f8", ("N_PROF",), num[r], FILL, units=u, long_name=f"CSV column {r}")
            for nm, r in (("SSM_X_SE", "ssm_x_se"), ("SSM_Y_SE", "ssm_y_se")):
                var(nm, "f4", ("N_PROF",), num[r], FILL, units="km",
                    long_name=f"Standard error of the state-space model position ({r}, on the qc_proj4string grid)")
            var("MAX_PRES", "f4", ("N_PROF",), num["max_dbar"], FILL, units="decibar", long_name="Deepest pressure (max_dbar)")
            var("CSV_ROW", "i4", ("N_PROF",), g.row.values, -1, long_name="Row of the profile in source_csv, from 0")
            var("PRES", "f4", ("N_PROF", "N_LEVELS"), lev(pres), FILL, units="decibar", long_name="SEA PRESSURE")
            for k, (_, _, ln, u) in LEVELS.items():
                var(k, "f4", ("N_PROF", "N_LEVELS"), lev(lv[k][0]), FILL, units=u, long_name=ln)
            at = {k: str(v) for k, v in m.loc[tag].items() if pd.notna(v) and k not in NOT_ATTRS} if tag in m.index else {}
            nc.setncatts({"title": f"Near real time CTD profiles of tag {tag}", **at,
                          "source_csv": URL.format(c=c, k="ctd"),
                          "quality_control": "none for pressure, temperature, salinity and fluorescence (all CSV flags 0)",
                          "institution": "Integrated Marine Observing System (IMOS), Animal Tracking Facility",
                          "history": "Values of source_csv written as arrays by raad.virtualize py/sattag_nrt_nc.py"})
        os.replace(f + ".part", f)
        n += 1
    print(f"sattag_nrt_nc: {c}: {n} tags, {len(d)} profiles, up to {nlev} levels")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("campaign", nargs="+")
    a = ap.parse_args()
    fetch(a.raw, a.campaign)
    os.makedirs(a.out, exist_ok=True)
    for c in a.campaign:
        convert(a.raw, a.out, c)


if __name__ == "__main__":
    main()
