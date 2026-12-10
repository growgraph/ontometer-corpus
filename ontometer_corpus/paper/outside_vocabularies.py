"""Vocabularies that corpus ontologies use and no registry in the corpus holds.

``outside_table`` lists the external namespaces used as domain vocabulary, each with a
rule-based kind; only ``vocabulary`` means no registry row holds it. ``sheet`` writes the top
rows for hand verdicts; the figure and statistics read the reviewed sheet.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

import click
import pandas as pd

from ontometer_corpus.paths import CorpusPaths, corpus_paths

if TYPE_CHECKING:
    import matplotlib.pyplot as plt

    from ontometer_corpus.paper.figures import Corpus

SHEET = "outside_review.csv"
#: Columns filled by hand in the review sheet: the verdict, a note with the lookup behind it,
#: who drafted it and who confirmed it (empty until confirmed).
REVIEW_COLUMNS = ("verdict", "note", "drafted_by", "confirmed_by")
MIN_PREFIX_SEGMENTS = 2
LANGUAGE_PATTERNS = ("www.w3.org/xml/1998",)
INSTANCE_PATTERNS = ("dbpedia.org/resource", "wikidata.org/wiki", "wikidata.org/entity", "/umls/id")
VERDICTS = (
    "vocabulary",
    "instance data",
    "language",
    "web page",
    "not a namespace",
    "registered",
    "listed, not in corpus",
)
WEB_PAGE_PATTERNS = (
    "/wiki",
    "wiki.",
    "/index.php",
    "/papers",
    "groups.google.com",
    "/issues",
    "/docs",
    ".pdf",
    ".html",
    ".htm",
)
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def namespace_key(ns: str) -> str:
    """Comparison key: scheme dropped, host lower-cased, trailing ``/`` and ``#`` stripped."""
    rest = _SCHEME.sub("", ns.strip())
    host, sep, path = rest.partition("/")
    return (host.lower() + sep + path).rstrip("/#")


def looks_like_web_page(ns: str) -> bool:
    """Whether ``ns`` has the shape of a web page rather than a vocabulary namespace."""
    low = ns.lower()
    return any(p in low for p in WEB_PAGE_PATTERNS)


def is_host_only(ns: str) -> bool:
    """Whether ``ns`` is a bare host (empty path), which names no vocabulary."""
    return "/" not in namespace_key(ns)


def _stem(key: str) -> str:
    return re.sub(r"\.(owl|rdf|ttl|xml|nt|n3|jsonld)$", "", key)


def keys_match(a: str, b: str) -> bool:
    """Equal keys (file suffix aside), or one a path prefix of the other.

    A prefix must have at least ``MIN_PREFIX_SEGMENTS`` path segments after the host; shorter
    keys (a bare host, ``obo``) match by equality only.
    """
    a, b = _stem(a), _stem(b)
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return short.count("/") >= MIN_PREFIX_SEGMENTS and long.startswith(short + "/")


class KeyIndex:
    """Namespace keys grouped by host, so a match is searched within one host only."""

    def __init__(self, iris: Iterable[str]):
        self._by_host: dict[str, list[str]] = {}
        for iri in iris:
            key = namespace_key(str(iri))
            if key:
                self._by_host.setdefault(key.partition("/")[0], []).append(key)

    def matches(self, key: str) -> str | None:
        """First indexed key that matches ``key``, or ``None``."""
        for other in self._by_host.get(key.partition("/")[0], ()):
            if keys_match(key, other):
                return other
        return None


_ONTOPORTAL_ACRONYM = re.compile(
    r"^[a-zA-Z][a-zA-Z0-9+.-]*://[^/]+/ontologies/([^/?#]+)/?(?:$|submissions/|download)"
)


def ontoportal_acronym(url: str) -> str | None:
    """Lower-cased acronym of an OntoPortal ontology URL, ``<host>/ontologies/<ACRONYM>``.

    The URL may go on only to a submission or download path.
    """
    m = _ONTOPORTAL_ACRONYM.match(url.strip())
    return m.group(1).lower() if m else None


def last_segment(ns: str) -> str:
    """Lower-cased last path segment of ``ns`` (empty for a bare host)."""
    host, _, path = namespace_key(ns).partition("/")
    return path.rpartition("/")[2].lower() if path else ""


class Listed:
    """What the registry rows hold: ontology IRIs, canonical URLs and OntoPortal acronyms.

    A namespace is listed when its key matches an ontology IRI or a canonical URL
    (``keys_match``), or when its last path segment equals the acronym of an OntoPortal
    canonical URL.
    """

    def __init__(self, ontology_iris: Iterable[str], canonical_urls: Iterable[str]):
        canonical = [str(u) for u in canonical_urls if u]
        self._keys = KeyIndex([*(str(i) for i in ontology_iris if i), *canonical])
        self._acronyms = {a for a in map(ontoportal_acronym, canonical) if a}

    def matches(self, ns: str) -> bool:
        """Whether some registry row holds ``ns``."""
        if self._keys.matches(namespace_key(ns)):
            return True
        seg = last_segment(ns)
        return bool(seg) and seg in self._acronyms


def _listed(paths: CorpusPaths) -> Listed:
    conn = sqlite3.connect(f"file:{paths.db_path}?mode=ro", uri=True)
    try:
        iris = conn.execute(
            "SELECT DISTINCT ontology_iri FROM corpus_registry WHERE ontology_iri IS NOT NULL"
        ).fetchall()
        urls = conn.execute(
            "SELECT DISTINCT canonical_url FROM corpus_registry WHERE canonical_url IS NOT NULL"
        ).fetchall()
    finally:
        conn.close()
    return Listed((r[0] for r in iris), (r[0] for r in urls))


def outside_table(c: Corpus) -> pd.DataFrame:
    """Used namespaces, one row per ``namespace_key``: ``namespace, n_ontologies, auto_kind``.

    ``auto_kind`` is ``not a namespace`` (bare host), ``language`` (reserved serialisation
    namespace), ``instance data`` (entity namespace), ``web page``, ``registered`` (a corpus
    ontology holds it), ``listed, not in corpus`` (a registry row holds it by ontology IRI,
    canonical URL or OntoPortal acronym, no corpus ontology does) or ``vocabulary``.
    """
    in_corpus = KeyIndex(c.corpus_nodes)
    listed = _listed(c.paths)
    corpus = set(c.corpus_nodes)
    users: dict[str, set[str]] = {}
    variants: dict[str, dict[str, set[str]]] = {}
    for u, v, d in c.g_all.edges(data=True):
        if d.get("reference_kind") != "domain_vocabulary":
            continue
        for src, dst in ((u, v), (v, u)):
            if src in corpus and str(dst).startswith("external:"):
                ns = str(dst).removeprefix("external:")
                key = namespace_key(ns)
                users.setdefault(key, set()).add(src)
                variants.setdefault(key, {}).setdefault(ns, set()).add(src)
                break
    rows = []
    for key, who in users.items():
        rep = min(variants[key], key=lambda n: (-len(variants[key][n]), n))
        if is_host_only(rep):
            kind = "not a namespace"
        elif any(p in namespace_key(rep).lower() for p in LANGUAGE_PATTERNS):
            kind = "language"
        elif any(p in namespace_key(rep) for p in INSTANCE_PATTERNS):
            kind = "instance data"
        elif looks_like_web_page(rep):
            kind = "web page"
        elif in_corpus.matches(key):
            kind = "registered"
        elif listed.matches(rep):
            kind = "listed, not in corpus"
        else:
            kind = "vocabulary"
        rows.append((rep, len(who), kind))
    out = pd.DataFrame(rows, columns=["namespace", "n_ontologies", "auto_kind"])
    return out.sort_values(["n_ontologies", "namespace"], ascending=[False, True]).reset_index(
        drop=True
    )


# ---------------------------------------------------------------- commands
@click.group()
def main() -> None:
    """List and review the vocabularies no registry holds."""


@main.command()
@click.option("--out", "out_dir", type=click.Path(path_type=Path), required=True)
@click.option("--top", type=int, default=60, show_default=True)
@click.option("--force", is_flag=True, help="Overwrite an existing review sheet.")
@corpus_paths
def sheet(out_dir: Path, top: int, force: bool, paths: CorpusPaths) -> None:
    """Write ``outside_review.csv``: the ``top`` namespaces by ontologies, verdicts empty.

    An existing sheet holds hand verdicts, so it is kept unless ``--force`` is given.
    """
    if (out_dir / SHEET).exists() and not force:
        raise click.ClickException(f"{out_dir / SHEET} exists; pass --force to overwrite it")
    from ontometer_corpus.paper.figures import Corpus

    table = outside_table(Corpus(paths)).head(top).assign(**dict.fromkeys(REVIEW_COLUMNS, ""))
    out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_dir / SHEET, index=False)
    click.echo(f"  {len(table)} rows\n{table['auto_kind'].value_counts().to_string()}")


# ---------------------------------------------------------------- figure and statistics
def _reviewed(c: Corpus) -> pd.DataFrame | None:
    """The reviewed sheet sorted by ontologies (descending, stable), or ``None``."""
    if c.outside_dir is None:
        return None
    frame = pd.read_csv(Path(c.outside_dir) / SHEET, keep_default_na=False)
    frame["verdict"] = frame["verdict"].astype(str).str.strip()
    unknown = sorted(set(frame["verdict"]) - set(VERDICTS) - {""})
    if unknown:
        raise ValueError(f"unknown verdicts in {SHEET}: {unknown}")
    return frame.sort_values("n_ontologies", ascending=False, kind="stable").reset_index(drop=True)


def _filled(frame: pd.DataFrame, column: str) -> pd.Series:
    """Rows where ``column`` is non-empty; a missing column means none."""
    if column not in frame:
        return pd.Series(False, index=frame.index)
    return frame[column].astype(str).str.strip() != ""


def outside_stats(c: Corpus) -> None:
    """Fill ``c.stats`` with the ``outside*`` macros from the reviewed sheet.

    ``outsidedrafted`` and ``outsideconfirmed`` count rows with ``drafted_by`` and
    ``confirmed_by`` filled; a sheet without either column counts none. ``outsidetop`` is
    escaped for LaTeX.
    """
    from ontometer_corpus.paper.figstyle import fmt_int
    from ontometer_corpus.paper.figures import _tex_escape

    frame = _reviewed(c)
    if frame is None:
        return
    s = c.stats
    s["outsiderows"] = fmt_int(len(frame))
    for key, verdict in (
        ("outsidevocab", "vocabulary"),
        ("outsideinstance", "instance data"),
        ("outsidelanguage", "language"),
        ("outsideweb", "web page"),
        ("outsidenotns", "not a namespace"),
        ("outsideregistered", "registered"),
        ("outsidelisted", "listed, not in corpus"),
        ("outsideundecided", ""),
    ):
        s[key] = fmt_int(int((frame["verdict"] == verdict).sum()))
    s["outsidedrafted"] = fmt_int(int(_filled(frame, "drafted_by").sum()))
    s["outsideconfirmed"] = fmt_int(int(_filled(frame, "confirmed_by").sum()))
    vocab = frame[frame["verdict"] == "vocabulary"]
    s["outsidetop"] = _tex_escape(str(vocab["namespace"].iloc[0])) if len(vocab) else "n/a"
    s["outsidetopn"] = fmt_int(int(vocab["n_ontologies"].iloc[0])) if len(vocab) else "n/a"


def fig_outside(c: Corpus) -> plt.Figure | None:
    """Ontologies using each reviewed namespace, bars coloured by verdict."""
    import matplotlib.pyplot as plt

    from ontometer_corpus.paper.figstyle import (
        BRAND_BLUE,
        FULL,
        NEUTRAL,
        NEUTRAL_LIGHT,
        STATUS_CRITICAL,
        STATUS_WARNING,
        TEXT_MUTED,
    )

    frame = _reviewed(c)
    if frame is None:
        return None
    frame = frame.head(25)
    colors = {
        "vocabulary": BRAND_BLUE,
        "instance data": "#7f9cc4",
        "language": "#8c6bb1",
        "web page": NEUTRAL,
        "not a namespace": NEUTRAL_LIGHT,
        "registered": STATUS_CRITICAL,
        "listed, not in corpus": STATUS_WARNING,
    }
    fig, ax = plt.subplots(figsize=(FULL, 0.2 * max(len(frame), 1) + 0.9))
    ax.barh(
        range(len(frame)),
        frame["n_ontologies"],
        color=[colors.get(v, TEXT_MUTED) for v in frame["verdict"]],
        height=0.7,
    )
    ax.set_yticks(range(len(frame)))
    ax.set_yticklabels(frame["namespace"], fontsize=6)
    ax.set_ylim(len(frame) - 0.5, -0.5)
    ax.set_xlabel("ontologies using the namespace", color=TEXT_MUTED)
    ax.tick_params(axis="y", length=0)
    handles = [plt.Rectangle((0, 0), 1, 1, color=col) for col in colors.values()]
    ax.legend(handles, list(colors), fontsize=6, frameon=False, loc="lower right")
    fig.tight_layout(pad=0.2)
    return fig


if __name__ == "__main__":
    main()
