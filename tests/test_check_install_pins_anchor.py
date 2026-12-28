"""A requirements path must name a maintained lock at the repository root.

The guard in scripts/check_install_pins.py matched by path suffix, so any path
that merely ended in a lock path counted: an arbitrary absolute path, a nested
copy, or a ".." walk out of the checkout. Each of those suppressed the
maintained-lock rules for a file nobody maintains. These are the shapes that must
stop counting, and the two places the repository itself relocates a lock, which
must still count.
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_install_pins.py"
spec = importlib.util.spec_from_file_location("check_install_pins_anchor", SCRIPT)
c = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = c  # dataclasses look up annotations here
spec.loader.exec_module(c)


class AnchoredLockPathTests(unittest.TestCase):
    def test_repository_relative_paths_match(self):
        for value in (
            "requirements/api.txt",
            "./requirements/api.txt",
            "requirements/../requirements/api.txt",
            "requirements\\api.txt",
        ):
            with self.subTest(value=value):
                self.assertEqual("requirements/api.txt", c.is_lock_path(value))

    def test_the_two_declared_copy_locations_still_match(self):
        # api106.yml checks this repository out again at helper/ and installs from
        # that copy; the Dockerfile COPYs requirements/api.txt to /tmp/requirements.
        self.assertEqual("requirements/api.txt", c.is_lock_path("helper/requirements/api.txt"))
        self.assertEqual("requirements/build.txt", c.is_lock_path("helper/requirements/build.txt"))
        self.assertEqual("requirements/api.txt", c.is_lock_path("/tmp/requirements/api.txt"))

    def test_shadow_paths_do_not_match(self):
        for value in (
            "/etc/requirements/api.txt",
            "/home/runner/work/x/y/requirements/api.txt",
            "vendor/requirements/api.txt",
            "sub/dir/requirements/api.txt",
            "../outside/requirements/api.txt",
            "helper/../../etc/requirements/api.txt",
            "..\\outside\\requirements\\api.txt",
            "C:\\work\\requirements\\api.txt",
            "",
        ):
            with self.subTest(value=value):
                self.assertIsNone(c.is_lock_path(value))

    def test_a_shadow_path_is_reported_as_an_unmaintained_requirement(self):
        unit = c.Unit(path="Dockerfile", line=1, text="", code=True, group="g")
        rules = c.check_install(
            "pip",
            ["--require-hashes", "-r", "vendor/requirements/api.txt"],
            unit,
            {},
        )
        self.assertIn(
            "requirements file is not a maintained lock: vendor/requirements/api.txt",
            rules,
        )

    def test_the_maintained_lock_still_satisfies_the_rules(self):
        unit = c.Unit(path="Dockerfile", line=1, text="", code=True, group="g")
        state: dict[str, bool] = {}
        rules = c.check_install(
            "pip",
            ["--require-hashes", "-r", "requirements/build.txt"],
            unit,
            state,
        )
        self.assertEqual([], rules)
        self.assertTrue(state.get("g"))


if __name__ == "__main__":
    unittest.main()
