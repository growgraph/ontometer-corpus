"""T, the term subsumption DAG, as the corpus stores it."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ontometer_corpus.network.entities import (
    EDGE_BRIDGE,
    EDGE_COPY,
    EDGE_OWN_FOREIGN,
    EDGE_OWN_INTERNAL,
    EXTERNAL,
    in_term_dag,
)
from ontometer_corpus.paths import CorpusPaths
from ontometer_corpus.steps.entity_network import write_term_dag


def test_t_keeps_entitled_edges_and_copies_of_unowned_terms():
    kind = np.array([EDGE_OWN_INTERNAL, EDGE_OWN_FOREIGN, EDGE_BRIDGE, EDGE_COPY, EDGE_COPY])
    home_child = np.array([0, 0, 1, 1, EXTERNAL])
    assert in_term_dag(kind, home_child).tolist() == [True, True, True, False, True]


def test_write_term_dag_keeps_asserters_and_only_terms_of_t(tmp_path):
    names = ["a", "b", "c", "x", "y"]
    # a, b homed in onto 0; c homed in onto 1; x, y owned by no corpus ontology.
    term_home = np.array([0, 0, 1, EXTERNAL, EXTERNAL])
    edges = pd.DataFrame(
        {
            "onto": [0, 2, 1, 2, 2],
            "child": [0, 0, 2, 2, 3],
            "parent": [1, 1, 0, 1, 4],
            "kind": [EDGE_OWN_INTERNAL, EDGE_COPY, EDGE_OWN_FOREIGN, EDGE_COPY, EDGE_COPY],
        }
    )
    paths = CorpusPaths(corpus_dir=tmp_path)
    write_term_dag(paths, names, term_home, edges)

    t_edges = pd.read_parquet(paths.term_dag_edges_path)
    assert list(t_edges.itertuples(index=False, name=None)) == [
        (0, 0, 1, EDGE_OWN_INTERNAL),
        (1, 2, 0, EDGE_OWN_FOREIGN),
        (2, 3, 4, EDGE_COPY),
    ]
    nodes = pd.read_parquet(paths.term_dag_nodes_path)
    assert nodes["term"].tolist() == [0, 1, 2, 3, 4]
    assert nodes["iri"].tolist() == names
    assert nodes["home"].tolist() == term_home.tolist()
