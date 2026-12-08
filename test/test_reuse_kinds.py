import networkx as nx

from ontometer_corpus.paper.reuse_kinds import hub_kinds, pair_kinds


def _g():
    g = nx.MultiDiGraph()
    g.add_edge(
        "a",
        "h",
        edge_type="usage",
        reference_kind="domain_vocabulary",
        n_logical_terms=0,
        n_annotation_terms=3,
    )
    g.add_edge(
        "b",
        "h",
        edge_type="usage",
        reference_kind="domain_vocabulary",
        n_logical_terms=2,
        n_annotation_terms=0,
    )
    g.add_edge("c", "h", edge_type="import", reference_kind="declared_import")
    g.add_edge(
        "a",
        "h",
        edge_type="usage",
        reference_kind="language",
        n_logical_terms=5,
        n_annotation_terms=0,
    )
    g.add_edge(
        "a",
        "a",
        edge_type="usage",
        reference_kind="domain_vocabulary",
        n_logical_terms=1,
        n_annotation_terms=0,
    )
    g.add_edge(
        "a",
        "x",
        edge_type="usage",
        reference_kind="domain_vocabulary",
        n_logical_terms=1,
        n_annotation_terms=0,
    )
    return g


def test_pair_kinds_ignores_language_self_loops_and_outside_nodes():
    pairs = pair_kinds(_g(), {"a", "b", "c", "h"}).set_index(["source", "target"])["kind"].to_dict()
    assert pairs == {("a", "h"): "annotation", ("b", "h"): "logical", ("c", "h"): "logical"}


def test_hub_kinds_counts_reusers_and_annotation_share():
    row = hub_kinds(pair_kinds(_g(), {"a", "b", "c", "h"}), top=1).iloc[0]
    assert (row["target"], row["reusers"], row["logical"]) == ("h", 3, 2)
    assert abs(row["annotation_share"] - 1 / 3) < 1e-9


def test_hub_kinds_table_header_carries_units():
    from types import SimpleNamespace

    from ontometer_corpus.paper.reuse_kinds import hub_kinds_table

    c = SimpleNamespace(
        g_all=_g(), corpus_nodes={"a", "b", "c", "h"}, home={n: "R" for n in "abch"}
    )
    header = hub_kinds_table(c).splitlines()[3]  # ty: ignore[invalid-argument-type]
    assert header.lstrip().startswith("Ontology & Registry")
    assert header.count("Logical (n)") == 2
    assert header.count("Annotation only (\\%)") == 2
