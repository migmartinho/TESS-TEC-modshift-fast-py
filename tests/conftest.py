"""Test bootstrap: put the pipeline's ``code/`` directory on ``sys.path`` so
test modules can ``import modshift_page`` (and friends) regardless of the
directory pytest is launched from.

Also force a headless Matplotlib backend (the page renderer writes a PDF).
"""
import os
import sys

os.environ.setdefault("MPLBACKEND", "Agg")
os.environ.setdefault("MPLCONFIGDIR", "/tmp/opencode/matplotlib")

_HERE = os.path.abspath(os.path.dirname(__file__))
_CODE = os.path.abspath(os.path.join(_HERE, os.pardir, "code"))
if _CODE not in sys.path:
    sys.path.insert(0, _CODE)
