"""Compatibility shim -- the page wrapper moved to ``inhouse_page_wrapper``.

``code/tec_chain_wrapper.py`` (read-only ground truth) imports
``TceRow``, ``parse_csv`` and ``resolve_seed_xml`` from ``tec_page_wrapper``
(``code/tec_chain_wrapper.py`` L79); it reuses the in-house CSV row contract
and product-acquisition layer by design. This shim keeps that import
resolving after the module rename, without touching ``code/``.

Import ``inhouse_page_wrapper`` directly for new code; the names re-exported
here are the same objects (module identity is preserved).
"""

from inhouse_page_wrapper import (  # noqa: F401
    TceRow,
    parse_csv,
    resolve_seed_xml,
)
