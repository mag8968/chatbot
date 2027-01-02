import pytest

from harness import frontmatter, paths, settings, skills


def write_raw(name, content):
    folder = paths.skills_dir() / name
    folder.mkdir()
    (folder / "SKILL.md").write_bytes(content if isinstance(content, bytes) else content.encode())


def test_save_writes_skill_md_with_a_header():
    skill = skills.save("meeting-notes", "  Use for\nmeetings  ", "\nWrite notes.\n")
    assert skill.path == paths.skills_dir() / "meeting-notes" / "SKILL.md"
    meta, body = frontmatter.split(skill.path.read_text())
    assert meta == {"name": "meeting-notes", "description": "Use for meetings"}
    assert body == "Write notes."


def test_save_then_get_returns_the_same_skill():
    saved = skills.save("a", "Does a", "Body")
    assert skills.get("a") == saved
    assert skills.get("b") is None


def test_save_replaces_an_existing_skill():
    skills.save("a", "Old", "Old body")
    skills.save("a", "New", "New body")
    assert [(s.description, s.body) for s in skills.list_skills()] == [("New", "New body")]


def test_list_is_sorted_by_name():
    for name in ("c", "a", "b"):
        skills.save(name, "d", "body")
    assert [skill.name for skill in skills.list_skills()] == ["a", "b", "c"]


@pytest.mark.parametrize("name, description", [("Bad Name", "d"), ("../x", "d"), ("ok", ""), ("ok", " \n ")])
def test_save_rejects_bad_input_and_writes_nothing(name, description):
    with pytest.raises(ValueError):
        skills.save(name, description, "body")
    assert list(paths.skills_dir().iterdir()) == []


def test_unusable_folders_are_skipped():
    (paths.skills_dir() / "empty").mkdir()
    (paths.skills_dir() / "loose.md").write_text("x")
    write_raw("Bad_Name", "---\ndescription: d\n---\nbody")
    assert skills.list_skills() == []


def test_delete_removes_the_whole_folder():
    skills.save("a", "d", "body")
    (paths.skills_dir() / "a" / "extra.txt").write_text("x")
    skills.delete("a")
    assert not (paths.skills_dir() / "a").exists()
    skills.delete("a")


def test_delete_refuses_a_path():
    with pytest.raises(ValueError):
        skills.delete("..")


def test_switching_a_skill_off_and_on():
    skills.save("a", "d", "body")
    skills.save("b", "d", "body")
    skills.set_enabled("a", False)
    assert [skill.name for skill in skills.enabled()] == ["b"]
    assert len(skills.list_skills()) == 2
    skills.set_enabled("a", True)
    assert [skill.name for skill in skills.enabled()] == ["a", "b"]


def test_deleting_a_disabled_skill_forgets_the_mark():
    skills.save("a", "d", "body")
    skills.set_enabled("a", False)
    skills.delete("a")
    assert settings.load()["disabled_skills"] == []
    skills.save("a", "d", "body")
    assert [skill.name for skill in skills.enabled()] == ["a"]


def test_prompt_section():
    assert skills.prompt_section([]) == ""
    section = skills.prompt_section([skills.save("a", "Does a", "SECRET BODY"), skills.save("b", "Does b", "x")])
    assert "- `a`: Does a" in section
    assert "- `b`: Does b" in section
    assert "load_skill" in section
    assert "SECRET BODY" not in section


def test_an_unreadable_skill_does_not_hide_the_others():
    skills.save("good", "d", "body")
    write_raw("latin", "---\ndescription: caf\xe9\n---\nbody".encode("latin-1"))
    assert "good" in [skill.name for skill in skills.list_skills()]


def test_header_is_read_from_a_file_with_a_byte_order_mark():
    write_raw("bom", "\ufeff---\ndescription: From Notepad\n---\nbody")
    assert skills.get("bom").description == "From Notepad"


def test_skill_without_a_description_is_skipped():
    write_raw("bare", "No header at all")
    assert skills.list_skills() == []


def test_every_listed_skill_can_be_deleted():
    write_raw("x" * 65, "---\ndescription: d\n---\nbody")
    for skill in skills.list_skills():
        skills.delete(skill.name)
    assert skills.list_skills() == []


def test_exists_includes_files_too_incomplete_to_list():
    write_raw("bare", "No header")
    assert skills.exists("bare") and skills.exists(" bare ")
    assert not skills.exists("missing")
    assert not skills.exists("../bare")
    assert not skills.exists("x" * 65)


def test_save_keeps_header_fields_the_app_does_not_use():
    write_raw("a", "---\nname: a\ndescription: old\nlicense: MIT\n---\nbody")
    skills.save("a", "new", "body 2")
    meta = frontmatter.split((paths.skills_dir() / "a" / "SKILL.md").read_text())[0]
    assert meta == {"name": "a", "description": "new", "license": "MIT"}
