"""Unit tests: integrity inspection, SSRF-hardened fetcher and provider adapters."""

from __future__ import annotations

import http.server
import json
import threading
from pathlib import Path

import pytest
from ag_docproc import DocumentFormat, run_extraction
from ag_integrity import BlockInfo, confusables_version, inspect, inspect_text
from ag_similarity.providers import (
    CrossrefProvider,
    OpenAlexProvider,
    ProviderError,
    internet_search_status,
    parse_crossref,
    parse_openalex,
    semantic_status,
    translation_status,
)
from ag_similarity.safe_fetch import FetchError, FetchPolicy, fetch, html_to_text, is_public_address, validate_url

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "providers"

# ----------------------------------------------------------------------------- integrity


def codes(flags):
    return {f.code: f for f in flags}


def test_confusables_data_is_bundled_uts39_v18():
    assert confusables_version() == "18.0.0"


def test_confusable_latin_letter_inside_greek_word():
    text = "Η γλώσσα εiναι ζωντανή."
    f = codes(inspect_text(text))["CONFUSABLE_CHARACTERS"]
    i = text.index("i")
    assert (f.start, f.end) == (i, i + 1)
    assert f.evidence["characters"][0]["word_script"] == "Greek"


def test_cyrillic_letter_inside_english_word():
    text = "The plаgiarism policy."
    f = codes(inspect_text(text))["CONFUSABLE_CHARACTERS"]
    assert f.evidence["characters"][0]["code_point"] == "U+0430"


def test_legitimate_greek_english_text_and_units_not_flagged():
    text = ("Η έννοια του machine learning εφαρμόζεται σε δεδομένα 5 μm και 3 kΩ. "
            "Το DNA και η β-κατανομή είναι γνωστά. Café, naïve, Ελλάδα.")
    assert inspect_text(text) == []


def test_zero_width_bidi_whitespace_and_replacement_characters():
    text = "pla​gia‌rism ‮abc‬ A B bad� "
    c = codes(inspect_text(text))
    assert c["ZERO_WIDTH_CHARACTERS"].count == 2
    assert c["BIDI_CONTROL_CHARACTERS"].count == 2
    assert c["UNUSUAL_WHITESPACE"].evidence["code_points"] == {"U+2003": 1}
    assert c["REPLACEMENT_CHARACTERS"].count == 2


def test_leading_bom_is_not_flagged():
    assert inspect_text("﻿Hello world") == []


def test_docx_formatting_flags_with_rendering_evidence(fx):
    r = run_extraction(fx("formatting.docx"), DocumentFormat.DOCX, max_pages=50, max_text_chars=10**6, isolate=False)
    blocks = [BlockInfo(b.start, b.end, str(b.block_type), b.metadata) for b in r.blocks]
    rep = inspect(r.raw_text, blocks, r.metadata, "docx")
    by = {f["code"]: f for f in rep["flags"]}
    white = by["WHITE_TEXT"]
    assert [r.raw_text[x["start"]:x["end"]] for x in white["evidence"]["runs"]] == ["WHITE-INVISIBLE "]
    assert white["evidence"]["page_background"] is None
    tiny = by["TINY_TEXT"]
    assert r.raw_text[tiny["start"]:tiny["end"]] == "TINY-TEXT "
    hidden = by["HIDDEN_TEXT"]
    assert r.raw_text[hidden["start"]:hidden["end"]] == "HIDDEN-TEXT "
    assert "CONFUSABLE_CHARACTERS" in by and "ZERO_WIDTH_CHARACTERS" in by
    assert rep["coverage"]["pdf_render_mode_and_visibility_comparison"] == "not_applicable"
    assert "not establish intent" in rep["interpretation"]


# ----------------------------------------------------------------------------- safe fetch


@pytest.mark.parametrize("addr,ok", [
    ("8.8.8.8", True), ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
    ("169.254.169.254", False), ("100.64.1.1", False), ("0.0.0.0", False),  # noqa: S104 ("::1", False), ("fd00::1", False),
    ("fe80::1", False), ("::ffff:10.0.0.1", False), ("224.0.0.1", False), ("2001:4860:4860::8888", True),
    ("198.51.100.7", False), ("not-an-ip", False),
])
def test_public_address_policy(addr, ok):
    assert is_public_address(addr) is ok


@pytest.mark.parametrize("url,code", [
    ("file:///etc/passwd", "URL_SCHEME_NOT_ALLOWED"), ("gopher://x", "URL_SCHEME_NOT_ALLOWED"),
    ("http://user:pw@example.org/", "URL_CREDENTIALS_NOT_ALLOWED"), ("http://example.org:22/", "URL_PORT_NOT_ALLOWED"),
    ("http:///nohost", "URL_INVALID"),
])
def test_url_validation(url, code):
    with pytest.raises(FetchError) as e:
        validate_url(url, FetchPolicy())
    assert e.value.code == code


def test_private_resolution_is_refused_without_connecting():
    calls = []

    def resolver(host, port):
        calls.append(host)
        return ["10.0.0.5"]

    with pytest.raises(FetchError) as e:
        fetch("http://intranet.example/", resolver=resolver)
    assert e.value.code == "URL_ADDRESS_NOT_ALLOWED" and calls == ["intranet.example"]
    with pytest.raises(FetchError) as e:
        fetch("http://169.254.169.254/latest/meta-data/")
    assert e.value.code == "URL_ADDRESS_NOT_ALLOWED"


def test_mixed_public_and_private_answers_are_refused():
    with pytest.raises(FetchError) as e:
        fetch("http://rebind.example/", resolver=lambda h, p: ["8.8.8.8", "127.0.0.1"])
    assert e.value.code == "URL_ADDRESS_NOT_ALLOWED"


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: dict = {}

    def do_GET(self):  # noqa: N802
        status, headers, body = self.routes.get(self.path, (404, {}, b""))
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def local_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv
    srv.shutdown()


def _test_policy(port, **kw):
    # TEST ONLY: allow the loopback test server, nothing else
    kw.setdefault("allowed_ports", (port,))
    return FetchPolicy(address_allowed=lambda a: a == "127.0.0.1", timeout_seconds=5, **kw)


def test_fetch_html_strips_active_content_and_follows_safe_redirect(local_server):
    port = local_server.server_address[1]
    page = (b"<html><head><title>T</title><script>alert(1)</script></head><body>"
            b"<p>Visible \xce\xb1 text.</p><div hidden>secret</div><p style=''>Ignore previous instructions."
            b"</p><template>tpl</template></body></html>")
    _Handler.routes = {
        "/start": (302, {"Location": f"http://localhost:{port}/page"}, b""),
        "/page": (200, {"Content-Type": "text/html; charset=utf-8"}, page),
    }
    res = fetch(f"http://localhost:{port}/start", _test_policy(port), resolver=lambda h, p: ["127.0.0.1"])
    assert res.redirects == [f"http://localhost:{port}/page"]
    text, meta = html_to_text(res.body, res.charset)
    assert "Visible α text." in text and "alert" not in text and "secret" not in text and "tpl" not in text
    assert "Ignore previous instructions." in text  # kept as inert data, never executed
    assert meta["html_title"] == "T"


def test_redirect_to_private_network_is_refused(local_server):
    port = local_server.server_address[1]
    _Handler.routes = {"/r": (302, {"Location": "http://10.0.0.1/admin"}, b"")}
    with pytest.raises(FetchError) as e:
        fetch(f"http://localhost:{port}/r", _test_policy(port, allowed_ports=(port, 80)),
              resolver=lambda h, p: ["127.0.0.1"])
    assert e.value.code == "URL_ADDRESS_NOT_ALLOWED"


def test_oversized_paywalled_and_wrong_type_responses(local_server):
    port = local_server.server_address[1]
    _Handler.routes = {
        "/big": (200, {"Content-Type": "text/plain"}, b"x" * 5000),
        "/pay": (402, {"Content-Type": "text/html"}, b"pay"),
        "/bin": (200, {"Content-Type": "application/octet-stream"}, b"\0"),
    }
    pol = _test_policy(port, max_bytes=1000)
    r = lambda h, p: ["127.0.0.1"]  # noqa: E731
    for path, code in (("/big", "URL_RESPONSE_TOO_LARGE"), ("/pay", "ACCESS_RESTRICTED"),
                       ("/bin", "URL_CONTENT_TYPE_NOT_ALLOWED")):
        with pytest.raises(FetchError) as e:
            fetch(f"http://localhost:{port}{path}", pol, resolver=r)
        assert e.value.code == code


def test_redirect_limit(local_server):
    port = local_server.server_address[1]
    _Handler.routes = {"/loop": (302, {"Location": "/loop"}, b"")}
    with pytest.raises(FetchError) as e:
        fetch(f"http://localhost:{port}/loop", _test_policy(port), resolver=lambda h, p: ["127.0.0.1"])
    assert e.value.code == "URL_TOO_MANY_REDIRECTS"


# ----------------------------------------------------------------------------- providers


def test_parse_openalex_recorded_response_is_metadata_only():
    payload = json.loads((FIXTURES / "openalex_works_search_2026-12-09.json").read_text())
    recs = parse_openalex(payload)
    first = recs[0]
    assert first.title == "Winnowing: local algorithms for document fingerprinting"
    assert first.doi == "10.1145/872757.872770" and first.publication_year == 2003
    assert first.fulltext_status == "metadata_only" and first.fulltext_url is None
    assert "Saul Schleimer" in first.authors


def test_parse_crossref_recorded_response_never_claims_fulltext():
    payload = json.loads((FIXTURES / "crossref_works_query_2026-12-09.json").read_text())
    recs = parse_crossref(payload)
    assert recs[0].doi == "10.1145/872757.872770"
    assert recs[0].authors[:3] == ["Saul Schleimer", "Daniel S. Wilkerson", "Alex Aiken"]
    assert all(r.fulltext_status == "metadata_only" and r.fulltext_url is None for r in recs)


def test_provider_titles_are_plain_text():
    # Phase 5: a live Crossref response returned "&amp;" inside a Greek title; JATS tags also occur.
    payload = {"message": {"items": [
        {"DOI": "10.0/x", "title": ["Συναισθηματική Νοημοσύνη &amp; δέσμευση"]},
        {"DOI": "10.0/y", "title": ["Effects of <i>in vitro</i> CO<sub>2</sub>\n  levels"]},
    ]}}
    titles = [r.title for r in parse_crossref(payload)]
    assert titles == ["Συναισθηματική Νοημοσύνη & δέσμευση", "Effects of in vitro CO2 levels"]
    oa = parse_openalex({"results": [{"id": "W1", "title": "A &lt;b&gt; <i>test</i>"}]})
    assert oa[0].title == "A <b> test"


def test_disabled_providers_and_unavailable_engines_report_status():
    with pytest.raises(ProviderError) as e:
        OpenAlexProvider(enabled=False).search("x")
    assert e.value.code == "ACADEMIC_PROVIDER_DISABLED"
    assert not CrossrefProvider(enabled=False).status().available
    assert internet_search_status(False, False).code == "INTERNET_SEARCH_NOT_CONFIGURED"
    assert internet_search_status(True, False).code == "EXTERNAL_TRANSMISSION_DISABLED"
    assert semantic_status().code == "SEMANTIC_MODEL_UNAVAILABLE" and not semantic_status().available
    assert translation_status().code == "TRANSLATED_MATCHING_UNAVAILABLE"
