"""Cross-distribution bootstrap invariants, sudo-rs, and Python 3.12 resolver tests."""

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
LIB_OS = SCRIPTS / "lib" / "os_and_user.sh"
GATEWAY_PY = SCRIPTS / "gateway" / "gateway_python.sh"


def run_bash(snippet: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    return subprocess.run(
        ["/bin/bash", "-euo", "pipefail", "-c", snippet],
        capture_output=True, text=True, env=full_env,
    )


def make_exec(path: Path, body: str = "#!/usr/bin/env bash\nexit 0\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class TestDistributionIndependence(unittest.TestCase):
    def test_no_version_pinned_python_in_apt_lists(self):
        text = (SCRIPTS / "setup_host.sh").read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.lstrip().startswith("need_pkgs="):
                self.assertNotIn("python3.12", line)
                self.assertNotRegex(line, r"python3\.\d+")

    def test_no_sudo_dash_e_in_scripts_or_readme(self):
        offenders = [
            sh.relative_to(REPO).as_posix()
            for sh in SCRIPTS.rglob("*.sh")
            if "sudo -E" in sh.read_text(encoding="utf-8")
        ]
        if "sudo -E" in (REPO / "README.md").read_text(encoding="utf-8"):
            offenders.append("README.md")
        self.assertEqual(offenders, [], f"sudo -E still referenced in: {offenders}")

    def test_venv_installers_use_managed_python(self):
        for rel in (
            "scripts/open-webui/install_open_webui.sh",
            "scripts/open-webui/install_open_terminal.sh",
            "scripts/media/install_whisper.sh",
            "scripts/media/install_tools.sh",
            "scripts/media/install_comfyui.sh",
        ):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn("uv venv --managed-python --python", text, rel)
            self.assertIn("/usr/local/bin", text, rel)

    def test_gateway_scripts_use_gateway_python_resolver(self):
        for rel in (
            "scripts/gateway/start_router.sh",
            "scripts/gateway/start_workers_mcp.sh",
            "scripts/gateway/start_worktree_mcp.sh",
        ):
            text = (REPO / rel).read_text(encoding="utf-8")
            self.assertIn("gateway_python.sh", text, rel)
            execs = [l for l in text.splitlines() if l.strip().startswith("exec ")]
            self.assertTrue(execs, rel)
            for line in execs:
                self.assertNotIn("exec python3", line, rel)
                self.assertIn("$GATEWAY_PY", line, rel)

    def test_all_shell_scripts_parse(self):
        for sh in sorted(SCRIPTS.rglob("*.sh")):
            res = subprocess.run(["bash", "-n", str(sh)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"bash -n failed for {sh}: {res.stderr}")


class TestSudoRsAndGatewayPython(unittest.TestCase):
    def test_resolves_sudo_user_home_when_sudo_rs_resets_home_to_root(self):
        current_user = os.environ.get("USER") or subprocess.check_output(["id", "-un"], text=True).strip()
        expected_home = Path.home().as_posix()
        res = run_bash(
            f'source "{LIB_OS}"; shire_resolve_target_user; printf "%s|%s\\n" "$SHIRE_TARGET_USER" "$SHIRE_TARGET_HOME"',
            env={"HOME": "/root", "SUDO_USER": current_user, "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), f"{current_user}|{expected_home}")

    def test_setup_host_refuses_non_root_without_no_sudo(self):
        if os.geteuid() == 0:
            self.skipTest("Running as root")
        res = subprocess.run([str(SCRIPTS / "setup_host.sh")], capture_output=True, text=True)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("sudo ./scripts/setup_host.sh", res.stderr)

    def test_prefers_uv_managed_312_over_ubuntu_2604_system_314(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_bin = td_path / "bin"
            managed_py = make_exec(td_path / "uv-python" / "python3.12")
            make_exec(
                fake_bin / "uv",
                f'#!/usr/bin/env bash\n[[ "$1" == "python" && "$2" == "find" && "$3" == "--managed-python" ]] && {{ echo "{managed_py}"; exit 0; }}\nexit 1\n',
            )
            make_exec(fake_bin / "python3", "#!/usr/bin/env bash\nexit 0\n")
            res = run_bash(
                f'source "{GATEWAY_PY}"; gateway_python',
                env={"PATH": f"{fake_bin}:/usr/bin:/bin", "HOME": str(td_path), "SHIRE_GATEWAY_PYTHON": ""},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), str(managed_py))

    def test_rejects_ubuntu_2204_system_python_310_without_uv(self):
        with tempfile.TemporaryDirectory() as td:
            fake_bin = Path(td) / "bin"
            make_exec(fake_bin / "python3", "#!/usr/bin/env bash\nexit 1\n")
            res = run_bash(
                f'source "{GATEWAY_PY}"; gateway_python',
                env={"PATH": str(fake_bin), "HOME": td, "SHIRE_GATEWAY_PYTHON": ""},
            )
            self.assertNotEqual(res.returncode, 0)

    def test_honors_explicit_override(self):
        res = run_bash(f'source "{GATEWAY_PY}"; gateway_python', env={"SHIRE_GATEWAY_PYTHON": "/usr/bin/env"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "/usr/bin/env")


if __name__ == "__main__":
    unittest.main()
