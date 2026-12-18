"""The tests never read or write your directories: config = the template, data = a temp dir.

Your profile and your data live outside the repo (HARVEST_CONFIG, HARVEST_DATA or the XDG ones).
If the tests read them they would pass on one machine and fail on another, and if they wrote
them they would touch your search. They are set here, before any test imports `harvest.config`,
which is what resolves the paths on import.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ["HARVEST_CONFIG"] = str(Path(__file__).resolve().parents[1] / "profile.example")
os.environ["HARVEST_DATA"] = tempfile.mkdtemp(prefix="harvest-tests-")
