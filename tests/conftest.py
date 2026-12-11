"""Shared pytest configuration: add the repo root to sys.path so tests can
``import scripts.drift_check`` without an install step."""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "drift_check"

# CI sets DTD_REQUIRE_TEST_DEPS=1 so a missing optional test dependency
# fails the run instead of letting pytest.importorskip silently drop the
# modules that need it (#165).
if os.environ.get("DTD_REQUIRE_TEST_DEPS") == "1":
    import jinja2  # noqa: F401
    import yaml  # noqa: F401
    import jsonschema  # noqa: F401
