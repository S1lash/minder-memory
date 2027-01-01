"""A skill name the engine shipped before the product was renamed."""

from __future__ import annotations

import sys

from ._install_fixture import REPO

sys.path.insert(0, str(REPO / "scripts"))
from lib import ownership  # noqa: E402

FORMER_SKILL = next(n for n in ownership.ENGINE_LEGACY_HARNESS["skills"] if n.endswith("-save"))
