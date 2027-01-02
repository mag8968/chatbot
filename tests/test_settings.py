import json
import os
import stat

import pytest

from harness import paths, settings, tools


def settings_file():
    return paths.home() / "settings.json"


def test_fresh_folder_gives_defaults():
    assert settings.load() == settings.DEFAULTS
    assert not settings_file().exists()


def test_update_persists_and_returns_every_setting():
    result = settings.update(model="groq/llama", instructions="Be brief.")
    assert set(result) == set(settings.DEFAULTS)
    assert result["model"] == "groq/llama"
    assert settings.load() == result


def test_update_keeps_earlier_changes():
    settings.update(model="a/b")
    settings.update(helper_model="c/d")
    assert (settings.load()["model"], settings.load()["helper_model"]) == ("a/b", "c/d")


def test_unknown_keys_in_the_file_are_ignored():
    settings_file().write_text(json.dumps({"model": "a/b", "surprise": 1}))
    loaded = settings.load()
    assert loaded["model"] == "a/b"
    assert "surprise" not in loaded


@pytest.mark.parametrize("content", [b"{not json", b"", b"[1, 2]", b'"text"', b"\xff\xfe\x00"])
def test_damaged_file_falls_back_to_defaults(content):
    settings_file().write_bytes(content)
    assert settings.load() == settings.DEFAULTS


def test_changing_returned_containers_leaves_defaults_alone():
    loaded = settings.load()
    loaded["disabled_tools"].append("calculate")
    loaded["connections"]["x"] = {}
    assert settings.DEFAULTS["disabled_tools"] == []
    assert settings.DEFAULTS["connections"] == {}
    assert settings.load()["disabled_tools"] == []


def test_write_json_leaves_no_temporary_file(tmp_path):
    target = tmp_path / "data.json"
    settings.write_json(target, {"name": "Zoë"})
    assert settings.read_json(target, None) == {"name": "Zoë"}
    assert list(tmp_path.glob("*.tmp")) == []


def test_read_json_gives_default_for_missing_file(tmp_path):
    assert settings.read_json(tmp_path / "missing.json", 7) == 7


@pytest.mark.parametrize(
    "key, value", [("disabled_tools", None), ("connections", []), ("instructions", None)]
)
def test_values_of_the_wrong_type_fall_back_to_defaults(key, value):
    settings_file().write_text(json.dumps({key: value}))
    assert settings.load()[key] == settings.DEFAULTS[key]


def test_update_returns_what_was_actually_kept():
    result = settings.update(model=None, surprise=1, instructions="x")
    assert result == settings.load()
    assert result["model"] == "" and "surprise" not in result


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_private_json_is_readable_by_its_owner_only(tmp_path):
    target = tmp_path / "secret.json"
    target.write_text("{}")
    target.chmod(0o644)
    settings.write_json(target, {}, private=True)
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert [file.name for file in tmp_path.iterdir() if file.is_file()] == ["secret.json"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_new_home_folder_is_private():
    assert stat.S_IMODE(paths.home().stat().st_mode) & 0o077 == 0


def test_unusable_items_in_a_list_setting_do_not_crash_the_tools():
    settings_file().write_text('{"disabled_tools": [{}]}')
    tools.enabled()
