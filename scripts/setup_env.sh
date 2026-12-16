#!/usr/bin/env bash
# =============================================================================
#  TESS-ExoClass -- one-command Python environment setup.
#
#  Creates a .venv at the repository root with the exact dependency set
#  defined in pyproject.toml (versions pinned by the committed uv.lock),
#  using uv (<https://docs.astral.sh/uv/>).  Everything else in this repo
#  is plain Python + files under code/ -- no build step.
#
#  Usage:
#    bash scripts/setup_env.sh           # create/refresh .venv (idempotent)
#    bash scripts/setup_env.sh --fresh   # delete .venv first, then recreate
#
#  What it does (in order):
#    1. installs uv itself if it is not on PATH (official installer, or
#       `pip install --user uv` as fallback),
#    2. ensures a CPython 3.12 interpreter exists (uv downloads a
#       standalone CPython if the system does not have one),
#    3. creates .venv (skipped when an existing 3.12 .venv is present
#       and --fresh was not given),
#    4. installs the locked dependency set into .venv (fast, offline-capable
#       once the uv cache is warm),
#    5. sanity-imports every top-level dependency.
#
#  Afterwards, run the code inside the venv -- canonical form:
#    uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --dry-run
#  (`.venv/bin/python …` or `source .venv/bin/activate` also work; users with
#  direnv get the activation automatically on `cd` via the committed .envrc).
# =============================================================================
set -euo pipefail

cd "$(dirname "$0")/.."        # repository root (where pyproject.toml lives)

PYTHON_VERSION="3.12"         # satisfies requires-python in pyproject.toml
FRESH=0
[[ "${1:-}" == "--fresh" || "${1:-}" == "-f" ]] && FRESH=1

if [[ ! -f pyproject.toml ]]; then
  echo "error: pyproject.toml not found -- run from a TESS-ExoClass checkout" >&2
  exit 1
fi

# --- 1) uv ---------------------------------------------------------------
if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found on PATH -- installing it now ..."
  if command -v curl >/dev/null 2>&1; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
  elif command -v python3 >/dev/null 2>&1 \
       && python3 -m pip --version >/dev/null 2>&1; then
    python3 -m pip install --user uv
  else
    echo "error: cannot install uv (need curl, or python3 with pip)" >&2
    echo "       (or install uv first:  https://docs.astral.sh/uv/getting-started/installation/)" >&2
    exit 1
  fi
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null 2>&1 || { echo "error: uv is still not on PATH" >&2; exit 1; }
echo "[1/5] uv: $(uv --version) ($(command -v uv))"

# --- 2) CPython 3.12 ------------------------------------------------------
echo "[2/5] ensuring CPython ${PYTHON_VERSION} (uv will download it if missing) ..."
# In some uv versions, managed-python download consent must be granted:
UV_PYTHON_DOWNLOADS=automatic uv python install "${PYTHON_VERSION}" \
  || uv python install "${PYTHON_VERSION}" --allow-python-downloads

# --- 3) virtualenv ---------------------------------------------------------
if [[ "${FRESH}" == "1" ]]; then
  echo "[3/5] --fresh: removing existing .venv"
  rm -rf .venv
fi
PY_MATCH=0
if [[ -x .venv/bin/python ]]; then
  VENV_PY=$(.venv/bin/python -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || echo "?")
  if [[ "$VENV_PY" == "${PYTHON_VERSION}" ]]; then
    PY_MATCH=1
    echo "[3/5] .venv already has CPython ${PYTHON_VERSION} -- reusing (use --fresh to recreate)"
  else
    echo "[3/5] existing .venv has Python ${VENV_PY}, need ${PYTHON_VERSION} -- recreating"
    rm -rf .venv
  fi
fi
if [[ "${PY_MATCH}" == "0" ]]; then
  uv venv --python "${PYTHON_VERSION}" .venv
fi

# --- 4) dependencies (locked) ---------------------------------------------
echo "[4/5] installing locked dependency set into .venv ..."
# --frozen: the committed uv.lock is AUTHORITATIVE -- install exactly the
# locked versions, no re-locking.  A plain `uv sync` re-resolves against the
# pyproject.toml *ranges* first, so a clean machine could silently pick
# newer-than-locked versions than the provenance runs used (parity-critical
# repo: e.g. numpy 2.6 over locked 2.5.4).  To intentionally move a dep:
# edit pyproject.toml, `uv lock`, then re-run this script.
# [tool.uv] package=false keeps uv from building anything.
uv sync --frozen --python "${PYTHON_VERSION}"

# --- 5) sanity check --------------------------------------------------------
echo "[5/5] verifying imports ..."
.venv/bin/python - <<'EOF'
import importlib, sys
mods = ["numpy", "scipy", "matplotlib", "astropy", "astroquery", "lightkurve",
        "h5py", "statsmodels", "pandas", "spectrum", "yaml", "requests",
        "pypdf", "ipykernel"]
# Keep this list in sync with [project] dependencies in pyproject.toml: setup
# must declare OK only when every core runtime dep is importable.  (2026-12-16:
# previously listed only 7 of the 14 declared deps -- the missing ones included
# statsmodels, the exact failure class of the "No module named 'statsmodels'"
# batch incident; a fresh env missing it would still have printed "environment OK".)
print("python   ", sys.version.split()[0])
for m in mods:
    mod = importlib.import_module(m)
    print("  %-12s %s" % (m, getattr(mod, "__version__", "?")))
print("environment OK")
EOF

echo
echo "Done.  Run the code inside the venv (canonical form):"
echo "  uv run python inhouse/inhouse_page_wrapper.py --csv tce_list.csv --dry-run"
echo "alternatives: '.venv/bin/python …' or 'source .venv/bin/activate';"
echo "direnv users get this automatically on 'cd' (committed .envrc)."
