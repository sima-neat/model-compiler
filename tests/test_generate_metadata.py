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


def write_tool(bin_dir, name, body):
    tool = bin_dir / name
    tool.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
    tool.chmod(0o755)


class InstallScriptUnzipTests(unittest.TestCase):
    """The generated install command must get unzip before it extracts the archive."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        artifacts = self.root / "artifacts"
        artifacts.mkdir()
        (artifacts / "sima_frontend-3.0.0-py3-none-any.whl").write_bytes(b"fixture")
        # The archived installer would install unzip too late, so it only reports that it ran.
        (artifacts / "install_modelsdk_wheels.sh").write_text(
            f"echo '{INSTALLER_MARKER}'\n", encoding="utf-8"
        )
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/generate_metadata.py"),
             "--artifacts-dir", str(artifacts), "--output", str(artifacts / "metadata.json"),
             "--version", "3.0.0", "--target-arch", "x86_64"],
            check=True, capture_output=True,
        )
        self.script = json.loads((artifacts / "metadata.json").read_text())["installation"]["script"]
        self.workdir = artifacts
        self.bin = self.root / "bin"
        self.bin.mkdir()
        # A PATH with only these tools, so the host's own unzip is not found.
        for name in ("bash", "mktemp", "rm", "env", "cat", "chmod", "true"):
            os.symlink(shutil.which(name), self.bin / name)
        self.apt_log = self.root / "apt.log"
        # The fake apt-get logs its calls and "installs" unzip as a Python extractor.
        write_tool(self.bin, "apt-get", f"""
echo "$*" >> {self.apt_log}
if [ "$1" = install ]; then
  cat > {self.bin}/unzip <<'UNZIP'
#!/bin/bash
exec {sys.executable} -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[2]).extractall(sys.argv[4])' "$@"
UNZIP
  chmod +x {self.bin}/unzip
fi""")

    def run_script(self, uid, sudo=None):
        write_tool(self.bin, "id", f"echo {uid}")
        if sudo == "passwordless":
            write_tool(self.bin, "sudo", '[ "$1" = -n ] && shift; exec "$@"')
        elif sudo == "password":
            write_tool(self.bin, "sudo", "echo 'sudo: a password is required' >&2; exit 1")
        env = {"PATH": str(self.bin)}
        # A CI Python (e.g. setup-python) finds libpython only through LD_LIBRARY_PATH.
        if "LD_LIBRARY_PATH" in os.environ:
            env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
        return subprocess.run(
            [str(self.bin / "bash"), "-c", self.script],
            cwd=self.workdir, env=env, capture_output=True, text=True,
        )

    def apt_calls(self):
        return self.apt_log.read_text().splitlines() if self.apt_log.exists() else []

    def test_root_installs_unzip_before_extracting(self):
        result = self.run_script(uid=0)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.apt_calls(), ["update", "install -y unzip"])
        self.assertIn(INSTALLER_MARKER, result.stdout)

    def test_passwordless_sudo_installs_unzip_before_extracting(self):
        result = self.run_script(uid=1000, sudo="passwordless")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.apt_calls(), ["update", "install -y unzip"])
        self.assertIn(INSTALLER_MARKER, result.stdout)

    def test_present_unzip_skips_installation(self):
        self.run_script(uid=0)
        self.apt_log.unlink(missing_ok=True)
        result = self.run_script(uid=1000)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.apt_calls(), [])
        self.assertIn(INSTALLER_MARKER, result.stdout)

    def test_without_privileges_fails_with_the_install_command(self):
        for sudo in (None, "password"):
            with self.subTest(sudo=sudo):
                result = self.run_script(uid=1000, sudo=sudo)
                self.assertEqual(result.returncode, 1)
                self.assertIn("sudo apt-get update && sudo apt-get install -y unzip", result.stderr)
                self.assertEqual(self.apt_calls(), [])
                self.assertNotIn(INSTALLER_MARKER, result.stdout)


if __name__ == "__main__":
    unittest.main()
