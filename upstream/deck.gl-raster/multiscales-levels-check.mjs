// Would deck.gl-zarr draw a raad store's overview levels if the store's root
// group declared them with the zarr-conventions `multiscales` layout?
//
// A raad store keeps each overview level as an array beside the base array
// (byterefs decision 0006): <var>_x<f> on dims (..., y_x<f>, x_x<f>). The
// level dimensions need their own names, because xarray refuses a group in
// which one dimension name has two sizes ("conflicting sizes for dimension").
// The multiscales convention allows such levels: an `asset` may name a
// direct child array, and a layout item may override `spatial:*` per level.
//
// Metadata only. The array zarr.json documents of a published store (read
// with icechunk-js) go into an in-memory store under a root group that
// declares the pyramid, and deck.gl-zarr's ZarrSource.open, which ZarrLayer
// calls, runs on it. No chunk is read.
//   A  the arrays as published
//   B  as A, each layout item also stating its spatial:dimensions
//   C  control: the levels' dimension_names rewritten to the base array's
//
// Setup, in an empty directory (Node 20):
//   printf '{"type":"module"}\n' > package.json
//   npm install icechunk-js@0.6.1 @developmentseed/deck.gl-zarr@0.10.0
//   node multiscales-levels-check.mjs [ICECHUNK_URL] [VAR] [FACTORS]
// Defaults: the ESA CCI monthly chlor_a store, chlor_a, "2 4 8 16 32".
//
// Result on 2026-11-28 (deck.gl-zarr 0.10.0, geozarr 0.10.0): A and B are
// refused ("ZarrSource requires every level to have the same
// dimension_names"), C opens with six levels.
import { IcechunkStore } from "icechunk-js";
import { ZarrSource } from "@developmentseed/deck.gl-zarr";

const [url = "https://data.source.coop/ausantarctic/ausantarctic-scratch/oceancolour/esacci-oc-v6.0-monthly-chlor_a/icechunk",
  base = "chlor_a", factors = "2 4 8 16 32"] = process.argv.slice(2);
const names = [base, ...factors.split(/\s+/).filter(Boolean).map((f) => `${base}_x${f}`)];
const ice = await IcechunkStore.open(url);
const enc = new TextEncoder(), dec = new TextDecoder();
const arrays = {};
for (const n of names) arrays[n] = JSON.parse(dec.decode(await ice.get(`/${n}/zarr.json`)));
const attrs = arrays[base].attributes;
console.log("level dims:", names.map((n) => `${n} ${JSON.stringify(arrays[n].dimension_names)}`).join("; "));

function layout(perLevelDims) {
  return names.map((n) => {
    const a = arrays[n];
    const item = { asset: n, "spatial:transform": a.attributes["spatial:transform"], "spatial:shape": a.shape.slice(-2) };
    if (n !== base) {
      const f = Number(n.slice(base.length + 2));
      Object.assign(item, { derived_from: base, transform: { scale: [f, f] } });
    }
    if (perLevelDims) item["spatial:dimensions"] = a.dimension_names.slice(-2);
    return item;
  });
}

function store(perLevelDims, rename) {
  const root = {
    zarr_format: 3, node_type: "group",
    attributes: {
      zarr_conventions: attrs.zarr_conventions,
      multiscales: { layout: layout(perLevelDims), resampling_method: "average" },
      "spatial:dimensions": attrs["spatial:dimensions"],
      "proj:code": attrs["proj:code"],
    },
  };
  const m = new Map([["/zarr.json", enc.encode(JSON.stringify(root))]]);
  for (const n of names) {
    const a = structuredClone(arrays[n]);
    if (rename) a.dimension_names = arrays[base].dimension_names;
    m.set(`/${n}/zarr.json`, enc.encode(JSON.stringify(a)));
  }
  return { get: async (k) => m.get(k) };
}

for (const [label, perLevelDims, rename] of [
  ["A as published", false, false],
  ["B per-level spatial:dimensions", true, false],
  ["C control, levels on the base array's dimension names", false, true],
]) {
  try {
    const src = await ZarrSource.open(store(perLevelDims, rename));
    console.log(`${label}: opens, ${src.levels.length} levels, dims ${JSON.stringify(src.dimensionNames)}`);
  } catch (e) {
    console.log(`${label}: refused: ${e.message}`);
  }
}
