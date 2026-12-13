import importlib.util
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from skillchecker import baseline, engine

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_sources.py"


@pytest.fixture(scope="module")
def check_sources():
    spec = importlib.util.spec_from_file_location("check_sources", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Site(BaseHTTPRequestHandler):
    tries: dict = {}

    def answer(self) -> None:
        path = self.path
        Site.tries[path] = Site.tries.get(path, 0) + 1
        if path in ("/moved", "/loop"):
            self.send_response(301)
            self.send_header("Location", "/ok" if path == "/moved" else "/loop")
        elif path == "/no-head" and self.command == "HEAD":
            self.send_response(405)
        elif path == "/flaky" and Site.tries[path] < 3:
            self.send_response(503)
        else:
            self.send_response({"/gone": 404, "/removed": 410, "/wall": 403, "/busy": 429,
                                "/broken": 500}.get(path, 200))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.answer()

    def do_GET(self):
        self.answer()

    def log_message(self, format, *args):
        pass


@pytest.fixture
def site():
    Site.tries = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_every_shipped_rule_source_cites_a_url(check_sources):
    sources = check_sources.shipped_sources()
    assert sources and all(check_sources.urls_in([s]) for s in sources)
    # The findings skillchecker reports itself are rules too.
    assert {engine.NOT_CHECKED.source, baseline.UNUSED.source} <= set(sources)
    urls = check_sources.urls_in(sources)
    assert all(u.startswith("https://") and "#" not in u for u in urls)
    assert "https://code.claude.com/docs/en/skills" in urls


def test_urls_end_where_the_citation_does(check_sources):
    sources = ["https://a.test/x#L3-L4 (note); https://b.test/y.md, then https://a.test/x#L9.",
               "see (https://c.test/z) and `https://d.test/w` or [https://e.test/v]",
               "https://f.test/wiki/a_(b) (note)", "(url must use https://)",
               "HTTPS://g.test/u;v; https://h.test/t;"]
    assert check_sources.urls_in(sources) == [
        "https://a.test/x", "https://b.test/y.md", "https://c.test/z", "https://d.test/w",
        "https://e.test/v", "https://f.test/wiki/a_(b)", "https://g.test/u;v",
        "https://h.test/t"]


def test_a_dead_url_fails_and_a_bot_wall_is_unverified(check_sources, site, capsys,
                                                         monkeypatch):
    paths = ["/ok", "/moved", "/no-head", "/flaky", "/gone", "/removed", "/wall", "/busy",
             "/broken", "/loop"]
    results = check_sources.check([site + p for p in paths], pause=0, retries=2, timeout=5,
                                  deadline=60)
    assert {p: results[site + p] for p in paths} == {
        "/ok": ("live", 200), "/moved": ("live", 200), "/no-head": ("live", 200),
        "/flaky": ("live", 200), "/gone": ("dead", 404), "/removed": ("dead", 410),
        "/wall": ("unverified", 403), "/busy": ("unverified", 429), "/broken": ("dead", 500),
        "/loop": ("dead", 301)}
    # HEAD, then GET, each try; a URL is tried again only while it is not live.
    assert (Site.tries["/no-head"], Site.tries["/flaky"], Site.tries["/gone"]) == (2, 3, 6)

    monkeypatch.setattr(check_sources, "shipped_sources",
                        lambda: [f"{site}/ok (a); {site}/wall", f"{site}/gone"])
    assert check_sources.main(["--pause", "0", "--retries", "0"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"unverified: {site}/wall (403)", f"dead: {site}/gone (404)",
        "3 source URLs: 1 live, 1 unverified (401, 403 or 429), 0 unchecked, 1 dead"]
    monkeypatch.setattr(check_sources, "shipped_sources", lambda: [f"{site}/ok", f"{site}/busy"])
    assert check_sources.main(["--pause", "0", "--retries", "0"]) == 0


def test_no_answer_is_dead_and_a_url_past_the_deadline_is_unchecked(check_sources, site):
    with socket.socket() as probe:  # a loopback port that nothing listens on once closed
        probe.bind(("127.0.0.1", 0))
        closed = f"http://127.0.0.1:{probe.getsockname()[1]}/x"
    assert check_sources.check([closed], pause=0, retries=0, timeout=5, deadline=60) == {
        closed: ("dead", None)}
    assert check_sources.check([f"{site}/ok"], pause=0, retries=0, timeout=5, deadline=0) == {
        f"{site}/ok": ("unchecked", None)}
    assert Site.tries == {}
    # A host's next request is not started when its pause would end past the deadline.
    started = time.monotonic()
    assert check_sources.check([f"{site}/ok", f"{site}/gone"], pause=30, retries=0,
                               timeout=5, deadline=5) == {
        f"{site}/ok": ("live", 200), f"{site}/gone": ("unchecked", None)}
    assert time.monotonic() - started < 5 and "/gone" not in Site.tries


def test_options_that_are_not_counts_or_seconds_are_refused(check_sources):
    for option, value in [("--pause", "-1"), ("--retries", "-1"), ("--retries", "1.5"),
                          ("--timeout", "inf"), ("--deadline", "nan")]:
        with pytest.raises(SystemExit):
            check_sources.main([option, value])
