"""Node-local environment indirection for the ``tests/agent`` evidence tooling.

Every evidence script used to hard-code this node's repo checkout
(`/nobackupp19/...`) and the local scratch area (`/tmp/opencode`).  This
helper makes both overridable so the same scripts run unmodified on
another machine (e.g. the macOS dev node or a fresh Grace Hopper
allocation):

  TEC_REPO     repo root (default: this node's checkout)
  TEC_SCRATCH  scratch dir (default: ``/tmp/opencode``; created on demand)

The defaults reproduce the historical behaviour exactly: an unmodified
environment on this node yields byte-identical paths.

The one-off historical debug scripts (``b_decomp_*``, ``*347538174.py``,
``*38680052.py``) reference frozen job dirs from their original evidence
sessions; they are deliberately left untouched (see the evidence table in
``inhouse/docs/iterations/reproduce_evidence.md``).
"""

import os

DEFAULT_REPO = "/nobackupp19/msaragoc/work_dir/TESS-ExoClass"
DEFAULT_SCRATCH = "/tmp/opencode"


def repo() -> str:
    """Repo root (TEC_REPO override; node default kept for compatibility)."""
    return os.environ.get("TEC_REPO", DEFAULT_REPO)


def scratch() -> str:
    """Scratch dir (TEC_SCRATCH override), created if missing."""
    d = os.environ.get("TEC_SCRATCH", DEFAULT_SCRATCH)
    os.makedirs(d, exist_ok=True)
    return d
