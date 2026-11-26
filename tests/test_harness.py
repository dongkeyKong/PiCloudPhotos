#!/usr/bin/env python3
"""
test_harness.py - Permanent Living Test Suite for PiCloudPhotos
Adheres to Invariant 2 of the AI Systems Architect Protocol.
Zero external dependencies (runs with standard python -m unittest).
Executes in <2 seconds on any OS (Linux, macOS, Windows).
"""

from __future__ import annotations

import glob
import gzip
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO_ROOT = pathlib.Path(REPO_DIR)


def find_bash_executable() -> str | None:
    """Locate a usable bash runtime on Linux, macOS, or Windows."""
    candidates: list[str] = []
    if os.name == "nt":
        for p in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files (x86)\Git\bin\bash.exe",
        ):
            if pathlib.Path(p).is_file():
                candidates.append(p)
        found = shutil.which("bash")
        if found and "system32" not in found.lower():
            candidates.append(found)
    else:
        found = shutil.which("bash")
        if found:
            candidates.append(found)

    for candidate in candidates:
        try:
            probe = subprocess.run(
                [candidate, "-c", "echo BASH_READY"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if probe.returncode == 0 and "BASH_READY" in probe.stdout:
                return candidate
        except OSError:
            continue
    return None


def to_bash_path(path: pathlib.Path) -> str:
    """Convert a host path into a bash-compatible POSIX path."""
    resolved = str(path.resolve())
    if os.name == "nt":
        drive, rest = os.path.splitdrive(resolved)
        if drive:
            return f"/{drive[0].lower()}{rest.replace(os.sep, '/')}"
    return resolved.replace(os.sep, "/")


class TestPiCloudPhotosInvariants(unittest.TestCase):
    """Static architecture, security, and DLP invariants across Compose and shell scripts."""

    def setUp(self) -> None:
        self.compose_path = os.path.join(REPO_DIR, "docker-compose.yml")
        with open(self.compose_path, "r", encoding="utf-8") as f:
            self.compose_content = f.read()

        self.scripts = glob.glob(os.path.join(REPO_DIR, "*.sh")) + glob.glob(
            os.path.join(REPO_DIR, "backup", "*.sh")
        )

    # -------------------------------------------------------------------------
    # 1. Structural & Format Tests (Positive Invariants)
    # -------------------------------------------------------------------------
    def test_all_scripts_exist_and_have_shebang(self) -> None:
        """Verify each bash script starts with #!/usr/bin/env bash"""
        self.assertGreater(len(self.scripts), 4, "Expected at least 5 shell scripts in repository")
        for script in self.scripts:
            with open(script, "r", encoding="utf-8") as f:
                first_line = f.readline().strip()
            self.assertTrue(
                first_line.startswith("#!/usr/bin/env bash"),
                f"{script} missing bash shebang",
            )

    def test_all_scripts_have_linux_lf_line_endings(self) -> None:
        """Verify scripts have zero Windows CRLF (\\r\\n) characters that break Linux bash execution"""
        for script in self.scripts:
            with open(script, "rb") as f:
                raw = f.read()
            self.assertNotIn(b"\r\n", raw, f"{script} contains CRLF line endings")

    def test_all_scripts_enable_strict_mode(self) -> None:
        """Verify all scripts use 'set -euo pipefail' for error safety"""
        for script in self.scripts:
            with open(script, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("set -euo pipefail", content, f"{script} missing 'set -euo pipefail'")

    # -------------------------------------------------------------------------
    # 2. Docker & Tailscale Zero-Trust Invariants
    # -------------------------------------------------------------------------
    def test_tailscale_network_mode_routing(self) -> None:
        """Verify immich-server routes exclusively through tailscale network stack"""
        self.assertIn('network_mode: "service:tailscale"', self.compose_content)
        self.assertIn("immich_tailscale", self.compose_content)

    def test_redis_healthcheck_alpine_compliance(self) -> None:
        """Verify redis healthcheck does not use invalid 'cmd' keyword in Alpine"""
        self.assertNotRegex(self.compose_content, r"test:\s*cmd\b")
        self.assertIn('["CMD", "redis-cli", "ping"]', self.compose_content)

    def test_database_healthcheck_cmd_shell(self) -> None:
        """Verify PostgreSQL healthcheck uses CMD-SHELL and proper equality test"""
        self.assertIn('["CMD-SHELL"', self.compose_content)
        self.assertRegex(
            self.compose_content,
            r'test\s+\\?"\$\$Chksum\\?"\s*=\s*\'0\'',
        )

    def test_immich_server_env_and_depends_on_healthchecks(self) -> None:
        """Verify immich-server environment wiring and healthcheck-gated depends_on"""
        self.assertIn("DB_HOSTNAME=database", self.compose_content)
        self.assertIn("REDIS_HOSTNAME=redis", self.compose_content)
        self.assertIn(
            "IMMICH_MACHINE_LEARNING_URL=http://immich-machine-learning:3003",
            self.compose_content,
        )
        self.assertRegex(
            self.compose_content,
            r"depends_on:\s*\n(?:\s+.*\n)*?\s+redis:\s*\n\s+condition:\s*service_healthy",
        )
        self.assertRegex(
            self.compose_content,
            r"depends_on:\s*\n(?:\s+.*\n)*?\s+database:\s*\n\s+condition:\s*service_healthy",
        )

    def test_immich_machine_learning_wiring(self) -> None:
        """Verify machine learning URL and resource limits for Pi 4/5 stability"""
        self.assertIn(
            "IMMICH_MACHINE_LEARNING_URL=http://immich-machine-learning:3003",
            self.compose_content,
        )
        self.assertIn("MACHINE_LEARNING_WORKERS", self.compose_content)
        self.assertIn("memory: 2048M", self.compose_content)
        self.assertIn("MACHINE_LEARNING_MODEL_TTL=300", self.compose_content)

    def test_docker_logging_rotation_prevents_flash_wear(self) -> None:
        """Verify Docker json-file log rotation caps log growth to protect SSD/SD card endurance"""
        self.assertIn('max-size: "10m"', self.compose_content)
        self.assertIn('max-file: "3"', self.compose_content)

    def test_redis_memory_clamping(self) -> None:
        """Verify Redis is clamped to 128MB to prevent unconstrained RAM exhaustion"""
        self.assertIn("--maxmemory 128mb", self.compose_content)

    def test_model_cache_offloaded_to_nvme(self) -> None:
        """Verify ML neural network weights cache is stored on NVMe to prevent MicroSD wear"""
        self.assertIn("MODEL_CACHE_LOCATION", self.compose_content)

    def test_postgres_data_checksums_and_shm(self) -> None:
        """Verify PostgreSQL data checksums and shm_size are configured for data safety"""
        self.assertIn("--data-checksums", self.compose_content)
        self.assertIn("shm_size: 128mb", self.compose_content)

    # -------------------------------------------------------------------------
    # 3. Storage & NVMe Safety Invariants (Negative / Adversarial Boundaries)
    # -------------------------------------------------------------------------
    def test_setup_nvme_protects_os_and_boot_disks(self) -> None:
        """Adversarial check: Ensure setup-nvme.sh refuses to format disk containing / or /boot"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("ROOT_SOURCE", src)
        self.assertIn("BOOT_SOURCE", src)
        self.assertIn("Refusing to format", src)
        self.assertIn(r"^/(boot(/firmware)?)?$", src)
        self.assertIn("[ ! -t 0 ]", src)

    def test_setup_nvme_fstab_has_nofail_for_headless_boot(self) -> None:
        """Ensure fstab entry uses 'nofail' and timeout so headless Pi never hangs on boot"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("nofail", src)
        self.assertIn("x-systemd.device-timeout=15s", src)

    def test_setup_nvme_enables_fstrim_timer(self) -> None:
        """Ensure periodic SSD TRIM is enabled for NVMe flash endurance"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("fstrim.timer", src)

    def test_storage_permissions_least_privilege(self) -> None:
        """Ensure postgres is 999:999 0700 and upload is 1000:1000 0750"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("999:999", src)
        self.assertIn("chmod 700 /mnt/nvme/immich/postgres", src)
        self.assertIn("chmod 750 /mnt/nvme/immich/upload", src)

    # -------------------------------------------------------------------------
    # 4. Disaster Recovery & DLP Backup Invariants
    # -------------------------------------------------------------------------
    def test_backup_protects_against_empty_sync_wipe(self) -> None:
        """Adversarial check: Ensure run-backup.sh aborts if /mnt/nvme is unmounted"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("mountpoint -q /mnt/nvme", src)
        self.assertIn("--backup-dir", src)
        self.assertIn("--max-delete 100", src)

    def test_backup_cron_uses_non_tty_docker_exec(self) -> None:
        """Ensure docker exec does not use -t flag which fails or corrupts SQL in cron"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("docker exec -i immich_postgres", src)
        self.assertNotIn("docker exec -t", src)
        self.assertNotIn("docker exec -it", src)
        self.assertIn("if [ -t 1 ]; then", src)
        self.assertIn("--stats-one-line", src)

    def test_backup_has_concurrency_lockfile(self) -> None:
        """Ensure run-backup.sh acquires flock so overlapping nightly runs cannot corrupt sync"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("flock -n", src)
        self.assertIn("/run/picloud-backup.lock", src)

    def test_restore_drops_connections_and_stops_containers(self) -> None:
        """Ensure restore-backup.sh terminates active connection contention before SQL replay"""
        restore_script = os.path.join(REPO_DIR, "backup", "restore-backup.sh")
        with open(restore_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("docker compose stop", src)
        self.assertIn("pg_terminate_backend", src)
        self.assertIn('grep -v -E "^(DROP|CREATE) ROLE', src)

    # -------------------------------------------------------------------------
    # 5. Secrets Isolation Invariants
    # -------------------------------------------------------------------------
    def test_gitignore_protects_secrets_and_dumps(self) -> None:
        """Verify .env and database backups are never tracked in Git"""
        gitignore = os.path.join(REPO_DIR, ".gitignore")
        with open(gitignore, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.readlines()]
        self.assertIn(".env", lines)
        self.assertIn("database_backups/", lines)

    def test_env_example_uses_safe_placeholder(self) -> None:
        """Ensure .env.example does not have predictable production password"""
        example_env = os.path.join(REPO_DIR, ".env.example")
        with open(example_env, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("DB_PASSWORD=GENERATE_ON_INSTALL", content)
        self.assertNotIn("DB_PASSWORD=SecureFamilyPass2026!", content)

    def test_all_compose_env_vars_defined_in_env_example(self) -> None:
        """Verify every ${VAR} referenced in docker-compose.yml exists in .env.example"""
        example_env = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
        defined_keys = {
            line.split("=", 1)[0].strip()
            for line in example_env.splitlines()
            if line.strip() and not line.strip().startswith("#") and "=" in line
        }
        referenced_vars = set(re.findall(r"\$\{([A-Z0-9_]+)(?::-[^}]*)?\}", self.compose_content))
        missing = referenced_vars - defined_keys
        self.assertEqual(missing, set(), f"Vars missing in .env.example: {missing}")


class TestCrossPlatformBoundaryVerification(unittest.TestCase):
    """Cross-platform deterministic verification of adversarial boundary guards."""

    def test_empty_gzip_dump_bypass_prevented(self) -> None:
        """gzip(b'') yields a valid >0-byte stream; verify scripts check uncompressed size > 0."""
        empty_gz = gzip.compress(b"")
        self.assertGreater(len(empty_gz), 0)
        self.assertEqual(gzip.decompress(empty_gz), b"")

        for rel in ("backup/run-backup.sh", "backup/restore-backup.sh"):
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("gzip -t", src, f"{rel} missing gzip -t check")
            self.assertRegex(
                src,
                r"gzip -dc .* \|\s*wc -c",
                f"{rel} must verify uncompressed dump payload > 0 bytes",
            )

    def test_restore_sql_identifier_sanitization_blocks_injection(self) -> None:
        """Verify DB_USERNAME and DB_DATABASE_NAME regex blocks SQL injection characters."""
        restore_sh = (REPO_ROOT / "backup" / "restore-backup.sh").read_text(encoding="utf-8")
        match = re.search(r'\[\[ ! "\$DB_USER" =~ (\^[^ ]+\$) \]\]', restore_sh)
        self.assertIsNotNone(match, "Expected strict identifier regex in restore-backup.sh")
        pattern = re.compile(match.group(1))  # type: ignore[union-attr]

        for valid in ("postgres", "immich", "immich_prod_1"):
            self.assertIsNotNone(pattern.match(valid))

        for adversarial in (
            "",
            "postgres; DROP DATABASE immich;--",
            "admin' OR '1'='1",
            "immich-db",
            "user$(whoami)",
        ):
            self.assertIsNone(pattern.match(adversarial), f"Allowed unsafe identifier: {adversarial}")


class TestBehavioralBoundaries(unittest.TestCase):
    """
    Live bash execution against mocked CLI shims in isolated temp directories.
    Automatically runs when a usable bash runtime is available (Linux/macOS/Git Bash).
    """

    bash_exe: str | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.bash_exe = find_bash_executable()
        if cls.bash_exe is None:
            raise unittest.SkipTest("Usable bash runtime unavailable in current environment")

    def _create_sandbox(self) -> tuple[tempfile.TemporaryDirectory[str], pathlib.Path, pathlib.Path]:
        tmpdir = tempfile.TemporaryDirectory(prefix="picloud_test_")
        root = pathlib.Path(tmpdir.name)
        bin_dir = root / "bin"
        nvme_dir = root / "mnt" / "nvme"
        bin_dir.mkdir(parents=True)
        (nvme_dir / "immich" / "upload").mkdir(parents=True)
        (nvme_dir / "immich" / "database_backups").mkdir(parents=True)
        return tmpdir, bin_dir, nvme_dir

    def _write_mock(self, bin_dir: pathlib.Path, name: str, body: str) -> None:
        path = bin_dir / name
        path.write_text("#!/usr/bin/env bash\n" + body.lstrip("\n"), encoding="utf-8", newline="\n")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def _prepare_backup_copy(self, root: pathlib.Path, nvme_dir: pathlib.Path) -> pathlib.Path:
        repo_copy = root / "repo"
        backup_dir = repo_copy / "backup"
        backup_dir.mkdir(parents=True)
        (repo_copy / ".env").write_text(
            "DB_USERNAME=postgres\n"
            f"UPLOAD_LOCATION={to_bash_path(nvme_dir / 'immich' / 'upload')}\n"
            "NTFY_TOPIC=https://ntfy.sh/test-topic\n",
            encoding="utf-8",
            newline="\n",
        )
        src = (REPO_ROOT / "backup" / "run-backup.sh").read_text(encoding="utf-8")
        nvme_posix = to_bash_path(nvme_dir)
        patched = src.replace("/mnt/nvme", nvme_posix).replace(
            'export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"',
            'export PATH="${TEST_MOCK_BIN}:$PATH"',
        )
        target = backup_dir / "run-backup.sh"
        target.write_text(patched, encoding="utf-8", newline="\n")
        target.chmod(target.stat().st_mode | stat.S_IXUSR)
        return target

    def _run_bash(
        self,
        cmd_args: list[str],
        mock_bin: pathlib.Path,
        extra_env: dict[str, str] | None = None,
        stdin_data: str = "",
    ) -> subprocess.CompletedProcess[str]:
        assert self.bash_exe is not None
        env = os.environ.copy()
        mock_posix = to_bash_path(mock_bin)
        env["TEST_MOCK_BIN"] = mock_posix
        env["PATH"] = f"{mock_posix}{os.pathsep}{env.get('PATH', '')}"
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [self.bash_exe, *cmd_args],
            input=stdin_data,
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
        )

    def test_run_backup_non_tty_cron_success(self) -> None:
        tmpdir, bin_dir, nvme_dir = self._create_sandbox()
        self.addCleanup(tmpdir.cleanup)
        log_file = pathlib.Path(tmpdir.name) / "calls.log"
        log_posix = to_bash_path(log_file)

        self._write_mock(bin_dir, "mountpoint", "exit 0\n")
        self._write_mock(bin_dir, "flock", "exit 0\n")
        self._write_mock(
            bin_dir,
            "docker",
            f'echo "docker $*" >> "{log_posix}"\n'
            'if [[ "$*" == *" -t"* ]] || [[ "$*" == *"-it"* ]]; then echo "TTY_FORBIDDEN" >&2; exit 99; fi\n'
            'echo "-- PostgreSQL database dump"\n'
            'echo "CREATE TABLE users (id int);"\n',
        )
        self._write_mock(bin_dir, "rclone", f'echo "rclone $*" >> "{log_posix}"\nexit 0\n')
        self._write_mock(bin_dir, "curl", f'echo "curl $*" >> "{log_posix}"\nexit 0\n')

        script = self._prepare_backup_copy(pathlib.Path(tmpdir.name), nvme_dir)
        lock_posix = to_bash_path(pathlib.Path(tmpdir.name) / "backup.lock")
        res = self._run_bash(
            [to_bash_path(script)],
            bin_dir,
            extra_env={"PICLOUD_LOCK_FILE": lock_posix},
        )
        self.assertEqual(res.returncode, 0, f"stderr: {res.stderr}\nstdout: {res.stdout}")

        calls = log_file.read_text(encoding="utf-8")
        self.assertIn("docker exec -i immich_postgres pg_dumpall", calls)
        self.assertIn("--stats-one-line", calls)
        self.assertNotIn("--progress", calls)
        self.assertIn("--backup-dir", calls)
        self.assertIn("--max-delete 100", calls)

    def test_run_backup_rejects_empty_database_dump(self) -> None:
        tmpdir, bin_dir, nvme_dir = self._create_sandbox()
        self.addCleanup(tmpdir.cleanup)
        rclone_flag = pathlib.Path(tmpdir.name) / "rclone_called"

        self._write_mock(bin_dir, "mountpoint", "exit 0\n")
        self._write_mock(bin_dir, "flock", "exit 0\n")
        self._write_mock(bin_dir, "docker", "exit 0\n")
        self._write_mock(bin_dir, "rclone", f'touch "{to_bash_path(rclone_flag)}"\nexit 0\n')

        script = self._prepare_backup_copy(pathlib.Path(tmpdir.name), nvme_dir)
        lock_posix = to_bash_path(pathlib.Path(tmpdir.name) / "backup.lock")
        res = self._run_bash(
            [to_bash_path(script)],
            bin_dir,
            extra_env={"PICLOUD_LOCK_FILE": lock_posix},
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("empty or corrupt", res.stderr.lower())
        self.assertFalse(rclone_flag.exists())

    def test_run_backup_aborts_when_nvme_unmounted(self) -> None:
        tmpdir, bin_dir, nvme_dir = self._create_sandbox()
        self.addCleanup(tmpdir.cleanup)
        side_effect_flag = pathlib.Path(tmpdir.name) / "ran_downstream"

        self._write_mock(bin_dir, "mountpoint", "exit 1\n")
        self._write_mock(bin_dir, "flock", "exit 0\n")
        self._write_mock(bin_dir, "docker", f'touch "{to_bash_path(side_effect_flag)}"\nexit 0\n')
        self._write_mock(bin_dir, "rclone", f'touch "{to_bash_path(side_effect_flag)}"\nexit 0\n')
        self._write_mock(bin_dir, "curl", "exit 0\n")

        script = self._prepare_backup_copy(pathlib.Path(tmpdir.name), nvme_dir)
        lock_posix = to_bash_path(pathlib.Path(tmpdir.name) / "backup.lock")
        res = self._run_bash(
            [to_bash_path(script)],
            bin_dir,
            extra_env={"PICLOUD_LOCK_FILE": lock_posix},
        )
        self.assertEqual(res.returncode, 1)
        self.assertIn("not mounted", res.stderr.lower())
        self.assertFalse(side_effect_flag.exists())

    def test_setup_nvme_root_and_boot_format_guards(self) -> None:
        tmpdir, bin_dir, _ = self._create_sandbox()
        self.addCleanup(tmpdir.cleanup)

        src = (REPO_ROOT / "setup-nvme.sh").read_text(encoding="utf-8")
        guard_start = src.index("# CRITICAL SAFETY CHECK:")
        guard_end = src.index('echo -e "\\n${YELLOW}[!] WARNING:')
        guard_code = src[guard_start:guard_end]

        harness = pathlib.Path(tmpdir.name) / "guard_check.sh"
        harness.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            'RED=""\nNC=""\n'
            'DISK="$1"\n'
            + guard_code
            + '\necho "ALLOWED:$DISK"\n',
            encoding="utf-8",
            newline="\n",
        )

        self._write_mock(
            bin_dir,
            "findmnt",
            'target="${@: -1}"\n'
            'if [ "$target" = "/" ]; then echo "/dev/mmcblk0p2"; fi\n'
            'if [ "$target" = "/boot/firmware" ]; then echo "/dev/mmcblk0p1"; fi\n'
            'if [ "$target" = "/boot" ]; then echo "/dev/sda1"; fi\n',
        )
        self._write_mock(
            bin_dir,
            "lsblk",
            'disk="${@: -1}"\n'
            'case "$disk" in\n'
            '  /dev/mmcblk0) printf "/\\n/boot/firmware\\n" ;;\n'
            '  /dev/sda) printf "/boot\\n" ;;\n'
            '  /dev/sdb) printf "/mnt/other\\n" ;;\n'
            '  /dev/nvme1n1) printf "\\n" ;;\n'
            "esac\n",
        )

        harness_posix = to_bash_path(harness)
        for dangerous_disk in ("/dev/mmcblk0", "/dev/sda", "/dev/sdb"):
            res = self._run_bash([harness_posix, dangerous_disk], bin_dir)
            self.assertNotEqual(res.returncode, 0, f"Guard MUST reject {dangerous_disk}")

        res_ok = self._run_bash([harness_posix, "/dev/nvme1n1"], bin_dir)
        self.assertEqual(res_ok.returncode, 0, f"stderr: {res_ok.stderr}")
        self.assertIn("ALLOWED:/dev/nvme1n1", res_ok.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
