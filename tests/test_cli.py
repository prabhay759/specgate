"""Phase 0: verify all subcommands are reachable and help works."""
import subprocess
import sys

import pytest


def _run(*args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "specgate.cli", *args],
        capture_output=True, text=True,
    )


class TestCliHelp:
    def test_help_exits_zero(self):
        r = _run("--help")
        assert r.returncode == 0

    def test_help_lists_all_subcommands(self):
        r = _run("--help")
        for cmd in ("init", "generate", "freeze", "check", "status"):
            assert cmd in r.stdout, f"'{cmd}' not in --help output"

    def test_hook_is_hidden_from_help(self):
        r = _run("--help")
        # hook is internal; it's listed but suppressed from help
        assert "harness_gate" not in r.stdout


class TestSubcommandReachability:
    """Each subcommand must be parseable (not raise 'unrecognized command')."""

    def test_init_help(self):
        r = _run("init", "--help")
        assert r.returncode == 0

    def test_generate_help(self):
        r = _run("generate", "--help")
        assert r.returncode == 0

    def test_freeze_help(self):
        r = _run("freeze", "--help")
        assert r.returncode == 0

    def test_check_help(self):
        r = _run("check", "--help")
        assert r.returncode == 0

    def test_status_help(self):
        r = _run("status", "--help")
        assert r.returncode == 0

    def test_unknown_subcommand_exits_nonzero(self):
        r = _run("doesnotexist")
        assert r.returncode != 0


class TestInit:
    def test_creates_specgate_dir(self, tmp_path):
        r = _run("init", str(tmp_path))
        assert (tmp_path / ".specgate").is_dir()
        assert (tmp_path / ".specgate" / "harness").is_dir()

    def test_creates_claude_settings(self, tmp_path):
        _run("init", str(tmp_path))
        settings = tmp_path / ".claude" / "settings.json"
        assert settings.exists()

    def test_init_is_idempotent(self, tmp_path):
        _run("init", str(tmp_path))
        r = _run("init", str(tmp_path))
        assert r.returncode == 0

    def test_existing_hooks_preserved(self, tmp_path):
        import json
        settings = tmp_path / ".claude" / "settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        existing = {
            "hooks": {
                "Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "other-tool"}]}]
            }
        }
        settings.write_text(json.dumps(existing))
        _run("init", str(tmp_path))
        data = json.loads(settings.read_text())
        cmds = [
            h.get("command")
            for entry in data["hooks"]["Stop"]
            for h in entry.get("hooks", [])
        ]
        assert "other-tool" in cmds, "Existing hook was clobbered"
        assert "specgate hook" in cmds, "specgate hook was not added"

    def test_init_twice_does_not_duplicate_hook(self, tmp_path):
        import json
        _run("init", str(tmp_path))
        _run("init", str(tmp_path))
        settings = tmp_path / ".claude" / "settings.json"
        data = json.loads(settings.read_text())
        cmds = [
            h.get("command")
            for entry in data["hooks"]["Stop"]
            for h in entry.get("hooks", [])
        ]
        assert cmds.count("specgate hook") == 1, "Hook duplicated on second init"
