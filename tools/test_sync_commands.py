import os
import sys

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
import sync_commands

SKILL_FIXTURE = """---
name: demo
description: Demo skill
argument-hint: "[branch]"
---

Body line with {{args}} placeholder.
"""


def _make_skills(tmp_path):
    skills = tmp_path / "skills"
    (skills / "demo").mkdir(parents=True)
    (skills / "demo" / "SKILL.md").write_text(SKILL_FIXTURE, encoding="utf-8")
    return skills


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_generate_writes_command_with_frontmatter(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_commands, "format_generated_commands", lambda d: None)
    skills = _make_skills(tmp_path)
    out = tmp_path / "commands"
    sync_commands.generate(str(skills), str(out))
    content = _read(out / "demo.md")
    assert "description: Demo skill" in content
    assert 'argument-hint: "[branch]"' in content
    assert "$ARGUMENTS placeholder." in content
    assert "{{args}}" not in content


def test_check_true_when_in_sync(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_commands, "format_generated_commands", lambda d: None)
    skills = _make_skills(tmp_path)
    commands = tmp_path / "commands"
    sync_commands.generate(str(skills), str(commands))
    assert sync_commands.check(str(skills), str(commands)) is True


def test_check_false_on_drift_and_does_not_mutate(tmp_path, monkeypatch):
    # The gate runs targets in parallel; a check that deletes/regenerates
    # .claude/commands races readers (markdownlint) and causes ENOENT flakes.
    monkeypatch.setattr(sync_commands, "format_generated_commands", lambda d: None)
    skills = _make_skills(tmp_path)
    commands = tmp_path / "commands"
    sync_commands.generate(str(skills), str(commands))
    drifted = commands / "demo.md"
    drifted.write_text("stale contents\n", encoding="utf-8")
    assert sync_commands.check(str(skills), str(commands)) is False
    assert _read(drifted) == "stale contents\n"


def test_check_false_when_commands_dir_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_commands, "format_generated_commands", lambda d: None)
    skills = _make_skills(tmp_path)
    assert sync_commands.check(str(skills), str(tmp_path / "nope")) is False


def test_ensure_skills_symlink_creates_link(tmp_path):
    link_path = tmp_path / ".claude" / "skills"
    sync_commands.ensure_skills_symlink(str(link_path))
    assert link_path.is_symlink()
    assert os.readlink(str(link_path)) == os.path.join("..", ".agents", "skills")
    # Idempotent call
    sync_commands.ensure_skills_symlink(str(link_path))
    assert link_path.is_symlink()


def test_parse_markdown_no_frontmatter():
    yaml_data, body = sync_commands.parse_markdown("just body")
    assert yaml_data == {}
    assert body == "just body"


def test_parse_markdown_with_frontmatter():
    yaml_data, body = sync_commands.parse_markdown("---\ndescription: test\n---\nbody text")
    assert yaml_data == {"description": "test"}
    assert body == "body text"


def test_generate_replaces_args(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    skill_dir = skills_dir / "my_skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text(
        "---\ndescription: my desc\nargument-hint: \"[hint]\"\n---\nbody {{args}}"
    )

    target_dir = tmp_path / "commands"
    sync_commands.generate(str(skills_dir), str(target_dir))

    command_file = target_dir / "my_skill.md"
    assert command_file.exists()
    content = command_file.read_text()
    assert "description: my desc" in content
    assert 'argument-hint: "[hint]"' in content
    assert "body $ARGUMENTS" in content


def test_generate_handles_quotes_in_arg_hint(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    skill_dir = skills_dir / "my_skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("---\nargument-hint: '\"<val>\"'\n---\nbody")

    target_dir = tmp_path / "commands"
    sync_commands.generate(str(skills_dir), str(target_dir))

    command_file = target_dir / "my_skill.md"
    content = command_file.read_text()
    yaml_data, _ = sync_commands.parse_markdown(content)
    assert "<val>" in yaml_data.get("argument-hint", "")
    assert any(
        variant in content
        for variant in [
            'argument-hint: \'"<val>"\'',
            'argument-hint: "\\"<val>\\""',
        ]
    )


def test_generate_cleans_target_dir(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()

    target_dir = tmp_path / "commands"
    target_dir.mkdir()
    (target_dir / "stale.md").write_text("old")

    sync_commands.generate(str(skills_dir), str(target_dir))
    assert not (target_dir / "stale.md").exists()


def test_check_returns_true_on_match(tmp_path):
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    skill_dir = skills_dir / "my_skill"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("---\ndescription: my desc\n---\nbody")

    target_dir = tmp_path / "commands"
    sync_commands.generate(str(skills_dir), str(target_dir))

    assert sync_commands.check(str(skills_dir), str(target_dir))


def test_format_generated_commands_empty_dir(tmp_path):
    target_dir = tmp_path / "commands"
    target_dir.mkdir()
    sync_commands.format_generated_commands(str(target_dir))


def test_format_generated_commands_no_npx(tmp_path, monkeypatch, capsys):
    target_dir = tmp_path / "commands"
    target_dir.mkdir()
    (target_dir / "test.md").write_text("test")

    import subprocess

    def mock_run(*args, **kwargs):
        raise FileNotFoundError("npx not found")

    monkeypatch.setattr(subprocess, "run", mock_run)

    sync_commands.format_generated_commands(str(target_dir))
    assert "Warning: npx not found" in capsys.readouterr().out


def test_format_generated_commands_prettier_fails(tmp_path, monkeypatch, capsys):
    target_dir = tmp_path / "commands"
    target_dir.mkdir()
    (target_dir / "test.md").write_text("test")

    import subprocess

    def mock_run(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "cmd", stderr="syntax error")

    monkeypatch.setattr(subprocess, "run", mock_run)

    sync_commands.format_generated_commands(str(target_dir))
    assert "Warning: prettier failed" in capsys.readouterr().out


def test_ensure_skills_symlink_exists(tmp_path):
    target_link = tmp_path / "claude" / "skills"
    target_link.parent.mkdir(parents=True)
    target_link.write_text("dummy")
    sync_commands.ensure_skills_symlink(str(target_link))
    assert target_link.read_text() == "dummy"


def test_main_generate(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["sync_commands.py"])
    monkeypatch.setattr(sync_commands, "generate", lambda s, t: print("mock_generate"))
    monkeypatch.setattr(sync_commands, "sync_rules", lambda: print("mock_rules"))
    monkeypatch.setattr(sync_commands, "sync_settings", lambda: print("mock_settings"))
    monkeypatch.setattr(sync_commands, "ensure_skills_symlink", lambda: print("mock_symlink"))

    sync_commands.main()
    out = capsys.readouterr().out
    assert "mock_generate" in out
    assert "mock_rules" in out
    assert "mock_settings" in out
    assert "mock_symlink" in out
    assert "Successfully synchronized" in out


def test_main_check_pass(monkeypatch, capsys):
    import pytest

    monkeypatch.setattr("sys.argv", ["sync_commands.py", "--check"])
    monkeypatch.setattr(sync_commands, "check", lambda s, t: True)
    monkeypatch.setattr(sync_commands, "check_rules", lambda: True)
    monkeypatch.setattr(sync_commands, "check_settings", lambda: True)

    with pytest.raises(SystemExit) as excinfo:
        sync_commands.main()
    assert excinfo.value.code == 0
    assert (
        "sync-check: .claude/commands, .claude/rules, and .claude/settings.json are up to date"
        in capsys.readouterr().out
    )


def test_main_check_fail(monkeypatch, capsys):
    import pytest

    monkeypatch.setattr("sys.argv", ["sync_commands.py", "--check"])
    monkeypatch.setattr(sync_commands, "check", lambda s, t: False)

    with pytest.raises(SystemExit) as excinfo:
        sync_commands.main()
    assert excinfo.value.code == 1
    assert "sync-check FAIL" in capsys.readouterr().out


def test_sync_and_check_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_commands, "format_generated_commands", lambda d: None)
    rules = tmp_path / "rules"
    rules.mkdir()
    (rules / "demo.md").write_text("# Demo rule\n", encoding="utf-8")
    target = tmp_path / "claude_rules"

    assert sync_commands.check_rules(str(rules), str(target)) is False
    sync_commands.sync_rules(str(rules), str(target))
    assert (target / "demo.md").read_text(encoding="utf-8") == "# Demo rule\n"
    assert sync_commands.check_rules(str(rules), str(target)) is True


def test_sync_and_check_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_commands, "_run_prettier", lambda files: None)
    src = tmp_path / "agents_settings.json"
    src.write_text('{"a": 1}\n', encoding="utf-8")
    dst = tmp_path / "claude" / "settings.json"

    assert sync_commands.check_settings(str(src), str(dst)) is False
    sync_commands.sync_settings(str(src), str(dst))
    assert dst.read_text(encoding="utf-8") == '{"a": 1}\n'
    assert sync_commands.check_settings(str(src), str(dst)) is True
