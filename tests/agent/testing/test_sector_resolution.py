#!/usr/bin/env python3
"""Regression test for DV-XML sector resolution (wrapper sector source).

Guards the two decoders the wrapper uses to pick the federated data sectors:

  * ``xml_observed_sectors`` -- the root ``sectorsObserved`` position-lookup
    table, character index ``i`` (0-indexed, from the *left*) = sector ``i``.
    The historical bug was decoding it the wrong way round (``int(sb, 2)``
    reads the leftmost character as the *most*-significant bit, i.e. bits from
    the *right*), which inverted the positions (e.g. ``[70, 82]`` -> ``[0, 12]``).
    This test asserts the correct (left) reading *and* that it differs from the
    old (right/binary) reading, so the regression is caught if anyone "simplifies"
    the decoder back into an ``int(sb, 2)``.
  * ``xml_planet_sectors`` -- the per-planet
    ``planetResults[@planetNumber=N]/differenceImageResults`` sector list.

It also asserts the two encodings agree, which is the invariant that lets the
wrapper prefer the root bitmask (primary) and fall back to the per-planet list.

Run:  .venv/bin/python tests/agent/testing/test_sector_resolution.py
"""
from __future__ import annotations

import os
import sys
import tempfile

_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_REPO, "inhouse"))

import inhouse_page_wrapper as w  # noqa: E402


def _write_dvxml(sector_bits: list[int], planet: int,
                 planet_sectors: list[int], with_root: bool) -> str:
    """Write a minimal DV XML to a temp file; return its path.

    ``sector_bits``  -- left-indexed positions of the '1's to place in the root
                        ``sectorsObserved`` string (length = max(sector_bits)+1).
    ``planet_sectors`` -- the per-planet differenceImageResults sectors.
    ``with_root``    -- if False the root attribute is omitted (fallback case).
    """
    length = (max(sector_bits) + 1) if (with_root and sector_bits) else 1
    sb = ["0"] * length
    for i in sector_bits:
        if 0 <= i < length:
            sb[i] = "1"
    sb = "".join(sb)
    root_attr = (" sectorsObserved=\"%s\"" % sb) if with_root else ""
    lines = ["<dvTargetResults id=\"0000000000000001\"%s>" % root_attr]
    lines.append("  <planetResults planetNumber=\"%d\">" % planet)
    for s in planet_sectors:
        lines.append("    <differenceImageResults sector=\"%d\"/>" % s)
    lines.append("  </planetResults>")
    lines.append("</dvTargetResults>")
    fd, path = tempfile.mkstemp(suffix=".xml", prefix="dvxml_")
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def test_observed_sectors_left_index_decode() -> None:
    """Root bitmask decodes as position i (from the left) = sector i."""
    target = [14, 15, 40, 41, 70, 82]
    path = _write_dvxml(target, 1, target, with_root=True)
    try:
        got = w.xml_observed_sectors(path)
        assert got == sorted(target), (got, target)
        # The historical bug read the SAME string the other way round (a binary
        # integer, leftmost char = most-significant bit -> bits from the right).
        # For this mask that reading is a different set, which is what proves the
        # decoding *direction* is meaningful and our left-index reading is right.
        n = int("".join(_bitset(target)), 2)
        right_index = [i for i in range(n.bit_length()) if (n >> i) & 1]
        assert sorted(got) != sorted(right_index), (
            "left- and right-index decoding must differ for this mask "
            "(otherwise the direction has no meaning)")
    finally:
        os.unlink(path)


def _bitset(sectors: list[int]) -> list[str]:
    """Left-indexed '1' positions -> the 0/1 character list (length=max+1)."""
    length = max(sectors) + 1
    sb = ["0"] * length
    for i in sectors:
        sb[i] = "1"
    return sb


def test_planet_sectors_difference_image() -> None:
    """Per-planet differenceImageResults sectors are read back exactly."""
    sectors = [14, 15, 40, 41, 70, 82]
    path = _write_dvxml(sectors, 1, sectors, with_root=True)
    try:
        assert w.xml_planet_sectors(path, 1) == sorted(sectors)
        # A different planet number must return nothing for this file.
        assert w.xml_planet_sectors(path, 2) == []
    finally:
        os.unlink(path)


def test_both_encodings_agree() -> None:
    """The root bitmask and per-planet list encode the same observed set."""
    sectors = [14, 15, 40, 41, 70, 82]
    path = _write_dvxml(sectors, 1, sectors, with_root=True)
    try:
        assert w.xml_observed_sectors(path) == w.xml_planet_sectors(path, 1) == sorted(sectors)
    finally:
        os.unlink(path)


def test_missing_root_falls_back_to_planet_list() -> None:
    """When the root attribute is absent, only the per-planet list survives."""
    sectors = [70, 82]
    path = _write_dvxml([], 1, sectors, with_root=False)
    try:
        assert w.xml_observed_sectors(path) == []
        assert w.xml_planet_sectors(path, 1) == sorted(sectors)
    finally:
        os.unlink(path)


def main() -> None:
    tests = [
        test_observed_sectors_left_index_decode,
        test_planet_sectors_difference_image,
        test_both_encodings_agree,
        test_missing_root_falls_back_to_planet_list,
    ]
    for t in tests:
        t()
        print("ok  %s" % t.__name__)
    print("\nPASS (%d sector-resolution regression checks)" % len(tests))


if __name__ == "__main__":
    main()
