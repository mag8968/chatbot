import pytest

from harness import frontmatter, paths, subagents


def header(name):
    return frontmatter.split((paths.agents_dir() / f"{name}.md").read_text())[0]


def test_save_writes_one_markdown_file():
    agent = subagents.save("researcher", " Looks\nthings up ", "\nYou research.\n")
    assert agent.path == paths.agents_dir() / "researcher.md"
    assert header("researcher") == {"name": "researcher", "description": "Looks things up"}
    assert subagents.get("researcher") == agent
    assert (agent.model, agent.prompt) == ("", "You research.")


def test_model_is_written_and_read_back_when_given():
    subagents.save("a", "d", "p", model="  openrouter/meta/llama:free ")
    assert header("a")["model"] == "openrouter/meta/llama:free"
    assert subagents.get("a").model == "openrouter/meta/llama:free"


def test_blank_model_is_not_written():
    subagents.save("a", "d", "p", model="   ")
    assert "model" not in header("a")


@pytest.mark.parametrize(
    "name, description, prompt",
    [("Bad Name", "d", "p"), ("../x", "d", "p"), ("ok", " ", "p"), ("ok", "d", " \n ")],
)
def test_save_rejects_missing_or_bad_input(name, description, prompt):
    with pytest.raises(ValueError):
        subagents.save(name, description, prompt)
    assert list(paths.agents_dir().iterdir()) == []


def test_list_skips_unusable_files_and_sorts_by_name():
    subagents.save("b", "d", "p")
    subagents.save("a", "d", "p")
    (paths.agents_dir() / "no-header.md").write_text("Just text")
    (paths.agents_dir() / "empty.md").write_text("---\ndescription: ''\n---\nx")
    (paths.agents_dir() / "Bad_Name.md").write_text("---\ndescription: d\n---\nx")
    assert [agent.name for agent in subagents.list_agents()] == ["a", "b"]


def test_delete():
    subagents.save("a", "d", "p")
    subagents.delete("a")
    assert subagents.get("a") is None
    subagents.delete("a")


def test_an_unreadable_file_does_not_hide_the_others():
    subagents.save("good", "d", "p")
    (paths.agents_dir() / "latin.md").write_bytes(b"---\ndescription: caf\xe9\n---\np")
    assert "good" in [agent.name for agent in subagents.list_agents()]


def test_every_listed_agent_can_be_deleted():
    (paths.agents_dir() / f"{'x' * 65}.md").write_text("---\ndescription: d\n---\np")
    for agent in subagents.list_agents():
        subagents.delete(agent.name)
    assert subagents.list_agents() == []


def test_exists_includes_files_too_incomplete_to_list():
    (paths.agents_dir() / "bare.md").write_text("No header")
    assert subagents.exists("bare")
    assert not subagents.exists("missing")
    assert not subagents.exists("../bare")


def test_save_keeps_unknown_fields_and_drops_an_emptied_model():
    (paths.agents_dir() / "a.md").write_text("---\nname: a\ndescription: d\nmodel: x/y\nlicense: MIT\n---\np")
    subagents.save("a", "d2", "p2", model="")
    assert header("a") == {"name": "a", "description": "d2", "license": "MIT"}
