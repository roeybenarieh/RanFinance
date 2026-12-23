"""Behavioral checks for the local development recipe."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class JustRunTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.temp = Path(self.temp_dir.name)
        self.state = self.temp / "admin-state"
        self.password_input = self.temp / "password-input"
        self.log = self.temp / "docker-log"
        docker = self.temp / "docker"
        docker.write_text(
            """#!/bin/sh
printf '%s\\n' "$*" >> "$DOCKER_LOG"
case "$*" in
  "compose up --build -d") ;;
  "compose exec -T db psql "*)
    if [ "${DB_ERROR:-}" = 1 ]; then
      echo "database unavailable" >&2
      exit 1
    fi
    cat "$ADMIN_STATE"
    ;;
  "compose exec -T api python -m portal.setup_admin --email "*)
    if [ "${PROVISION_ERROR:-}" = 1 ]; then
      echo "admin setup failed" >&2
      exit 1
    fi
    cat > "$PASSWORD_INPUT"
    printf 't\\n' > "$ADMIN_STATE"
    echo "Admin account created."
    ;;
  *) echo "Unexpected docker command: $*" >&2; exit 1 ;;
esac
"""
        )
        docker.chmod(0o755)
        self.env = {
            **os.environ,
            "PATH": f"{self.temp}{os.pathsep}{os.environ['PATH']}",
            "ADMIN_STATE": str(self.state),
            "PASSWORD_INPUT": str(self.password_input),
            "DOCKER_LOG": str(self.log),
        }

    def run_recipe(self):
        return subprocess.run(
            ["just", "--justfile", str(ROOT / "justfile"), "run"],
            env=self.env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_creates_requested_admin_and_preserves_it_on_the_next_run(self):
        self.state.write_text("f\n")

        first = self.run_recipe()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn(
            "python -m portal.setup_admin --email roey280404@gmail.com",
            self.log.read_text(),
        )
        self.assertEqual(
            self.password_input.read_text(), "321321321321\n321321321321\n"
        )
        self.assertNotIn("321321321321", first.stdout + first.stderr)

        self.password_input.unlink()
        second = self.run_recipe()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse(self.password_input.exists())
        self.assertIn("already exists", second.stdout)

    def test_existing_admin_is_not_overwritten(self):
        self.state.write_text("t\n")

        result = self.run_recipe()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.password_input.exists())
        self.assertIn("already exists", result.stdout)

    def test_database_failure_stops_the_recipe(self):
        self.state.write_text("f\n")
        self.env["DB_ERROR"] = "1"

        result = self.run_recipe()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("database unavailable", result.stderr)
        self.assertFalse(self.password_input.exists())
        self.assertNotIn("Open http://localhost:8080", result.stdout)

    def test_unexpected_database_response_stops_the_recipe(self):
        self.state.write_text("unexpected\n")

        result = self.run_recipe()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unable to determine", result.stderr)
        self.assertFalse(self.password_input.exists())

    def test_admin_setup_failure_stops_the_recipe(self):
        self.state.write_text("f\n")
        self.env["PROVISION_ERROR"] = "1"

        result = self.run_recipe()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("admin setup failed", result.stderr)
        self.assertNotIn("Open http://localhost:8080", result.stdout)


if __name__ == "__main__":
    unittest.main()
