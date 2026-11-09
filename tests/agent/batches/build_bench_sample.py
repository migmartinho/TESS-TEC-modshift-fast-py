#!/usr/bin/env python3
"""Build a stratified, representative sample of the TESS SPOC 2-min TCE catalog.

Purpose
-------
Produce the TCE list for the production-readiness benchmark of the in-house
modshift pipeline vs the TEC chain (plan:
``inhouse/docs/iterations/production_readiness_plan.md``), going beyond the
official SME-50 batch (all rows S14-86, 2-min).  The sample spans the full
SPOC 2-min TCE catalog (S1-S98, ~310k TCEs, ~64k targets) and stratifies over
the parameters of interest:

- ``tce_period`` (period bins, days);
- **TCE multiplicity of the target** (how many TCE rows the target carries in
  the catalog: 1 / 2-3 / 4-9 / 10-29 / >=30);
- **run structure** (single sector vs multi-sector, with span bins);
- ``mag`` (TESS magnitude bins);
- ``Phot Disposition`` (SG1 photometric disposition values verbatim, plus
  ``unlabeled`` for the ~92 % of rows without an SG1 label).

Sampling algorithm (deterministic; every draw is seeded)
--------------------------------------------------------
1. Read only the seven columns of interest (the catalog is ~1.4 GB / ~605
   columns; ``usecols`` keeps the read bounded — never load or print it
   wholesale).
2. Every row gets a period bin, a run-structure bin and a magnitude bin —
   its **core cell** (up to 7 x 4 x 6 cells) — plus a TCE-multiplicity bin
   and the SG1 disposition label (the **rare-class flags**).
3. The total budget (``--total``) is allocated over the non-empty core cells
   in proportion to their catalog size, with a per-cell **floor** (coverage)
   and a per-cell **cap** (so the huge bright/single-sector cells cannot
   swallow the budget).
4. Inside each cell (pool = the cell's rows after applying the per-target cap
   ``--target-cap``):
     a. **rare-class floors** — one row per distinct *labeled* SG1
        disposition present in the pool (VPC+, VPC, PC, EB, BEB, NEB, ...),
        plus one row from **single-TCE** targets (1 TCE in the catalog — the
        classic EB-like / vetted-out class) and one from **>=30-TCE**
        targets (multi-planet-rich).  If the cell budget is smaller than the
        number of floor classes, a seeded subset of classes is kept.
     b. **fill** — the remaining budget is drawn uniformly from the leftover
        pool (overwhelmingly unlabeled x mid-multiplicity, i.e. the general
        population).
   The result covers every scientifically interesting class *and* keeps the
   population-like bulk; **population prevalence is measured on the catalog
   (reported), not on the sample** — the sample maximizes coverage of the
   rare classes under the TEC-run cost budget.
5. Within a cell the draws are seeded by ``(seed, cell-id)``, so a
   re-run with the same inputs and seed is bit-identical.

Outputs (under ``--out-dir``, default: ``data/`` of this repo, which is
git-ignored like the other batch inputs)
---------------------------------------
- ``bench_sample_run_<YYYYMMDD>.csv``  — **plain CSV, no comment lines**:
  the wrapper-contract input file, exactly ``uid,target_id,sector_run,mode``
  (the wrapper's ``parse_csv`` uses ``csv.DictReader`` and rejects comment
  lines; the official SME-50 input has the same plain shape).  Feed this to
  ``inhouse/inhouse_page_wrapper.py`` (and, via the shim, to
  ``code/tec_chain_wrapper.py``) for head-to-head runs.
- ``bench_sample_meta_<YYYYMMDD>.csv`` — the sampled rows with the columns
  of interest plus the stratum labels (``#`` header block per repo
  convention).
- ``bench_sample_report_<YYYYMMDD>.md`` — design, per-cell allocation,
  coverage tables (catalog vs sample, with fractions), catalog identity
  (sha256 / mtime / size / row count), and rough cost estimates.

Usage
-----
    ./.venv/bin/python tests/agent/batches/build_bench_sample.py \\
        --catalog /u/msaragoc/.../tess-spoc-2min-tces-dv_s1-s98_....csv \\
        --total 600 --seed 20261102
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys
import zlib
from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
# this file lives in tests/agent/batches/; the repo root is three up
_REPO = os.path.abspath(os.path.join(_HERE, "..", "..", ".."))

DEFAULT_CATALOG = (
    "/u/msaragoc/work_dir/Kepler-TESS_exoplanet/data/Ephemeris_tables/TESS/"
    "tess_spoc_2min/tess-spoc-2min-tces-dv_s1-s98_labels_mast-urls_new_ntps-"
    "to-s100_updt-tois.csv"
)

# Columns read from the catalog (deliberately a tiny slice of ~605).
CATALOG_COLUMNS: Sequence[str] = (
    "uid", "target_id", "tce_plnt_num", "tce_period", "sector_run", "mag",
    "Phot Disposition",
)

# --- stratification grids ----------------------------------------------------
# Period (days), log-ish spacing: EB/ultra-short through very long period.
PERIOD_EDGES: Sequence[float] = (0.0, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, np.inf)
PERIOD_LABELS: Sequence[str] = (
    "P<1d", "1-2d", "2-5d", "5-10d", "10-20d", "20-50d", ">=50d"
)
# Run structure: single sector, or multi-sector split by span (sectors).
RUN_LIMITS: Sequence[Tuple[float, str]] = (
    (6.0, "multi<=6"),
    (30.0, "multi7-30"),
    (np.inf, "multi>30"),
)
# TESS magnitude (bright end dominated by the TESS-completeness limit).
MAG_EDGES: Sequence[float] = (-np.inf, 10.0, 12.0, 14.0, 16.0, 18.0, np.inf)
MAG_LABELS: Sequence[str] = (
    "M<=10", "10-12", "12-14", "14-16", "16-18", ">=18"
)
# TCE multiplicity of the target in the catalog
# (left-inclusive / right-exclusive edges: "1" = exactly 1 TCE, etc.).
MULT_EDGES: Sequence[float] = (1.0, 2.0, 4.0, 10.0, 30.0, np.inf)
MULT_LABELS: Sequence[str] = ("1", "2-3", "4-9", "10-29", ">=30")
MULT_FLOOR_BINS: Sequence[str] = ("1", ">=30")   # rare classes with 1-row floors

UNLABELED = "unlabeled"


def _bin_edge(value: float, edges: Sequence[float], labels: Sequence[str]) -> str:
    """Return the label of the bin containing ``value`` (left-inclusive)."""
    for i in range(len(labels)):
        if edges[i] <= value < edges[i + 1]:
            return labels[i]
    return labels[-1]


def _run_bin(sector_run: str) -> str:
    """Classify a ``sector_run`` string (e.g. ``57`` or ``14-86``)."""
    tok = str(sector_run)
    if "-" not in tok:
        return "single"
    start_s, end_s = tok.split("-", 1)
    span = int(end_s) - int(start_s) + 1
    for limit, label in RUN_LIMITS:
        if span <= limit:
            return label
    return RUN_LIMITS[-1][1]


def _sha256(path: str) -> str:
    """Hex sha256 of a (large) file, streamed in 8 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 23), b""):
            h.update(chunk)
    return h.hexdigest()


def _csv_header_block(
    what: str, command: str, column_docs: Sequence[Tuple[str, str]]
) -> List[str]:
    """Build the ``#`` comment block used by the generated meta CSV."""
    lines = [
        "# =====================================================================",
        f"# {what}",
        f"# generator: tests/agent/batches/build_bench_sample.py ({date.today().isoformat()})",
        "# regenerate: " + command.strip(),
    ]
    for name, desc in column_docs:
        lines.append(f"#   {name:24s}: {desc}")
    lines.append("# =====================================================================")
    return lines


def load_catalog(catalog: str) -> pd.DataFrame:
    """Read only the columns of interest from the (multi-GB) TCE catalog."""
    df = pd.read_csv(catalog, usecols=list(CATALOG_COLUMNS), low_memory=False)
    df["uid"] = df["uid"].astype(str).str.strip()
    return df


def add_strata(df: pd.DataFrame) -> pd.DataFrame:
    """Attach bin labels, the core-cell id, and the rare-class flags."""
    out = df.copy()
    out["tce_period_d"] = pd.to_numeric(out["tce_period"], errors="coerce")
    out["mag_tess"] = pd.to_numeric(out["mag"], errors="coerce")
    out["n_tces_target"] = out.groupby("target_id")["uid"].transform("size")

    out["period_bin"] = out["tce_period_d"].map(
        lambda v: _bin_edge(v, PERIOD_EDGES, PERIOD_LABELS)
        if pd.notna(v) else "period?")
    out["run_bin"] = out["sector_run"].map(_run_bin)
    out["mag_bin"] = out["mag_tess"].map(
        lambda v: _bin_edge(v, MAG_EDGES, MAG_LABELS)
        if pd.notna(v) else "mag?")
    out["mult_bin"] = out["n_tces_target"].map(
        lambda v: _bin_edge(float(v), MULT_EDGES, MULT_LABELS))
    out["disp"] = out["Phot Disposition"].fillna(UNLABELED).astype(str).str.strip()
    out.loc[out["disp"] == "", "disp"] = UNLABELED
    out["cell"] = (out["period_bin"] + " | " + out["run_bin"] + " | "
                   + out["mag_bin"])
    return out


def allocate_cell_budgets(
    cell_sizes: pd.Series,
    total: int,
    floor: int,
    cap: int,
) -> Dict[str, int]:
    """Split ``total`` rows over cells proportionally (floor + cap).

    Guarantees: sum == total (when feasible within the caps); every non-empty
    cell receives >= ``floor`` and <= min(cell size, ``cap``) rows.
    """
    cells = cell_sizes.sort_values(ascending=False)
    max_budget = int(np.minimum(cells, cap).sum())
    if total > max_budget:
        raise SystemExit(
            f"--total {total} exceeds the capped budget {max_budget} "
            f"({len(cells)} non-empty cells x cap {cap}); lower --total or raise --cap")

    ideal = cells / cells.sum() * total
    alloc = {c: int(min(max(int(round(v)), floor), min(int(cells[c]), cap)))
             for c, v in ideal.items()}
    slack = {c: min(int(cells[c]), cap) - alloc[c] for c in cells.index}

    diff = total - sum(alloc.values())
    guard = 0
    while diff != 0 and guard < 20 * len(cells):
        guard += 1
        if diff > 0:
            c = max(slack, key=lambda k: slack[k])
        else:
            c = max((c2 for c2 in alloc if alloc[c2] > floor),
                    key=lambda k: alloc[k])
        alloc[c] += 1 if diff > 0 else -1
        slack[c] = min(int(cells[c]), cap) - alloc[c]
        diff = total - sum(alloc.values())
    if diff != 0:
        raise SystemExit(f"budget allocation failed: residual {diff}")
    return alloc


def _draw_cell(pool: pd.DataFrame, budget: int, rng: np.random.Generator
               ) -> pd.DataFrame:
    """Draw ``budget`` rows from one cell's pool: rare-class floors + fill.

    ``pool`` must have a fresh RangeIndex (``reset_index``) and the columns
    ``disp`` and ``mult_bin``.
    """
    # 1) rare-class floors: every labeled disposition present, plus the floor
    #    multiplicity bins that are present.
    floor_classes: List[Tuple[str, str]] = [
        ("disp", d) for d in sorted(set(pool["disp"]) - {UNLABELED})]
    for b in MULT_FLOOR_BINS:
        if (pool["mult_bin"] == b).any():
            floor_classes.append(("mult_bin", b))

    if len(floor_classes) > budget:
        keep = set(int(i) for i in rng.choice(
            len(floor_classes), size=budget, replace=False))
        floor_classes = [c for i, c in enumerate(floor_classes) if i in keep]

    idx = pool.index.to_numpy()
    taken: List[int] = []
    for kind, val in floor_classes:
        mask = (pool[kind] == val).to_numpy() & ~np.isin(idx, taken)
        cands = idx[mask]
        if len(cands):
            taken.append(int(rng.choice(cands)))

    # 2) uniform fill from the leftover pool (the general population); if
    #    the pool is smaller than the remaining budget, take the whole pool.
    left = idx[~np.isin(idx, taken)]
    need = max(budget - len(taken), 0)
    if need > 0 and len(left):
        k = min(need, len(left))
        taken.extend(int(i) for i in rng.choice(left, size=k, replace=False))

    return pool.loc[taken]


def sample_df(
    df: pd.DataFrame,
    cell_budgets: Dict[str, int],
    target_cap: int,
    seed: int,
) -> Tuple[pd.DataFrame, Dict[str, Dict[str, int]]]:
    """Execute the seeded, sub-stratified draw.

    Returns ``(sample, allocations)`` where ``allocations`` maps
    ``cell -> {"catalog": n_catalog_rows, "drawn": n_sample_rows}``.
    """
    picked: List[pd.DataFrame] = []
    allocations: Dict[str, Dict[str, int]] = {}
    groups = df.groupby("cell", observed=True)
    for cell in sorted(cell_budgets):
        cell_df = groups.get_group(cell)
        budget = cell_budgets[cell]
        rng = np.random.default_rng([seed, zlib.crc32(cell.encode())])

        # per-target cap first, so high-multiplicity targets cannot dominate
        pooled: List[pd.DataFrame] = []
        for _, tdf in cell_df.groupby("target_id", observed=True):
            if len(tdf) > target_cap:
                tdf = tdf.sample(n=target_cap, random_state=rng)
            pooled.append(tdf)
        pool = (pd.concat(pooled, ignore_index=True) if pooled
                else cell_df.reset_index(drop=True))

        drawn = _draw_cell(pool, budget, rng)
        if len(drawn):
            picked.append(drawn)
        allocations[cell] = {"catalog": len(cell_df), "drawn": len(drawn)}

    if not picked:
        raise SystemExit("sample is empty -- check catalog/bins/budget")
    sample = pd.concat(picked, ignore_index=True)
    sample = sample.drop_duplicates(subset="uid").reset_index(drop=True)
    sample = sample.sort_values(
        ["target_id", "tce_plnt_num", "sector_run"]).reset_index(drop=True)
    return sample, allocations


def _pct(n: int, d: int) -> str:
    return f"{100.0 * n / d:.1f} %" if d else "0.0 %"


def build_report(
    df: pd.DataFrame,
    sample: pd.DataFrame,
    allocations: Dict[str, Dict[str, int]],
    args: argparse.Namespace,
    catalog_id: Dict[str, str],
) -> str:
    """Markdown report: design, allocation, coverage, identity, costs."""
    lines: List[str] = []
    add = lines.append
    add("# Stratified S1-S98 2-min TCE benchmark sample — report")
    add("")
    add(f"*Generated {datetime.now().isoformat(timespec='seconds')} by "
        f"`tests/agent/batches/build_bench_sample.py` (seed `{args.seed}`). The exact "
        "regenerate command is recorded in the meta-CSV header.*")
    add("")
    add("## Catalog identity")
    add("")
    add(f"- path: `{args.catalog}`")
    for k, v in catalog_id.items():
        add(f"- {k}: {v}")
    add(f"- TCE rows: {len(df):,} | unique targets: {df['target_id'].nunique():,} "
        f"| duplicate uids: {int(df['uid'].duplicated().sum())}")
    add("")
    add("## Stratification design")
    add("")
    add("| factor | bins |")
    add("|---|---|")
    add(f"| period (d) | {', '.join(PERIOD_LABELS)} |")
    add(f"| run structure | single, {', '.join(lbl for _, lbl in RUN_LIMITS)} |")
    add(f"| TESS mag | {', '.join(MAG_LABELS)} |")
    add(f"| TCEs/target (catalog) | {', '.join(MULT_LABELS)} |")
    add("| Phot Disposition | each SG1 value verbatim + `unlabeled` |")
    add("")
    add(f"Budget: **{args.total} rows** (cell floor {args.cell_floor}, cell cap "
        f"{args.cell_cap}, target cap {args.target_cap} rows/target, "
        f"seed {args.seed}).")
    add("")
    add("Coverage is maximized for the scientifically interesting classes "
        "(each labeled SG1 disposition, single-TCE targets, >=30-TCE targets "
        "get 1-row floors per cell; the rest is a uniform fill of the general "
        "population). **Population prevalence is reported from the catalog, "
        "not estimated from this sample.**")
    add("")
    add("## Core-cell allocation (catalog -> sampled)")
    add("")
    add("| cell (period | run | mag) | catalog | sampled |")
    add("|---|---:|---:|")
    tot_c = tot_s = 0
    for cell in sorted(allocations):
        a = allocations[cell]
        tot_c += a["catalog"]
        tot_s += a["drawn"]
        add(f"| {cell} | {a['catalog']:,} | {a['drawn']} |")
    add(f"| **total** | **{tot_c:,}** | **{tot_s}** |")
    add("")
    add("## Coverage (catalog vs sample, with fractions)")
    add("")
    for col, title in [("period_bin", "Period (d)"),
                       ("run_bin", "Run structure"),
                       ("mag_bin", "TESS mag"),
                       ("mult_bin", "TCEs/target"),
                       ("disp", "Phot Disposition")]:
        add(f"### {title}")
        add("")
        cat = df[col].value_counts()
        sam = sample[col].value_counts()
        add("| value | catalog | cat % | sampled | sample % |")
        add("|---|---:|---:|---:|---:|")
        for v in cat.index[:40]:
            add(f"| {v} | {int(cat[v]):,} | {_pct(int(cat[v]), len(df))} "
                f"| {int(sam.get(v, 0))} | {_pct(int(sam.get(v, 0)), len(sample))} |")
        add("")
    add("## Sample shape")
    add("")
    per_t = sample.groupby("target_id").size()
    add(f"- rows: {len(sample):,} | unique targets: {sample['target_id'].nunique():,}")
    add(f"- rows/target: max {int(per_t.max())}, median {per_t.median():.0f}")
    add(f"- period range: {sample['tce_period_d'].min():.2f} d - "
        f"{sample['tce_period_d'].max():.0f} d")
    add(f"- mag range: {sample['mag_tess'].min():.2f} - {sample['mag_tess'].max():.2f}")
    n_lab_cat = int((df['disp'] != UNLABELED).sum())
    n_lab_sam = int((sample['disp'] != UNLABELED).sum())
    add(f"- SG1-labeled rows: {n_lab_sam:,} of {len(sample):,} "
        f"({_pct(n_lab_sam, len(sample))}) vs catalog {n_lab_cat:,} "
        f"({ _pct(n_lab_cat, len(df)) })")
    add("")
    add("## Rough benchmark cost (official SME-50 medians)")
    add("")
    n = len(sample)
    add(f"- in-house: ~{n} x 7.3 s median / 8 workers - ~75 min wall")
    add(f"- TEC chain: ~{n} x 1529 s median (up to ~7200 s per long row) - "
        "the cost driver; one heavy replay at a time on the compute node")
    add("- MAST product availability for any sampled row (including old "
        "single-sector runs S1-S8) is screened at run time; any row whose "
        "products cannot be resolved is dropped from the batch and recorded.")
    add("")
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", default=DEFAULT_CATALOG,
                    help="path to the SPOC 2-min TCE catalog CSV")
    ap.add_argument("--out-dir", default=os.path.join(_REPO, "data"))
    ap.add_argument("--total", type=int, default=600,
                    help="total sample rows budget (default: 600)")
    ap.add_argument("--seed", type=int, default=20261102,
                    help="RNG seed (default: 20261102)")
    ap.add_argument("--cell-floor", type=int, default=2,
                    help="min rows per non-empty core cell (default: 2)")
    ap.add_argument("--cell-cap", type=int, default=40,
                    help="max rows per core cell (default: 40)")
    ap.add_argument("--target-cap", type=int, default=3,
                    help="max rows per target per cell (default: 3)")
    args = ap.parse_args(argv)

    if not os.path.exists(args.catalog):
        raise SystemExit(f"catalog not found: {args.catalog}")
    stamp = date.today().strftime("%Y%m%d")
    run_csv = os.path.join(args.out_dir, f"bench_sample_run_{stamp}.csv")
    meta_csv = os.path.join(args.out_dir, f"bench_sample_meta_{stamp}.csv")
    report_md = os.path.join(args.out_dir, f"bench_sample_report_{stamp}.md")
    command = (
        f"./.venv/bin/python tests/agent/batches/build_bench_sample.py "
        f"--catalog {args.catalog} --out-dir {args.out_dir} "
        f"--total {args.total} --seed {args.seed} "
        f"--cell-floor {args.cell_floor} --cell-cap {args.cell_cap} "
        f"--target-cap {args.target_cap}"
    )

    df = add_strata(load_catalog(args.catalog))
    cell_budgets = allocate_cell_budgets(
        df["cell"].value_counts(), args.total, args.cell_floor, args.cell_cap)
    sample, allocations = sample_df(df, cell_budgets, args.target_cap, args.seed)

    # --- run-contract CSV: PLAIN (the wrapper parser rejects comment lines) --
    run_body = sample[["uid", "target_id", "sector_run"]].assign(mode="2min")
    with open(run_csv, "w", encoding="utf-8") as fh:
        fh.write(run_body.to_csv(index=False))

    # --- metadata CSV: full provenance + `#` header block --------------------
    meta = sample[["uid", "target_id", "tce_plnt_num", "tce_period_d",
                   "mag_tess", "Phot Disposition", "n_tces_target",
                   "sector_run", "period_bin", "run_bin", "mag_bin",
                   "mult_bin", "cell", "disp"]]
    header = "\n".join(_csv_header_block(
        f"Stratified benchmark sample — provenance & strata "
        f"({len(sample)} TCE rows; feed the matching bench_sample_run_*.csv "
        f"to the wrappers)",
        command,
        [
            ("uid", "catalog TCE id, wrapper-contract form <tic>-<plnt>-S<run>"),
            ("target_id", "TIC id (numeric)"),
            ("tce_plnt_num", "TCE planet number (1-based)"),
            ("tce_period_d", "TCE orbital period (days)"),
            ("mag_tess", "TESS magnitude (catalog 'mag')"),
            ("Phot Disposition", "SG1 photometric disposition verbatim "
                                 "(blank in catalog -> 'unlabeled')"),
            ("n_tces_target", "TCE rows for this target in the catalog"),
            ("sector_run", "sector run, e.g. 57 or 14-86 (catalog verbatim)"),
            ("period_bin / run_bin / mag_bin / mult_bin", "stratum bin labels"),
            ("cell / disp", "core-cell id / disposition stratum"),
        ]))
    with open(meta_csv, "w", encoding="utf-8") as fh:
        fh.write(header + "\n" + meta.to_csv(index=False))

    # --- report --------------------------------------------------------------
    catalog_id = {
        "sha256": _sha256(args.catalog),
        "mtime (UTC)": datetime.fromtimestamp(
            os.path.getmtime(args.catalog), tz=timezone.utc
        ).isoformat(timespec="seconds"),
        "size": f"{os.path.getsize(args.catalog) / (1 << 20):.0f} MiB",
    }
    with open(report_md, "w", encoding="utf-8") as fh:
        fh.write(build_report(df, sample, allocations, args, catalog_id))

    # --- console summary (aggregates only — never the whole sample) ---------
    per_t = sample.groupby("target_id").size()
    lab_cat = sorted(set(df["disp"]) - {UNLABELED})
    lab_sam = sorted(set(sample["disp"]) - {UNLABELED})
    print(f"catalog rows: {len(df):,} | targets: {df['target_id'].nunique():,} | "
          f"dup uids: {int(df['uid'].duplicated().sum())}")
    print(f"sample: {len(sample):,} rows on {sample['target_id'].nunique():,} targets "
          f"(max {int(per_t.max())}/target, median {per_t.median():.0f})")
    for col in ("period_bin", "run_bin", "mag_bin", "mult_bin", "disp"):
        print(f"{col:12s}:", sample[col].value_counts().to_dict())
    print(f"labeled disposition values covered: {len(lab_sam)}/{len(lab_cat)} "
          f"({', '.join(lab_sam[:12])}{'...' if len(lab_sam) > 12 else ''})")
    print("\nwrote:")
    for p in (run_csv, meta_csv, report_md):
        print("  " + os.path.relpath(p, _REPO))
    return 0


if __name__ == "__main__":
    sys.exit(main())
