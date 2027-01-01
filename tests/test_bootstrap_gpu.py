"""Cross-distribution CUDA and ROCm provisioning tests across Ubuntu/Debian/WSL2."""

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "scripts"
LIB_OS = SCRIPTS / "lib" / "os_and_user.sh"
LIB_CUDA = SCRIPTS / "lib" / "cuda_helpers.sh"
LIB_ROCM = SCRIPTS / "lib" / "rocm_helpers.sh"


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


class TestCrossDistroCuda(unittest.TestCase):
    def _cuda_repo(self, os_release: str, is_wsl: bool = False):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "os-release").write_text(os_release, encoding="utf-8")
            (p / "proc-ver").write_text(
                "Linux 6.6.0-microsoft-standard-WSL2\n" if is_wsl else "Linux 6.14.0-generic\n",
                encoding="utf-8",
            )
            env = {
                "SHIRE_OS_RELEASE_PATH": str(p / "os-release"),
                "SHIRE_PROC_VERSION_PATH": str(p / "proc-ver"),
                "SHIRE_WSL_NVIDIA_SMI": str(p / "no-wsl-smi"),
                "SHIRE_CUDA_REPO": "", "SHIRE_CUDA_CODENAME": "",
            }
            return run_bash(f'source "{LIB_OS}"; source "{LIB_CUDA}"; shire_resolve_cuda_repo', env=env)

    def test_native_ubuntu_2204_2404_2604_and_debian12(self):
        cases = [
            ('ID=ubuntu\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\n', "ubuntu2204"),
            ('ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n', "ubuntu2404"),
            ('ID=ubuntu\nVERSION_ID="26.04"\nVERSION_CODENAME=resolute\n', "ubuntu2604"),
            ('ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n', "debian12"),
        ]
        for content, expected in cases:
            with self.subTest(expected=expected):
                res = self._cuda_repo(content, is_wsl=False)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), expected)

    def test_wsl2_uses_wsl_ubuntu_repo(self):
        res = self._cuda_repo('ID=ubuntu\nVERSION_ID="26.04"\nVERSION_CODENAME=resolute\n', is_wsl=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "wsl-ubuntu")

    def test_cuda_home_discovers_cuda_13(self):
        with tempfile.TemporaryDirectory() as td:
            prefix = Path(td)
            make_exec(prefix / "cuda-13.3" / "bin" / "nvcc")
            res = run_bash(
                f'source "{LIB_OS}"; source "{LIB_CUDA}"; shire_find_cuda_home',
                env={"SHIRE_CUDA_ROOT_PREFIX": str(prefix), "CUDA_HOME": "", "PATH": "/usr/bin:/bin"},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), str(prefix / "cuda-13.3"))

    def test_parse_cuda_arch_handles_decimal_caps(self):
        for cap, exp in [("8.9", "89"), ("9.0", "90"), ("12.0", "120"), ("8.6\n", "86"), ("", "native")]:
            res = subprocess.run(
                ["/bin/bash", "-euo", "pipefail", "-c", f'source "{LIB_CUDA}"; shire_parse_cuda_arch "$1"', "bash", cap],
                capture_output=True, text=True,
            )
            self.assertEqual(res.stdout.strip(), exp)


class TestCrossDistroRocm(unittest.TestCase):
    def _rocm_install(self, os_release: str):
        with tempfile.TemporaryDirectory() as td:
            os_rel = Path(td) / "os-release"
            os_rel.write_text(os_release, encoding="utf-8")
            env = {
                "SHIRE_OS_RELEASE_PATH": str(os_rel),
                "SHIRE_ROCM_VERSION": "", "SHIRE_ROCM_CODENAME": "", "SHIRE_ROCM_INSTALL_PKG": "",
            }
            return run_bash(
                f'source "{LIB_OS}"; source "{LIB_ROCM}"; shire_resolve_rocm_install; '
                'printf "%s|%s|%s|%s\\n" "$SHIRE_ROCM_RESOLVED_VERSION" "$SHIRE_ROCM_RESOLVED_CODENAME" '
                '"$SHIRE_ROCM_INSTALL_MODE" "$SHIRE_ROCM_RESOLVED_URL"',
                env=env,
            )

    def test_jammy_noble_724_and_resolute_31701(self):
        cases = [
            ('ID=ubuntu\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\n', "7.2.4", "jammy", "legacy-7x"),
            ('ID=ubuntu\nVERSION_ID="24.04"\nVERSION_CODENAME=noble\n', "7.2.4", "noble", "legacy-7x"),
            ('ID=ubuntu\nVERSION_ID="26.04"\nVERSION_CODENAME=resolute\n', "31.70.1", "resolute", "unified-31x"),
        ]
        for content, ver, code, mode in cases:
            with self.subTest(codename=code):
                res = self._rocm_install(content)
                self.assertEqual(res.returncode, 0, res.stderr)
                got_v, got_c, got_m, url = res.stdout.strip().split("|")
                self.assertEqual((got_v, got_c, got_m), (ver, code, mode))
                self.assertIn(f"/{ver}/ubuntu/{code}/amdgpu-install_", url)

    def test_rocm_home_discovers_core_102_layout(self):
        with tempfile.TemporaryDirectory() as td:
            opt = Path(td)
            make_exec(opt / "rocm" / "core-10.2" / "bin" / "rocminfo")
            make_exec(opt / "rocm" / "core-10.2" / "lib" / "llvm" / "bin" / "clang++")
            res = run_bash(
                f'source "{LIB_OS}"; source "{LIB_ROCM}"; rh=$(shire_find_rocm_home); hc=$(shire_find_hip_compiler "$rh"); printf "%s|%s\\n" "$rh" "$hc"',
                env={"SHIRE_ROCM_ROOT_PREFIX": str(opt), "ROCM_HOME": ""},
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(
                res.stdout.strip(),
                f"{opt}/rocm/core-10.2|{opt}/rocm/core-10.2/lib/llvm/bin/clang++",
            )

    def test_rocminfo_and_kfd_gfx_decoding(self):
        res = subprocess.run(
            ["/bin/bash", "-euo", "pipefail", "-c", f'source "{LIB_ROCM}"; shire_parse_rocminfo_gfx'],
            input="Agent 1\n  Name: gfx000\nAgent 2\n  Name: gfx1100\n",
            capture_output=True, text=True,
        )
        self.assertEqual(res.stdout.strip(), "gfx1100")
        for dec, exp in [("110000", "gfx1100"), ("100300", "gfx1030"), ("90010", "gfx90a")]:
            rk = subprocess.run(
                ["/bin/bash", "-euo", "pipefail", "-c", f'source "{LIB_ROCM}"; shire_decode_kfd_gfx_version "$1"', "bash", dec],
                capture_output=True, text=True,
            )
            self.assertEqual(rk.stdout.strip(), exp)


if __name__ == "__main__":
    unittest.main()
