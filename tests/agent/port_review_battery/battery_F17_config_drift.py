"""P3 battery — F17: config-default vs engine-literal drift guard.

The in-house engine reads every tunable via
``config.cfgget(<section-var>, "<key>", <literal>)``.  The in-line ``<literal>``
is a *parity fallback*: the value used when a config section/key is absent, so
a code path that is never handed a config stays bit-identical.  By design that
literal must EQUAL ``config.DEFAULTS[<section>][<key>]`` — if the two ever
diverge, a run that does / does not pass a resolved config would silently
produce different statistics (the F17 "silent parity break" drift vector).

This battery AST-scans every ``inhouse/*.py`` for ``cfgget`` call sites,
resolves the section variable (``st→stats, mc→model, pg→page, fc→fit``),
evaluates each in-line default literal, and asserts it equals the matching
``config.DEFAULTS`` entry.  It fails (non-zero) on ANY drift, so it can gate
CI / a pre-commit hook and turns F17's "documented duplication" into an
automated invariant.

Run:  python tests/agent/port_review_battery/battery_F17_config_drift.py
"""
from __future__ import annotations

import ast
import os
import sys
from typing import Any, Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
INH = os.path.join(REPO, "inhouse")
sys.path.insert(0, INH)
import config  # noqa: E402

# The four engine section variables observed across inhouse/ (verified by
# grep: every cfgget call uses one of these).  Map to config.DEFAULTS keys.
SECTION_MAP = {"st": "stats", "mc": "model", "pg": "page", "fc": "fit"}


def _eval_literal(node: ast.expr) -> Any:
    """Safely evaluate a Python literal AST node (int/float/bool/None/list/tuple/str).

    Raises ``ValueError`` if the node is not a pure literal (e.g. a call or
    name) -- such a default is non-trivial and is reported, not asserted.
    """
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError) as e:
        raise ValueError("non-literal default: %r" % ast.dump(node)) from e


def _cfgget_sites(path: str) -> List[Tuple[str, str, Any, int]]:
    """Yield (section, key, default_literal, lineno) for each cfgget call site."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    sites: List[Tuple[str, str, Any, int]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "cfgget"
                and len(node.args) >= 3):
            continue
        sec_var = node.args[0]
        key_node = node.args[1]
        def_node = node.args[2]
        while isinstance(def_node, ast.UnaryOp) and isinstance(
                def_node.op, ast.USub):
            def_node = def_node.operand        # allow -0.5 defaults
        if not (isinstance(sec_var, ast.Name) and sec_var.id in SECTION_MAP
                and isinstance(key_node, ast.Constant)
                and isinstance(key_node.value, str)):
            continue
        try:
            default = _eval_literal(def_node)
        except ValueError:
            sites.append((SECTION_MAP[sec_var.id], key_node.value,
                          ("NONLITERAL", ast.dump(def_node)), node.lineno))
            continue
        sites.append((SECTION_MAP[sec_var.id], key_node.value, default,
                      node.lineno))
    return sites


def main() -> int:
    files = sorted(
        os.path.join(INH, f) for f in os.listdir(INH)
        if f.endswith(".py") and f != "config.py")
    n_sites = 0
    n_checked = 0
    failures: List[str] = []
    missing: List[str] = []
    nonliteral: List[str] = []

    # Collect the set of DEFAULTS keys per section for the "unknown key" check.
    defaults = {s: dict(v) for s, v in config.DEFAULTS.items()
                if isinstance(v, dict)}

    for path in files:
        rel = os.path.relpath(path, REPO)
        for section, key, default, lineno in _cfgget_sites(path):
            n_sites += 1
            if isinstance(default, tuple) and default and default[0] == "NONLITERAL":
                nonliteral.append("%s:%d  %s.%s  (non-literal default, not auto-checked)"
                                  % (rel, lineno, section, key))
                continue
            sec = defaults.get(section)
            if sec is None or key not in sec:
                missing.append("%s:%d  %s.%s (not a DEFAULTS key)"
                               % (rel, lineno, section, key))
                continue
            ref = sec[key]
            n_checked += 1
            if _values_equal(default, ref):
                continue
            failures.append(
                "%s:%d  %s.%s\n    engine literal = %r\n    DEFAULTS     = %r"
                % (rel, lineno, section, key, default, ref))

    print("F17 config-vs-literal drift scan")
    print("  engine files scanned : %d" % len(files))
    print("  cfgget sites found   : %d" % n_sites)
    print("  drift-checked        : %d" % n_checked)
    if missing:
        print("  MISSING from DEFAULTS (report, not a drift):")
        for m in missing:
            print("    " + m)
    if nonliteral:
        print("  NON-LITERAL defaults (skipped — review manually):")
        for m in nonliteral:
            print("    " + m)
    if failures:
        print("\n  *** DRIFT DETECTED (%d) — engine literal != config.DEFAULTS:"
              % len(failures))
        for f in failures:
            print("  " + f)
        print("\nFAIL")
        return 1
    if n_checked == 0:
        print("\n  (no cfgget sites resolved -- battery found nothing to gate)")
        print("WARN")
        return 2
    print("\nOK — every in-line parity fallback equals config.DEFAULTS")
    return 0


def _values_equal(a: Any, b: Any) -> bool:
    """Numeric-insensitive equality: int vs float compare by value; sequences
    element-wise; everything else by identity/equality."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_values_equal(x, y) for x, y in zip(a, b))
    return a == b


if __name__ == "__main__":
    raise SystemExit(main())
