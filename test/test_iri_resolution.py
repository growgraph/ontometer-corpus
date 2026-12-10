from types import SimpleNamespace
from typing import Any

import pandas as pd
import requests

from ontometer_corpus.paper.github_ontologies import Cache
from ontometer_corpus.paper.iri_resolution import (
    classify,
    crawl_iris,
    fig_iri_resolution,
    iri_stats,
    probe,
    resolution_table,
    write_resolution_table,
)
from ontometer_corpus.paths import CorpusPaths


class Resp:
    def __init__(self, status, ctype, body=b"", url="http://x/", history=()):
        self.status_code, self.headers, self.url, self.history = (
            status,
            {"Content-Type": ctype},
            url,
            list(history),
        )
        self._body = body

    def iter_content(self, chunk_size):
        yield self._body

    def close(self):
        pass


class Session:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        a = self.answers[url]
        if isinstance(a, Exception):
            raise a
        return a


def test_probe_sends_accept_and_user_agent_and_keeps_no_body():
    s = Session({"http://x/": Resp(200, "text/turtle; charset=utf-8", b"@prefix : <x> .")})
    r = probe("http://x/", s)
    headers = s.calls[0][1]["headers"]
    assert (
        headers["Accept"].startswith("text/turtle")
        and headers["User-Agent"] == "ontometer-corpus-iri-check/0.1"
    )
    assert "body" not in r and r["body_bytes"] == 15 and classify(r) == "rdf"


def test_classify_failures():
    assert classify(probe("http://t/", Session({"http://t/": requests.Timeout()}))) == "timeout"
    assert (
        classify(probe("http://s/", Session({"http://s/": requests.exceptions.SSLError()})))
        == "tls error"
    )
    assert (
        classify(probe("http://c/", Session({"http://c/": requests.ConnectionError()})))
        == "connection error"
    )
    assert (
        classify(probe("http://l/", Session({"http://l/": requests.TooManyRedirects()})))
        == "redirect loop"
    )
    assert (
        classify(probe("http://r/", Session({"http://r/": Resp(429, "text/html")})))
        == "rate limited"
    )
    assert (
        classify(probe("http://h/", Session({"http://h/": Resp(200, "text/html", b"<html>")})))
        == "html"
    )
    assert (
        classify(probe("http://n/", Session({"http://n/": Resp(404, "text/html")})))
        == "client error"
    )
    assert (
        classify(probe("http://e/", Session({"http://e/": Resp(503, "text/html")})))
        == "server error"
    )


def test_application_xml_counts_as_rdf_only_when_it_looks_like_rdf():
    rdf = Resp(
        200,
        "application/xml",
        b'<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">',
    )
    assert classify(probe("http://a/", Session({"http://a/": rdf}))) == "rdf"
    other = Resp(200, "application/xml", b"<feed/>")
    assert classify(probe("http://b/", Session({"http://b/": other}))) == "other content"


def test_crawl_reads_cache_on_rerun(tmp_path):
    s = Session({"http://x/": Resp(200, "text/turtle", b"x")})
    cache = Cache(tmp_path, "iris")
    crawl_iris(["http://x/"], cache, s, sleep=lambda _: None)
    crawl_iris(["http://x/"], cache, s, sleep=lambda _: None)
    assert len(s.calls) == 1


def test_figure_and_stats_read_the_analysed_table(tmp_path):
    n = 25
    iris = [f"http://o{i}/" for i in range(n)]
    pd.DataFrame(
        {
            "iri": iris,
            "date": "2026-12-01T10:00:00+00:00",
            "category": ["rdf"] * 15 + ["client error"] * 10,
            "n_redirects": [1] * 5 + [0] * 20,
        }
    ).to_parquet(tmp_path / "iri_resolution.parquet")
    c: Any = SimpleNamespace(
        iris_dir=tmp_path,
        stats={},
        p4=pd.DataFrame({"home_registry": ["LOV"] * n, "ontology_iri": iris}),
    )
    fig = fig_iri_resolution(c)
    assert fig.axes
    iri_stats(c)
    assert c.stats["iridate"] == "2026-12-01"
    assert c.stats["irin"] == "25"
    assert c.stats["irirdfmaxregistry"] == "LOV"


def test_truncated_cache_entry_is_requested_again(tmp_path):
    cache = Cache(tmp_path, "iris")
    cache.path("http://x/").write_text('{"iri": "http://x/", "sta')
    s = Session({"http://x/": Resp(200, "text/turtle", b"x")})
    out = crawl_iris(["http://x/"], cache, s, sleep=lambda _: None)
    assert len(s.calls) == 1 and out[0]["status"] == 200
    assert cache.get("http://x/")["status"] == 200


def test_total_deadline_yields_timeout():
    now = [0.0]

    class Drip(Resp):
        def iter_content(self, chunk_size):
            for _ in range(100):
                now[0] += 10
                yield b"."

    s = Session({"http://d/": Drip(200, "text/turtle")})
    r = probe("http://d/", s, clock=lambda: now[0])
    assert classify(r) == "timeout"


def test_final_3xx_is_other_content():
    for status in (300, 304):
        r = probe("http://m/", Session({"http://m/": Resp(status, "text/html")}))
        assert classify(r) == "other content"


def test_non_http_iris_are_skipped_and_counted(tmp_path, monkeypatch):
    from ontometer_corpus.paper import iri_resolution as ir

    iris = ["http://a/", "urn:x:y", "tag:z,2020:o", "https://b/", " http://a/ "]
    frame = pd.DataFrame({"kind": ["ontology"] * 5, "ontology_iri": iris})
    monkeypatch.setattr("ontometer_corpus.ontology_metrics.load_ontology_metrics", lambda p: frame)
    monkeypatch.setattr("ontometer_corpus.ontology_metrics.structural_population", lambda d: d)
    assert ir.population_iris(CorpusPaths(tmp_path)) == ["http://a/", "https://b/"]
    pd.DataFrame(
        {"iri": ["http://a/"], "date": "2026-12-01", "category": ["rdf"], "n_redirects": [0]}
    ).to_parquet(tmp_path / "iri_resolution.parquet")
    c: Any = SimpleNamespace(
        iris_dir=tmp_path,
        stats={},
        p4=pd.DataFrame({"home_registry": ["LOV"] * 5, "ontology_iri": iris}),
    )
    iri_stats(c)
    assert c.stats["irinonhttp"] == "2"


def test_stats_use_placeholder_when_no_registry_is_large_enough(tmp_path):
    pd.DataFrame(
        {"iri": ["http://a/"], "date": "2026-12-01", "category": ["rdf"], "n_redirects": [0]}
    ).to_parquet(tmp_path / "iri_resolution.parquet")
    c: Any = SimpleNamespace(
        iris_dir=tmp_path,
        stats={},
        p4=pd.DataFrame({"home_registry": ["LOV"], "ontology_iri": ["http://a/"]}),
    )
    iri_stats(c)
    for key in ("irirdfmin", "irirdfminregistry", "irirdfmax", "irirdfmaxregistry"):
        assert c.stats[key] == "n/a"


def test_category_shares_partition_the_table(tmp_path):
    from ontometer_corpus.paper.iri_resolution import CATEGORIES

    cats = [cat for cat in CATEGORIES for _ in range(2)] + ["rdf"] * 2
    iris = [f"http://o{i}/" for i in range(len(cats))]
    pd.DataFrame(
        {"iri": iris, "date": "2026-12-01", "category": cats, "n_redirects": 0}
    ).to_parquet(tmp_path / "iri_resolution.parquet")
    c: Any = SimpleNamespace(
        iris_dir=tmp_path,
        stats={},
        p4=pd.DataFrame({"home_registry": ["LOV"] * len(cats), "ontology_iri": iris}),
    )
    iri_stats(c)
    keys = ("irirdf", "irihtml", "iriother", "iritimeout", "irirate", "irifailed")
    total = sum(float(c.stats[k].replace("\\%", "")) for k in keys)
    assert abs(total - 100.0) < 0.3
    assert c.stats["irifailed"] == "45.5\\%"
    assert c.stats["iritimeout"] == "9.1\\%"
    assert c.stats["irirate"] == "9.1\\%"
    assert c.stats["iriother"] == "9.1\\%"


def test_body_is_sniffed_when_the_type_is_generic_or_missing():
    jsonld = Resp(200, "application/octet-stream", b'{"@context": {"owl": "x"}}')
    assert classify(probe("http://j/", Session({"http://j/": jsonld}))) == "rdf"
    sparql_prefix = Resp(200, "", b"PREFIX owl: <http://www.w3.org/2002/07/owl#>")
    assert classify(probe("http://p/", Session({"http://p/": sparql_prefix}))) == "rdf"
    plain = Resp(200, "text/plain", b"@prefix : <x> .")
    assert classify(probe("http://t/", Session({"http://t/": plain}))) == "rdf"
    blob = Resp(200, "application/octet-stream", b"\x00\x01binary")
    assert classify(probe("http://b/", Session({"http://b/": blob}))) == "other content"


def test_html_is_not_sniffed_even_with_a_marker():
    page = Resp(200, "text/html", b'<script type="application/ld+json">{"@context": 1}</script>')
    assert classify(probe("http://h/", Session({"http://h/": page}))) == "html"


def test_table_keeps_the_redirect_chain(tmp_path):
    rows = [
        {
            **probe(
                "http://a/",
                Session(
                    {
                        "http://a/": Resp(
                            200,
                            "text/turtle",
                            b"@prefix",
                            url="http://c/",
                            history=[
                                SimpleNamespace(url="http://a/"),
                                SimpleNamespace(url="http://b/"),
                            ],
                        )
                    }
                ),
            ),
            "date": "2026-12-01",
        },
        {**probe("http://t/", Session({"http://t/": requests.Timeout()})), "chain": None},
    ]
    frame = resolution_table(rows)
    write_resolution_table(frame, tmp_path / "t.parquet")
    back = pd.read_parquet(tmp_path / "t.parquet").set_index("iri")
    assert list(back.at["http://a/", "chain"]) == ["http://a/", "http://b/", "http://c/"]
    assert list(back.at["http://t/", "chain"]) == []
    assert (
        back.at["http://a/", "n_redirects"] == 2 and back.at["http://t/", "category"] == "timeout"
    )


def test_table_with_only_empty_chains_writes(tmp_path):
    frame = resolution_table([{**probe("http://t/", Session({"http://t/": requests.Timeout()}))}])
    write_resolution_table(frame, tmp_path / "t.parquet")
    assert list(pd.read_parquet(tmp_path / "t.parquet")["chain"].iloc[0]) == []


def test_crawl_dates_and_expected_iris(tmp_path, capsys):
    pd.DataFrame(
        {
            "iri": ["http://a/", "http://b/"],
            "date": ["2026-12-01T23:00:00+00:00", "2026-12-03T01:00:00+00:00"],
            "category": ["rdf", "html"],
            "n_redirects": [0, 0],
        }
    ).to_parquet(tmp_path / "iri_resolution.parquet")
    iris = ["http://a/", "http://b/", "https://c/", "urn:x:y", "http://a/"]
    c: Any = SimpleNamespace(
        iris_dir=tmp_path,
        stats={},
        p4=pd.DataFrame({"home_registry": ["LOV"] * 5, "ontology_iri": iris}),
    )
    iri_stats(c)
    assert c.stats["iridatefirst"] == "2026-12-01" and c.stats["iridatelast"] == "2026-12-03"
    assert c.stats["iridate"] == "2026-12-01 to 2026-12-03"
    assert c.stats["iriexpected"] == "3"
    assert "lacks 1 of 3" in capsys.readouterr().err
