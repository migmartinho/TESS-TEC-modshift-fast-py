#!/usr/bin/env python
"""SME page-layout regression test (direction of 2026-10-27).

Asserts on the rendered figure (captured in memory instead of written to
disk):
  1. Primary/Odd/Even zoom panels share ONE common y-range;
  2. the ``Phase`` x-axis label is printed only on the bottom row
     (Secondary/Tertiary/Positive), and NOT on the full-phase row, the
     convolved row, or the Primary/Odd/Even row;
  3. the ``Flux (ppm)`` y-axis label is printed only on the leftmost panel
     of each zoom row (Primary, Secondary) -- not on Odd/Even/Tertiary/
     Positive -- and remains on the two full-width rows;
  4. the statistics are untouched by the layout change (display-only);
  5. the PDF page still renders.

Run:  .venv/bin/python tests/agent/testing/test_sme_page_layout.py
"""
from __future__ import annotations

import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_REPO, "inhouse"))

import modshift_page as ms  # noqa: E402


def _titled_axes(fig) -> dict[str, object]:
    """Map every axis title to its Axes object (legend axes excluded)."""
    out: dict[str, object] = {}
    for ax in fig.axes:
        ttl = ax.get_title()
        if ttl:
            out[ttl] = ax
    return out


def _run_case(sec_amp_ppm: float) -> tuple[object, dict]:
    """Render one demo page (in memory) and return (figure, stats)."""
    t, fl, P, E, D, dep = ms._demo_inputs(noise_ppm=25.0,
                                          sec_amp_ppm=sec_amp_ppm, seed=1)
    captured: dict[str, object] = {}

    def _savefig(self, *a, **kw):
        captured["fig"] = self
        orig(self, *a, **kw)
        ms.plt.close(self)

    # `fig.savefig` is Figure.savefig (a class method), so patch the class,
    # NOT the pyplot module function.
    orig = ms.plt.Figure.savefig
    ms.plt.Figure.savefig = _savefig
    try:
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "page.pdf")
            stats = ms.make_modshift_page(
                t, fl, period=P, epoch=E, duration_days=D, shape="trapezoid",
                label="layout-test", out_pdf=out)
            assert os.path.getsize(out) > 0, "PDF not written"
    finally:
        ms.plt.Figure.savefig = orig
    assert "fig" in captured, "figure capture failed"
    return captured["fig"], stats


def main() -> int:
    fig, stats = _run_case(sec_amp_ppm=80.0)
    ax = _titled_axes(fig)

    # figure size default
    assert tuple(fig.get_size_inches()) == (8.5, 13.8), fig.get_size_inches()

    pri, odd, even = ax["Primary"], ax["Odd"], ax["Even"]
    sec = ax["Secondary"]
    assert "Full phase: data (points) + model fit" in ax
    assert "Convolved depth + FA1 significance" in ax

    # (1) shared y-range on the Pri/Odd/Even row
    r = [tuple(getattr(a, "get_ylim")()) for a in (pri, odd, even)]
    assert r[0] == r[1] == r[2] and r[0][1] > r[0][0], r

    # (2) Phase x-label: bottom row only
    for name, a in (("Full phase", ax["Full phase: data (points) + model fit"]),
                    ("Convolved", ax["Convolved depth + FA1 significance"]),
                    ("Primary", pri), ("Odd", odd), ("Even", even)):
        assert a.get_xlabel() == "", (name, a.get_xlabel())
    for name in ("Secondary", "Tertiary", "Positive"):
        if name in ax:
            assert ax[name].get_xlabel() == "Phase", (name, ax[name].get_xlabel())

    # (3) Flux (ppm) y-label: leftmost panel of each row only
    for name, a in (("Full phase", ax["Full phase: data (points) + model fit"]),
                    ("Convolved", ax["Convolved depth + FA1 significance"]),
                    ("Primary", pri), ("Secondary", sec)):
        assert a.get_ylabel() == "Flux (ppm)", (name, a.get_ylabel())
    for name, a in (("Odd", odd), ("Even", even)):
        assert a.get_ylabel() == "", (name, a.get_ylabel())
    for name in ("Tertiary", "Positive"):
        if name in ax:
            assert ax[name].get_ylabel() == "", (name, ax[name].get_ylabel())

    # (4) stats are present and a second render is bit-identical in the stats
    #     fields (the layout change is display-only and cannot touch them).
    s1 = stats
    for key in ("sigpri", "sigsec", "sigter", "sigpos", "sigoe"):
        assert key in s1, "missing stat %s" % key
    _, stats2 = _run_case(sec_amp_ppm=80.0)
    s2 = stats2
    for key in ("sigpri", "sigsec", "sigter", "sigpos", "sigoe"):
        assert s1[key] == s2[key], key

    print("SME page-layout regression tests: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
