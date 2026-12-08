"""Logical reuse against annotation-only reuse between corpus ontologies.

A pair (reuser, reused) counts once. It is *logical* when the reuser imports the other
ontology or uses at least one of its terms in axioms (``n_logical_terms > 0``), and
*annotation* when every use of its domain vocabulary is in annotations only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import networkx as nx
import pandas as pd

from ontometer_corpus.paper.figstyle import fmt_int, fmt_pct

if TYPE_CHECKING:
    from ontometer_corpus.paper.figures import Corpus

TOP_HUBS = 20


def pair_kinds(g: nx.MultiDiGraph, nodes: set[str]) -> pd.DataFrame:
    """One row per ordered pair of distinct ``nodes`` linked by an import or domain-vocabulary usage.

    Columns ``source, target, kind``; ``kind`` is ``logical`` if any import edge or any usage
    edge with ``n_logical_terms > 0`` joins the pair, else ``annotation``.
    """
    logical: dict[tuple[str, str], bool] = {}
    for u, v, d in g.edges(data=True):
        if u == v or u not in nodes or v not in nodes:
            continue
        if d.get("edge_type") == "import":
            is_logical = True
        elif d.get("edge_type") == "usage" and d.get("reference_kind") == "domain_vocabulary":
            is_logical = (d.get("n_logical_terms") or 0) > 0
        else:
            continue
        logical[(u, v)] = logical.get((u, v), False) or is_logical
    rows = [
        (u, v, "logical" if is_logical else "annotation") for (u, v), is_logical in logical.items()
    ]
    return pd.DataFrame(rows, columns=["source", "target", "kind"])


def hub_kinds(pairs: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """The ``top`` targets by reusers of any kind: ``target, reusers, logical, annotation_share``."""
    grouped = pairs.groupby("target")["kind"]
    out = pd.DataFrame(
        {
            "reusers": grouped.size(),
            "logical": grouped.apply(lambda k: int((k == "logical").sum())),
        }
    )
    out["annotation_share"] = 1 - out["logical"] / out["reusers"]
    out = out.reset_index().sort_values(["reusers", "target"], ascending=[False, True])
    return out.head(top).reset_index(drop=True)


def _name(node: str) -> str:
    from ontometer_corpus.paper.figures import _short_label

    return _short_label(node).removesuffix(".owl")


def hub_kinds_table(c: Corpus) -> str:
    """The most reused corpus ontologies as a LaTeX table: reusers, logical reusers, annotation-only share."""
    from ontometer_corpus.paper.figures import _tex_escape

    hubs = hub_kinds(pair_kinds(c.g_all, c.corpus_nodes), top=10)
    cells = [
        f"\\texttt{{{_tex_escape(_name(r.target))}}} & {_tex_escape(c.home[r.target])}"
        f" & {fmt_int(r.reusers)} & {fmt_int(r.logical)} & {fmt_pct(r.annotation_share * 100)}"
        for r in hubs.itertuples()
    ]
    half = (len(cells) + 1) // 2
    left, right = cells[:half], cells[half:] + [" & & & & "] * (2 * half - len(cells))
    rows = [f"  {a} && {b} \\\\" for a, b in zip(left, right)]
    return "\n".join(
        [
            "% Generated from the corpus tables by `ontometer-corpus paper figures`; do not edit.",
            "\\begin{tabular}{@{}llrrr@{\\hspace{0.9em}}c@{\\hspace{0.9em}}llrrr@{}}",
            "  \\toprule",
            "  Ontology & Registry & Reusers & Logical (n) & Annotation only (\\%) &&"
            " Ontology & Registry & Reusers & Logical (n) & Annotation only (\\%) \\\\",
            "  \\cmidrule(r){1-5}\\cmidrule(l){7-11}",
            *rows,
            "  \\bottomrule",
            "\\end{tabular}",
        ]
    )


def _join(names: list[str]) -> str:
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def reuse_kind_stats(c: Corpus) -> None:
    """Fill ``c.stats`` with the ``kind*`` macros (pair counts, shares, metadata and logical hubs)."""
    from ontometer_corpus.paper.figures import _tex_escape

    pairs = pair_kinds(c.g_all, c.corpus_nodes)
    n = len(pairs)
    annotation = int((pairs["kind"] == "annotation").sum())
    s = c.stats
    s["kindpairs"] = fmt_int(n)
    s["kindannotation"] = fmt_int(annotation)
    s["kindannotationshare"] = fmt_pct(annotation / n * 100)
    s["kindlogicalshare"] = fmt_pct((n - annotation) / n * 100)
    hubs = hub_kinds(pairs, top=TOP_HUBS).sort_values(
        ["annotation_share", "reusers"], ascending=[False, False], kind="stable"
    )
    label = lambda frame: _join([_tex_escape(_name(t)) for t in frame["target"]])  # noqa: E731
    s["kindmetadatahubs"] = label(hubs.head(3))
    s["kindlogicalhubs"] = label(hubs.tail(3).iloc[::-1])
