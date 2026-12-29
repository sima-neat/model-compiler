import json
import unittest
from pathlib import Path


SOURCE_JSON = Path(__file__).resolve().parents[1] / "scripts" / "source.json"


class SystemDependenciesTest(unittest.TestCase):
    def setUp(self) -> None:
        source = json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
        self.packages = source["system_dependencies"]["ubuntu"]

    def test_pyenv_fallback_has_git(self) -> None:
        # Hosts without the pinned Python, such as Debian 13, install it with
        # pyenv, whose installer stops when git is missing.
        self.assertIn("git", self.packages)

    def test_a65_segments_have_a_cross_compiler(self) -> None:
        self.assertIn("g++-aarch64-linux-gnu", self.packages)

    def test_glib_runtime_uses_a_name_shared_by_all_releases(self) -> None:
        # libglib2.0-0 became libglib2.0-0t64 in Ubuntu 24.04 and Debian 13, so
        # the installer's dpkg check would report the old name as missing.
        self.assertIn("libglib2.0-bin", self.packages)
        self.assertNotIn("libglib2.0-0", self.packages)


if __name__ == "__main__":
    unittest.main()
