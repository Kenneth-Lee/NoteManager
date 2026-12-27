"""Global pytest configuration.

Defaults `NMR_LANG=zh` so the existing 70+ test modules asserting Chinese UI
and CLI strings remain deterministic regardless of the host machine's locale.
Individual i18n tests can override or delete `NMR_LANG` via `monkeypatch`.
"""

from __future__ import annotations

import os

import pytest

from notemanager import i18n

os.environ.setdefault("NMR_LANG", "zh")


@pytest.fixture(autouse=True)
def _reset_i18n_process_state(monkeypatch):
    """Keep `NMR_LANG=zh` as baseline per test and reset process-level i18n state."""
    monkeypatch.setenv("NMR_LANG", os.environ.get("NMR_LANG", "zh"))
    i18n.set_default_language(None)
    i18n.set_configured_language("auto")
    yield
    i18n.set_default_language(None)
    i18n.set_configured_language("auto")
