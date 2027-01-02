import pytest

from harness import frontmatter


def test_split_with_header():
    meta, body = frontmatter.split("---\nname: a\n---\n\nHello\n")
    assert (meta, body) == ({"name": "a"}, "Hello")


def test_split_without_header():
    assert frontmatter.split("\nJust text\n") == ({}, "Just text")


def test_later_dashes_stay_in_the_body():
    meta, body = frontmatter.split("---\nname: a\n---\nOne\n---\nTwo")
    assert meta == {"name": "a"}
    assert body == "One\n---\nTwo"


def test_dashes_that_do_not_open_the_file_are_not_a_header():
    text = "Intro\n---\nname: a\n---"
    assert frontmatter.split(text) == ({}, text)


@pytest.mark.parametrize("header", ["name: [unclosed", "- one\n- two", "just a string", "null"])
def test_unusable_header_gives_empty_meta(header):
    assert frontmatter.split(f"---\n{header}\n---\nBody") == ({}, "Body")


def test_split_with_windows_line_endings():
    assert frontmatter.split("---\r\nname: a\r\n---\r\n\r\nBody\r\n") == ({"name": "a"}, "Body")


def test_header_without_a_body():
    assert frontmatter.split("---\nname: a\n---") == ({"name": "a"}, "")


@pytest.mark.parametrize(
    "meta, body",
    [
        ({"name": "a", "description": "Use when: the user asks"}, "Line one\n\nLine two\n---\nLine three"),
        ({"name": "a", "description": 'Quotes "and" \'such\' # not a comment'}, "Body"),
        ({"name": "a", "description": "Ünïcode " * 200}, "Body"),
    ],
)
def test_join_then_split_round_trips(meta, body):
    assert frontmatter.split(frontmatter.join(meta, body)) == (meta, body.strip())


def test_impossible_date_in_header_does_not_raise():
    assert frontmatter.split("---\ndate: 2026-13-45\n---\nBody") == ({}, "Body")


def test_empty_header_is_removed():
    assert frontmatter.split("---\n---\nBody") == ({}, "Body")


@pytest.mark.parametrize("name", ["a", "meeting-notes", "a1-b2", "7", "x" * 64])
def test_check_name_accepts(name):
    assert frontmatter.check_name(name) == name


def test_check_name_strips_surrounding_space():
    assert frontmatter.check_name(" notes \n") == "notes"


@pytest.mark.parametrize(
    "name",
    ["", "  ", "Upper", "two words", "-a", "a-", "a--b", "a_b", "a.b", "../a", "a/b", "é", "x" * 65],
)
def test_check_name_rejects(name):
    with pytest.raises(ValueError):
        frontmatter.check_name(name)


@pytest.mark.parametrize("name, valid", [("a-b", True), ("x" * 64, True), ("x" * 65, False), ("A", False), ("", False)])
def test_is_name(name, valid):
    assert frontmatter.is_name(name) is valid


def test_read_drops_a_byte_order_mark_and_replaces_bad_bytes(tmp_path):
    file = tmp_path / "a.md"
    file.write_bytes(b"\xef\xbb\xbf---\nname: a\n---\ncaf\xe9")
    assert frontmatter.read(file) == ({"name": "a"}, "caf\ufffd")


def test_read_of_an_unreadable_file_is_empty(tmp_path):
    assert frontmatter.read(tmp_path) == ({}, "")
    assert frontmatter.read(tmp_path / "missing.md") == ({}, "")


def test_empty_header_does_not_swallow_a_later_rule():
    assert frontmatter.split("---\n---\nOne\n---\nTwo") == ({}, "One\n---\nTwo")
