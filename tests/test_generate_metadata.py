import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INSTALLER_MARKER = "archived installer ran"


class InstallScriptTests(unittest.TestCase):
    """The generated install command must not need a system unzip, root, or sudo."""

    def test_extracts_and_runs_installer_without_unzip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            artifacts = root / "artifacts"
            artifacts.mkdir()
            (artifacts / "sima_frontend-3.0.0-py3-none-any.whl").write_bytes(b"fixture")
            (artifacts / "install_modelsdk_wheels.sh").write_text(
                f"echo '{INSTALLER_MARKER}'\n", encoding="utf-8"
            )
            subprocess.run(
                [sys.executable, str(ROOT / "scripts/generate_metadata.py"),
                 "--artifacts-dir", str(artifacts), "--output", str(artifacts / "metadata.json"),
                 "--version", "3.0.0", "--target-arch", "x86_64"],
                check=True, capture_output=True,
            )
            script = json.loads((artifacts / "metadata.json").read_text())["installation"]["script"]

            # A PATH with bash, python3 and coreutils only: no unzip, apt-get, or sudo.
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for name in ("bash", "mktemp", "rm"):
                os.symlink(shutil.which(name), bin_dir / name)
            python3 = bin_dir / "python3"
            python3.write_text(f'#!/bin/bash\nexec {sys.executable} "$@"\n', encoding="utf-8")
            python3.chmod(0o755)
            env = {"PATH": str(bin_dir)}
            # A CI Python (e.g. setup-python) finds libpython only through LD_LIBRARY_PATH.
            if "LD_LIBRARY_PATH" in os.environ:
                env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
            result = subprocess.run(
                [str(bin_dir / "bash"), "-c", script],
                cwd=artifacts, env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(INSTALLER_MARKER, result.stdout)
            self.assertNotIn("unzip", script)


if __name__ == "__main__":
    unittest.main()
