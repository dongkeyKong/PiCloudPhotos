"""
test_harness.py - Permanent Living Test Suite for PiCloudPhotos
Adheres to Invariant 2 of the AI Systems Architect Protocol.
Zero external dependencies (runs with standard python -m unittest).
Executes in <1.0 second.
"""

import unittest
import os
import glob
import re

REPO_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

class TestPiCloudPhotosInvariants(unittest.TestCase):

    def setUp(self):
        self.compose_path = os.path.join(REPO_DIR, "docker-compose.yml")
        with open(self.compose_path, "r", encoding="utf-8") as f:
            self.compose_content = f.read()

        self.scripts = glob.glob(os.path.join(REPO_DIR, "*.sh")) + glob.glob(os.path.join(REPO_DIR, "backup", "*.sh"))

    # -------------------------------------------------------------------------
    # 1. Structural & Format Tests (Positive Invariants)
    # -------------------------------------------------------------------------
    def test_all_scripts_exist_and_have_shebang(self):
        """Verify each bash script starts with #!/usr/bin/env bash"""
        self.assertGreater(len(self.scripts), 4, "Expected at least 5 shell scripts in repository")
        for script in self.scripts:
            with open(script, "r", encoding="utf-8") as f:
                first_line = f.readline().strip()
            self.assertTrue(first_line.startswith("#!/usr/bin/env bash"), f"{script} missing bash shebang")

    def test_all_scripts_have_linux_lf_line_endings(self):
        """Verify scripts have zero Windows CRLF (\\r\\n) characters that break Linux bash execution"""
        for script in self.scripts:
            with open(script, "rb") as f:
                raw = f.read()
            self.assertNotIn(b"\r\n", raw, f"{script} contains CRLF line endings")

    def test_all_scripts_enable_strict_mode(self):
        """Verify all scripts use 'set -euo pipefail' for error safety"""
        for script in self.scripts:
            with open(script, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("set -euo pipefail", content, f"{script} missing 'set -euo pipefail'")

    # -------------------------------------------------------------------------
    # 2. Docker & Tailscale Zero-Trust Invariants
    # -------------------------------------------------------------------------
    def test_tailscale_network_mode_routing(self):
        """Verify immich-server routes exclusively through tailscale network stack"""
        self.assertIn('network_mode: "service:tailscale"', self.compose_content)
        self.assertIn('immich_tailscale', self.compose_content)

    def test_redis_healthcheck_alpine_compliance(self):
        """Verify redis healthcheck does not use invalid 'cmd' keyword in Alpine"""
        self.assertNotIn('test: cmd', self.compose_content)
        self.assertIn('["CMD", "redis-cli", "ping"]', self.compose_content)

    def test_machine_learning_resource_bounds(self):
        """Verify machine learning has memory limit and worker limits for Pi 4/5 stability"""
        self.assertIn('MACHINE_LEARNING_WORKERS', self.compose_content)
        self.assertIn('memory: 2048M', self.compose_content)

    def test_postgres_data_checksums_enabled(self):
        """Verify PostgreSQL data checksums are enabled for silent corruption detection"""
        self.assertIn("--data-checksums", self.compose_content)

    # -------------------------------------------------------------------------
    # 3. Storage & NVMe Safety Invariants (Negative / Adversarial Boundaries)
    # -------------------------------------------------------------------------
    def test_setup_nvme_protects_os_and_boot_disks(self):
        """Adversarial check: Ensure setup-nvme.sh refuses to format disk containing / or /boot"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("ROOT_SOURCE", src)
        self.assertIn("BOOT_SOURCE", src)
        self.assertIn("Refusing to format", src)

    def test_setup_nvme_fstab_has_nofail_for_headless_boot(self):
        """Ensure fstab entry uses 'nofail' so headless Pi never hangs on cold boot if NVMe is delayed"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("nofail", src)
        self.assertIn("x-systemd.device-timeout=15s", src)

    def test_setup_nvme_enables_fstrim_timer(self):
        """Ensure periodic SSD TRIM is enabled for NVMe flash endurance"""
        setup_script = os.path.join(REPO_DIR, "setup-nvme.sh")
        with open(setup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("fstrim.timer", src)

    # -------------------------------------------------------------------------
    # 4. Disaster Recovery & DLP Backup Invariants
    # -------------------------------------------------------------------------
    def test_backup_protects_against_empty_sync_wipe(self):
        """Adversarial check: Ensure run-backup.sh aborts if /mnt/nvme is unmounted"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("mountpoint -q /mnt/nvme", src)
        self.assertIn("--backup-dir", src)

    def test_backup_cron_uses_non_tty_docker_exec(self):
        """Ensure docker exec does not use -t flag which fails or corrupts SQL in cron"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("docker exec -i immich_postgres", src)
        self.assertNotIn("docker exec -t", src)
        self.assertNotIn("docker exec -it", src)

    def test_backup_has_concurrency_lockfile(self):
        """Ensure run-backup.sh acquires flock so overlapping nightly runs cannot corrupt sync"""
        backup_script = os.path.join(REPO_DIR, "backup", "run-backup.sh")
        with open(backup_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("flock -n", src)

    def test_restore_drops_connections_and_stops_containers(self):
        """Ensure restore-backup.sh terminates active connection contention before SQL replay"""
        restore_script = os.path.join(REPO_DIR, "backup", "restore-backup.sh")
        with open(restore_script, "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("docker compose stop", src)
        self.assertIn("pg_terminate_backend", src)

    # -------------------------------------------------------------------------
    # 5. Secrets Isolation Invariants
    # -------------------------------------------------------------------------
    def test_gitignore_protects_secrets_and_dumps(self):
        """Verify .env and database backups are never tracked in Git"""
        gitignore = os.path.join(REPO_DIR, ".gitignore")
        with open(gitignore, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f.readlines()]
        self.assertIn(".env", lines)
        self.assertIn("database_backups/", lines)


if __name__ == "__main__":
    unittest.main()
