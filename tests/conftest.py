"""Test bootstrap: put the in-house pipeline's ``inhouse/`` directory (and
the TEC chain's ``code/`` directory, which in-house modules such as
``tec_detrend`` depend on) on ``sys.path`` so test modules can
``import modshift_page`` (and friends) regardless of the directory pytest
is launched from.

Also force a headless Matplotlib backend (the page renderer writes a PDF).
"""
import os
import sys

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/opencode/matplotlib")

_HERE = os.path.abspath(os.path.dirname(__file__))
_ROOT = os.path.abspath(os.path.join(_HERE, os.pardir))
_INHOUSE = os.path.join(_ROOT, "inhouse")
_CODE = os.path.join(_ROOT, "code")
for _p in (_INHOUSE, _CODE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
