import ast
import math
import operator
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest

from harness import paths, settings, tools


def calculate(expression):
    return tools.calculate.invoke({"expression": expression})


@pytest.mark.parametrize(
    "expression, expected",
    [
        ("2 + 3 * 4", 14),
        ("(2 + 3) * 4", 20),
        ("2 ** 3 ** 2", 512),
        ("-2 ** 2", -4),
        ("7 // 2 + 7 % 2", 4),
        ("sqrt(16) + abs(-2)", 6.0),
        ("max(1, min(5, 3))", 3),
        ("round(pi, 2)", 3.14),
        ("log(e)", 1.0),
        ("log10(1000)", 3.0),
        ("  1+1  ", 2),
    ],
)
def test_calculate(expression, expected):
    assert calculate(expression) == str(expected)


def test_calculate_keeps_big_integers_exact():
    assert calculate("2 ** 100") == str(2**100)


@pytest.mark.parametrize(
    "expression",
    [
        "1 / 0",
        "2 ** 100000",
        "10.0 ** 400",
        "x + 1",
        "(1).real",
        "math.pi",
        "round(1.5, ndigits=1)",
        "'a' * 3",
        "True + 1",
        "1j",
        "__import__('os')",
        "__import__('os').system('true')",
        "open('/etc/passwd')",
        "[1, 2]",
        "lambda: 1",
        "1 < 2",
        "sqrt(-1)",
        "sqrt()",
        "1 +",
        "",
        "1\x00",
    ],
)
def test_calculate_refuses_with_a_message(expression):
    assert calculate(expression).startswith("Could not calculate that:")


def test_very_long_expression_is_refused():
    assert "longer than 500" in calculate("+".join(["1"] * 5000))


def test_expression_length_limit():
    assert calculate("1" + " " * 498 + "2").startswith("Could not")
    assert calculate("+".join(["1"] * 250)) == "250"


@pytest.mark.parametrize("error", [RecursionError, MemoryError])
def test_running_out_of_depth_or_memory_gives_a_message(monkeypatch, error):
    def fail(node):
        raise error

    monkeypatch.setattr(tools, "_evaluate", fail)
    assert calculate("1").startswith("Could not calculate that:")


@pytest.mark.parametrize(
    "expression, expected",
    [("2.0 ** 1001", str(2.0**1001)), ("1.5 ** 2", "2.25"), ("2 ** 2000", str(2**2000)), ("round(pi, 15)", str(round(math.pi, 15)))],
)
def test_calculate_within_the_limits(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "2 ** 5000",
        "(2 ** 2000) * (2 ** 2000) * (2 ** 2000)",
        "9" * 1300,
        "round(5, -999999999)",
        "round(1.5, 16)",
        "round(1.5, 1.0)",
    ],
)
def test_calculate_refuses_oversized_work(expression):
    assert calculate(expression).startswith("Could not calculate that:")


@pytest.mark.parametrize("expression, expected", [("2 ** 3000", str(2**3000)), ("1 ** 5000", "1")])
def test_powers_under_the_size_limit_are_computed(expression, expected):
    assert calculate(expression) == expected


def test_round_without_digits_gives_a_whole_number():
    assert calculate("round(2.7)") == "3"


def test_enormous_powers_are_refused_before_computing(monkeypatch):
    oversized = []

    def guarded_power(left, right):
        if abs(left) > 1 and right * math.log2(abs(left)) > 100_000:
            oversized.append(right)
            raise ValueError("stopped by the test")
        return operator.pow(left, right)

    monkeypatch.setitem(tools._OPERATORS, ast.Pow, guarded_power)
    calculate("(10 ** 1000) ** 1000")
    assert oversized == []


def test_html_to_text_drops_scripts_and_styles():
    html = "<style>p{color:red}</style><p>Keep <b>this</b></p><script>alert(1)</script><noscript>no</noscript>"
    assert tools.html_to_text(html) == "Keep this"


def test_html_to_text_collapses_whitespace_and_separates_blocks():
    html = "<h1>Title</h1>\n\n<p>  One\t  two </p><ul><li>a</li><li>b &amp; c</li></ul><p>x<br/>y"
    assert tools.html_to_text(html) == "Title\nOne two\na\nb & c\nx\ny"


def test_text_after_a_closed_block_is_on_its_own_line():
    assert tools.html_to_text("<div>Price</div>Total") == "Price\nTotal"


def test_table_cells_are_separated():
    assert tools.html_to_text("<tr><th>a</th><td>12</td><td>34</td></tr>") == "a 12 34"


def test_write_read_and_list_files():
    assert tools.list_files.invoke({}) == "The workspace is empty."
    assert tools.write_file.invoke({"path": "notes/today/a.txt", "content": "héllo"}).startswith("Saved")
    tools.write_file.invoke({"path": "b.txt", "content": "x"})
    assert tools.read_file.invoke({"path": "notes/today/a.txt"}) == "héllo"
    assert tools.list_files.invoke({}).splitlines() == ["b.txt", "notes/today/a.txt"]


@pytest.mark.parametrize("path", ["../escape.txt", "a/../../escape.txt", "ABSOLUTE"])
def test_paths_outside_the_workspace_are_refused(path, tmp_path):
    if path == "ABSOLUTE":
        path = str(tmp_path / "escape.txt")
    result = tools.write_file.invoke({"path": path, "content": "x"})
    assert result.startswith("Could not write that file:")
    assert list(tmp_path.rglob("escape.txt")) == []
    assert tools.read_file.invoke({"path": path}).startswith("Could not read that file:")


def test_symlink_out_of_the_workspace_is_refused(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("secret")
    (paths.workspace_dir() / "link").symlink_to(secret)
    assert tools.read_file.invoke({"path": "link"}).startswith("Could not read that file:")
    tools.write_file.invoke({"path": "link", "content": "overwritten"})
    assert secret.read_text() == "secret"


@pytest.mark.parametrize("path", ["missing.txt", "", "a\x00b"])
def test_unreadable_path_returns_a_message(path):
    assert tools.read_file.invoke({"path": path}).startswith("Could not read that file:")


def test_binary_file_returns_a_message():
    (paths.workspace_dir() / "image.bin").write_bytes(b"\xff\xd8\xff")
    assert tools.read_file.invoke({"path": "image.bin"}).startswith("Could not read that file:")


def test_long_files_are_cut():
    tools.write_file.invoke({"path": "long.txt", "content": "x" * (tools.MAX_TEXT + 5)})
    text = tools.read_file.invoke({"path": "long.txt"})
    assert text.startswith("x" * tools.MAX_TEXT + "\n")
    assert "The file continues" in text


def test_failed_write_keeps_the_old_content():
    tools.write_file.invoke({"path": "a.txt", "content": "precious"})
    tools.write_file.func(path="a.txt", content="\ud800")
    assert tools.read_file.invoke({"path": "a.txt"}) == "precious"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://0.0.0.0/",
        "ftp://example.com/",
        "file:///etc/passwd",
        "http://",
    ],
)
def test_non_public_addresses_are_refused(url):
    with pytest.raises(ValueError):
        tools._check_public(url)


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "file:///etc/passwd", "http://example.com:99999/"])
def test_fetch_url_returns_a_message_for_refused_addresses(url):
    assert tools.fetch_url.invoke({"url": url}).startswith("Could not fetch that page:")


@pytest.fixture
def web(monkeypatch):
    """Serve _download from a dict of URL -> (status, headers, body), without any network."""
    pages, requested, checked = {}, [], []

    def handle(request):
        requested.append(str(request.url))
        status, headers, body = pages[str(request.url)]
        return httpx.Response(status, headers=headers, content=body)

    real_client = httpx.Client
    monkeypatch.setattr(
        tools.httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs)
    )
    real_check = tools._check_public

    def check(url):
        checked.append(url)
        # Names under .test stand for public sites; everything else gets the real check.
        if not (urlsplit(url).hostname or "").endswith(".test"):
            real_check(url)

    monkeypatch.setattr(tools, "_check_public", check)
    return SimpleNamespace(pages=pages, requested=requested, checked=checked)


PAGE = "http://site.test/"


def text_page(body, kind="text/plain"):
    return (200, {"content-type": kind}, body)


def fetch(url=PAGE):
    return tools.fetch_url.invoke({"url": url})


@pytest.mark.parametrize(
    "kind, body, expected",
    [
        ("text/html; charset=utf-8", "<p>Hi</p><script>x</script>", "Hi"),
        ("text/plain", "<p>raw</p>", "<p>raw</p>"),
        ("application/json", '{"a": 1}', '{"a": 1}'),
        ("application/atom+xml", "<a/>", "<a/>"),
    ],
)
def test_fetch_url_returns_readable_text(web, kind, body, expected):
    web.pages[PAGE] = text_page(body.encode(), kind)
    assert fetch() == expected


def test_download_uses_the_declared_charset(web):
    web.pages[PAGE] = text_page("caf\xe9".encode("latin-1"), "text/plain; charset=latin-1")
    assert tools._download(PAGE) == ("text/plain", "caf\xe9")


def test_fetch_url_strips_the_address(web):
    web.pages[PAGE] = text_page(b"ok")
    assert fetch(f"  {PAGE}\n") == "ok"


@pytest.mark.parametrize("kind", ["image/png", "application/octet-stream", ""])
def test_fetch_url_refuses_non_text_content(web, kind):
    web.pages[PAGE] = text_page(b"x", kind)
    assert "can't be read as text" in fetch()


def test_fetch_url_cuts_long_pages(web):
    web.pages[PAGE] = text_page(b"x" * (tools.MAX_TEXT + 1))
    assert "The page continues" in fetch()


def test_download_stops_at_the_size_cap(web, monkeypatch):
    monkeypatch.setattr(tools, "MAX_DOWNLOAD", 10)
    sent = []

    def chunks():
        for number in range(100):
            sent.append(number)
            yield b"abcd"

    web.pages[PAGE] = text_page(chunks())
    assert tools._download(PAGE)[1] == "abcd" * 3
    assert len(sent) < 5


def test_fetch_url_reports_http_errors(web):
    web.pages[PAGE] = (404, {}, b"")
    assert fetch().startswith("Could not fetch that page:")


def test_redirects_are_followed_and_every_hop_is_checked(web):
    web.pages[PAGE] = (302, {"location": "/next"}, b"")
    web.pages[PAGE + "next"] = (301, {"location": "http://other.test/end"}, b"")
    web.pages["http://other.test/end"] = text_page(b"arrived")
    assert fetch() == "arrived"
    assert web.checked == web.requested == [PAGE, PAGE + "next", "http://other.test/end"]


def test_redirect_to_a_private_address_is_not_followed(web):
    web.pages[PAGE] = (302, {"location": "http://127.0.0.1/admin"}, b"")
    assert "private network" in fetch()
    assert web.requested == [PAGE]


def test_too_many_redirects(web):
    web.pages[PAGE] = (302, {"location": "/"}, b"")
    with pytest.raises(ValueError, match="too many redirects"):
        tools._download(PAGE)
    assert len(web.requested) == 6


def test_url_that_httpx_rejects_returns_a_message(web):
    assert fetch(PAGE + "a\x01b").startswith("Could not fetch that page:")


def test_nonsense_charset_does_not_escape_the_tool(web):
    web.pages[PAGE] = text_page(b"aGk=", "text/plain; charset=base64")
    assert isinstance(fetch(), str)


def test_office_documents_are_not_read_as_text(web):
    kind = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    web.pages[PAGE] = text_page(b"PK\x03\x04", kind)
    assert "can't be read as text" in fetch()


def test_content_type_case_does_not_matter(web):
    web.pages[PAGE] = text_page(b"<p>Hi</p>", "Text/HTML")
    assert fetch() == "Hi"


def test_current_time_mentions_the_year():
    assert str(datetime.now().year) in tools.current_time.invoke({})


def test_built_in_tools_are_named_and_described():
    assert tools.BUILT_IN
    for name, item in tools.BUILT_IN.items():
        assert item.name == name
        assert item.description.strip()


def test_switching_tools_off_and_on():
    assert [item.name for item in tools.enabled()] == list(tools.BUILT_IN)
    tools.set_enabled("calculate", False)
    assert "calculate" not in [item.name for item in tools.enabled()]
    assert settings.load()["disabled_tools"] == ["calculate"]
    tools.set_enabled("calculate", True)
    assert [item.name for item in tools.enabled()] == list(tools.BUILT_IN)
