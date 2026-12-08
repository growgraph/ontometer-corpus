import sqlite3
from typing import cast

import click
import networkx as nx
import pandas as pd
import pytest
from click.testing import CliRunner

from ontometer_corpus.paper.figures import Corpus
from ontometer_corpus.paper.outside_vocabularies import (
    keys_match,
    last_segment,
    looks_like_web_page,
    main,
    namespace_key,
    ontoportal_acronym,
    outside_stats,
    outside_table,
)


def test_namespace_key_matches_disguised_corpus_namespaces():
    assert namespace_key("https://Schema.org/") == namespace_key("http://schema.org")
    assert namespace_key("http://purl.org/dc/terms#") == namespace_key("http://purl.org/dc/terms/")


def test_web_pages_are_not_vocabularies():
    assert looks_like_web_page("https://github.com/obophenotype/uberon/wiki")
    assert looks_like_web_page("https://groups.google.com/d/msg/bfo-owl-devel/s9Uug5QmAws")
    assert looks_like_web_page("http://wiki.geneontology.org/index.php")
    assert not looks_like_web_page("http://semanticscience.org/resource")


def test_keys_match_prefix_and_file_suffix():
    assert keys_match("w3.org/2004/02/skos", "w3.org/2004/02/skos/core")
    assert keys_match("purl.obolibrary.org/obo/chebi", "purl.obolibrary.org/obo/chebi.owl")
    assert not keys_match("purl.org/dc/terms", "purl.org/dc/termsx")


def test_short_keys_match_by_equality_only():
    assert not keys_match("purl.obolibrary.org/obo", "purl.obolibrary.org/obo/GOREL_")
    assert not keys_match("w3id.org", "w3id.org/x/y")
    assert keys_match("purl.obolibrary.org/obo", "purl.obolibrary.org/obo")


class _Paths:
    def __init__(self, tmp_path):
        self.db_path = tmp_path / "c.db"


class _Corpus:
    def __init__(self, tmp_path, outside_dir=None):
        self.paths = _Paths(tmp_path)
        conn = sqlite3.connect(self.paths.db_path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS corpus_registry (ontology_iri TEXT, canonical_url TEXT)"
        )
        conn.executemany(
            "INSERT INTO corpus_registry VALUES (?, ?)",
            [
                ("http://purl.org/dc/terms/", "https://reg.org/dc"),
                ("http://x.org/v.owl", "https://reg.org/v"),
                ("http://purl.obolibrary.org/obo/", "https://reg.org/obo"),
                ("http://other.net/ontologies/nope/x.owl", "https://reg.org/n"),
                (None, "https://bioportal.bioontology.org/ontologies/SNOMEDCT"),
                (None, "https://data.reg.org/ontologies/ABC/submissions/1/download"),
                (None, "https://site.org/vocabs/canon/"),
            ],
        )
        conn.commit()
        conn.close()
        g = nx.MultiDiGraph()
        for o, ns in [
            ("http://held.org/onto", "http://Held.org/onto/"),
            ("http://other.org/o", "https://held.org/onto"),
            ("http://a.org/o", "http://x.org/v#"),
            ("http://b.org/o", "http://x.org/v#"),
            ("http://a.org/o", "http://x.org/wiki"),
            ("http://a.org/o", "http://pre.org/a/skos"),
            ("http://a.org/o", "http://chebi.org/obo/chebi"),
            ("http://a.org/o", "http://purl.org/dc/terms"),
            ("http://b.org/o", "https://purl.org/dc/terms/"),
            ("http://a.org/o", "http://redeclared.org/ns"),
            ("http://a.org/o", "https://w3id.org"),
            ("http://a.org/o", "http://purl.obolibrary.org/obo/GOREL_"),
            ("http://a.org/o", "http://dbpedia.org/resource"),
            ("http://a.org/o", "http://www.w3.org/XML/1998"),
            ("http://a.org/o", "http://purl.bioontology.org/ontology/SNOMEDCT"),
            ("http://a.org/o", "http://purl.bioontology.org/ontology/abc"),
            ("http://a.org/o", "http://purl.bioontology.org/ontology/NOPE"),
            ("http://a.org/o", "http://site.org/vocabs/canon#"),
        ]:
            g.add_edge(o, f"external:{ns}", reference_kind="domain_vocabulary")
        g.add_edge("http://a.org/o", "external:http://lang.org/", reference_kind="language")
        self.g_all = g
        self.corpus_nodes = [
            "http://held.org/onto",
            "http://other.org/o",
            "http://a.org/o",
            "http://b.org/o",
            "http://pre.org/a/skos/core",
            "http://chebi.org/obo/chebi.owl",
        ]
        self.outside_dir = outside_dir
        self.stats = {}


def _corpus(tmp_path, outside_dir=None) -> Corpus:
    return cast(Corpus, _Corpus(tmp_path, outside_dir))


def test_outside_table_classifies(tmp_path):
    t = outside_table(_corpus(tmp_path)).set_index("namespace")
    kind = t["auto_kind"]
    assert t.loc["http://x.org/v#", "n_ontologies"] == 2
    assert kind["http://x.org/v#"] == "listed, not in corpus"
    assert kind["http://x.org/wiki"] == "web page"
    assert kind["https://w3id.org"] == "not a namespace"
    assert kind["http://pre.org/a/skos"] == "registered"
    assert kind["http://chebi.org/obo/chebi"] == "registered"
    assert kind["http://redeclared.org/ns"] == "vocabulary"
    assert kind["http://purl.obolibrary.org/obo/GOREL_"] == "vocabulary"
    assert kind["http://dbpedia.org/resource"] == "instance data"
    assert kind["http://www.w3.org/XML/1998"] == "language"
    assert "http://lang.org/" not in t.index


def test_variants_group_into_one_row_by_distinct_ontologies(tmp_path):
    t = outside_table(_corpus(tmp_path))
    dc = t[t["namespace"].str.contains("purl.org/dc/terms")]
    assert len(dc) == 1 and dc["n_ontologies"].iloc[0] == 2
    assert dc["auto_kind"].iloc[0] == "listed, not in corpus"
    held = t[t["namespace"].str.lower().str.contains("held.org")]
    assert len(held) == 1 and held["n_ontologies"].iloc[0] == 2
    assert held["auto_kind"].iloc[0] == "registered"


def test_listed_by_canonical_url_or_ontoportal_acronym(tmp_path):
    kind = outside_table(_corpus(tmp_path)).set_index("namespace")["auto_kind"]
    assert kind["http://purl.bioontology.org/ontology/SNOMEDCT"] == "listed, not in corpus"
    assert kind["http://purl.bioontology.org/ontology/abc"] == "listed, not in corpus"
    assert kind["http://site.org/vocabs/canon#"] == "listed, not in corpus"
    assert kind["http://purl.bioontology.org/ontology/NOPE"] == "vocabulary"


def test_ontoportal_acronym_and_last_segment():
    assert ontoportal_acronym("https://data.reg.org/ontologies/ABC/submissions/1/download") == "abc"
    assert ontoportal_acronym("http://bioportal.bioontology.org/ontologies/ACGT-MO") == "acgt-mo"
    assert ontoportal_acronym("https://raw.githubusercontent.com/x/ontologies/master/a.owl") is None
    assert ontoportal_acronym("http://site.net/ontologies/2006/01/a.owl") is None
    assert last_segment("http://purl.bioontology.org/ontology/SNOMEDCT/") == "snomedct"
    assert last_segment("https://w3id.org") == ""


def _sheet(tmp_path, verdicts):
    pd.DataFrame(
        {
            "namespace": [f"http://x.org/{i}" for i in range(len(verdicts))],
            "n_ontologies": [2, 5, 3, 1][: len(verdicts)],
            "auto_kind": "vocabulary",
            "verdict": verdicts,
            "note": "",
            "drafted_by": "claude",
        }
    ).to_csv(tmp_path / "outside_review.csv", index=False)


def test_stats_count_buckets_and_top_from_vocabulary_rows(tmp_path):
    _sheet(tmp_path, ["vocabulary", "web page", "vocabulary", "language"])
    c = _corpus(tmp_path, outside_dir=tmp_path)
    outside_stats(c)
    assert c.stats["outsidevocab"] == "2"
    assert c.stats["outsideweb"] == "1"
    assert c.stats["outsidelanguage"] == "1"
    assert c.stats["outsideundecided"] == "0"
    assert c.stats["outsidedrafted"] == "4"
    assert c.stats["outsidetop"] == "http://x.org/2"
    assert c.stats["outsidetopn"] == "3"
    c2 = _corpus(tmp_path)
    outside_stats(c2)
    assert c2.stats == {}


def test_stats_reject_unknown_verdict(tmp_path):
    _sheet(tmp_path, ["vocabulary", "maybe"])
    with pytest.raises(ValueError, match="maybe"):
        outside_stats(_corpus(tmp_path, outside_dir=tmp_path))


def test_cli_help():
    assert isinstance(main, click.Group)
    assert CliRunner().invoke(main, ["sheet", "--help"]).exit_code == 0


def test_confirmed_counts_filled_rows_and_missing_column_counts_none(tmp_path):
    _sheet(tmp_path, ["vocabulary", "web page", "vocabulary"])
    c = _corpus(tmp_path, outside_dir=tmp_path)
    outside_stats(c)
    assert c.stats["outsideconfirmed"] == "0"
    frame = pd.read_csv(tmp_path / "outside_review.csv", keep_default_na=False)
    frame["confirmed_by"] = ["author", "", " "]
    frame.to_csv(tmp_path / "outside_review.csv", index=False)
    c = _corpus(tmp_path, outside_dir=tmp_path)
    outside_stats(c)
    assert c.stats["outsideconfirmed"] == "1" and c.stats["outsidedrafted"] == "3"


def test_top_namespace_is_escaped_for_latex(tmp_path):
    pd.DataFrame(
        {
            "namespace": ["http://x.org/a_b#"],
            "n_ontologies": [4],
            "auto_kind": "vocabulary",
            "verdict": ["vocabulary"],
            "note": "",
        }
    ).to_csv(tmp_path / "outside_review.csv", index=False)
    c = _corpus(tmp_path, outside_dir=tmp_path)
    outside_stats(c)
    assert c.stats["outsidetop"] == "http://x.org/a\\_b\\#"
    assert c.stats["outsidedrafted"] == "0" and c.stats["outsideconfirmed"] == "0"


def test_sheet_refuses_to_overwrite_without_force(tmp_path, monkeypatch):
    from ontometer_corpus.paper import outside_vocabularies as ov

    existing = tmp_path / "outside_review.csv"
    existing.write_text("namespace,verdict\nhttp://x.org/a,vocabulary\n")
    monkeypatch.setattr("ontometer_corpus.paper.figures.Corpus", lambda paths: None)
    monkeypatch.setattr(
        ov,
        "outside_table",
        lambda c: pd.DataFrame(
            {"namespace": ["http://y.org/b"], "n_ontologies": [1], "auto_kind": ["vocabulary"]}
        ),
    )
    args = ["sheet", "--out", str(tmp_path), "--corpus", str(tmp_path)]
    refused = CliRunner().invoke(main, args)
    assert refused.exit_code != 0 and "--force" in refused.output
    assert existing.read_text() == "namespace,verdict\nhttp://x.org/a,vocabulary\n"
    forced = CliRunner().invoke(main, [*args, "--force"])
    assert forced.exit_code == 0, forced.output
    written = pd.read_csv(existing, keep_default_na=False)
    assert list(written.columns) == [
        "namespace",
        "n_ontologies",
        "auto_kind",
        "verdict",
        "note",
        "drafted_by",
        "confirmed_by",
    ]
    assert written["namespace"].tolist() == ["http://y.org/b"]
