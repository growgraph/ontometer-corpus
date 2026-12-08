"""Whether ontology IRIs resolve, checked once and dated.

``crawl`` requests each distinct ontology IRI of the analysed population (one GET, content
negotiation for RDF, redirects followed) and caches every answer as JSON without the body.
``analyse`` turns the cached answers into one table row per IRI; the figure and the
statistics read that table.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import click
import pandas as pd
import requests

from ontometer_corpus.paper.github_ontologies import Cache
from ontometer_corpus.paths import CorpusPaths, corpus_paths

if TYPE_CHECKING:
    import matplotlib.pyplot as plt

    from ontometer_corpus.paper.figures import Corpus

ACCEPT = "text/turtle, application/rdf+xml;q=0.9, application/ld+json;q=0.8, text/html;q=0.5"
TIMEOUT = 20
DEADLINE = 60
PAUSE = 1.0
MAX_REDIRECTS = 10
SNIFF_BYTES = 4096
BODY_LIMIT = 2_000_000
USER_AGENT = "ontometer-corpus-iri-check/0.1"
MIN_REGISTRY = 20
CATEGORIES = (
    "rdf",
    "html",
    "other content",
    "client error",
    "rate limited",
    "server error",
    "timeout",
    "tls error",
    "connection error",
    "redirect loop",
)
FAILED = ("client error", "server error", "tls error", "connection error", "redirect loop")
RDF_TYPES = {
    "text/turtle",
    "application/rdf+xml",
    "application/ld+json",
    "application/n-triples",
    "application/owl+xml",
    "text/n3",
    "application/n-quads",
    "application/trig",
}
_MARKERS = (b"rdf:RDF", b"@prefix", b"PREFIX", b"@context", b"<Ontology")
#: Content types whose body is sniffed for ``_MARKERS``; ``""`` is a missing type.
SNIFFED_TYPES = {
    "",
    "application/xml",
    "text/xml",
    "text/plain",
    "application/octet-stream",
    "application/json",
}
_FAILURES = {"timeout", "tls error", "connection error", "redirect loop"}


def _empty(iri: str, error: str | None) -> dict:
    return {
        "iri": iri,
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": None,
        "final_url": None,
        "chain": [],
        "content_type": None,
        "body_bytes": 0,
        "body_sha256": None,
        "looks_rdf": False,
        "error": error,
    }


def probe(iri: str, session, clock=time.monotonic) -> dict:
    """One GET of ``iri``: status, redirect chain, content type, size and hash of the body (not kept).

    The whole request, body included, is cut off after ``DEADLINE`` seconds as a timeout.
    """
    started = clock()
    try:
        resp = session.get(
            iri,
            headers={"Accept": ACCEPT, "User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            allow_redirects=True,
            stream=True,
        )
    except requests.Timeout:
        return _empty(iri, "timeout")
    except requests.exceptions.SSLError:
        return _empty(iri, "tls error")
    except requests.TooManyRedirects:
        return _empty(iri, "redirect loop")
    except requests.RequestException:
        return _empty(iri, "connection error")
    result = _empty(iri, None)
    try:
        digest, size, head = hashlib.sha256(), 0, b""
        try:
            for chunk in resp.iter_content(65536):
                if clock() - started > DEADLINE:
                    return _empty(iri, "timeout")
                chunk = chunk[: BODY_LIMIT - size]
                if not chunk:
                    break
                if len(head) < SNIFF_BYTES:
                    head += chunk[: SNIFF_BYTES - len(head)]
                digest.update(chunk)
                size += len(chunk)
                if size >= BODY_LIMIT:
                    break
        except requests.Timeout:
            return _empty(iri, "timeout")
        except requests.RequestException:
            return _empty(iri, "connection error")
        result.update(
            status=int(resp.status_code),
            final_url=str(resp.url),
            chain=[h.url for h in resp.history] + [str(resp.url)],
            content_type=str(resp.headers.get("Content-Type") or ""),
            body_bytes=size,
            body_sha256=digest.hexdigest() if size else None,
            looks_rdf=any(m in head for m in _MARKERS),
        )
    finally:
        resp.close()
    return result


def classify(result: dict) -> str:
    """One of :data:`CATEGORIES` for a probe result."""
    error = result.get("error")
    if error:
        return error if error in _FAILURES else "connection error"
    status = result.get("status")
    if status == 429:
        return "rate limited"
    if status is None or status >= 500:
        return "server error"
    if status >= 400:
        return "client error"
    if status >= 300:
        return "other content"
    ctype = (result.get("content_type") or "").split(";")[0].strip().lower()
    if ctype in RDF_TYPES:
        return "rdf"
    if ctype in SNIFFED_TYPES and result.get("looks_rdf"):
        return "rdf"
    if ctype in ("text/html", "application/xhtml+xml"):
        return "html"
    return "other content"


def resolution_table(rows: list[dict]) -> pd.DataFrame:
    """One row per probe result, with its category, its redirect count and its redirect ``chain``."""
    if not rows:
        return pd.DataFrame(columns=["iri", "category", "n_redirects", "chain"])
    frame = pd.DataFrame(rows)
    frame["chain"] = [
        [str(u) for u in (ch or [])] for ch in frame.get("chain", [None] * len(frame))
    ]
    frame["category"] = [classify(r) for r in rows]
    frame["n_redirects"] = [max(len(ch) - 1, 0) for ch in frame["chain"]]
    return frame.sort_values("iri").reset_index(drop=True)


def write_resolution_table(frame: pd.DataFrame, path: Path) -> None:
    """Write ``frame`` to parquet with ``chain`` typed as a list of strings, empty lists included."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    table = pa.Table.from_pandas(frame.drop(columns="chain"), preserve_index=False)
    chain = pa.array(list(frame["chain"]), type=pa.list_(pa.string()))
    pq.write_table(table.append_column("chain", chain), path)


def _host(iri: str) -> str:
    try:
        return (urlsplit(iri).hostname or "").lower()
    except ValueError:
        return ""


def crawl_iris(iris: list[str], cache: Cache, session, sleep=time.sleep) -> list[dict]:
    """Probe each IRI, reading the cache first; only misses are requested (and cached)."""
    out: list[dict] = []
    last: dict[str, float] = {}
    for iri in iris:
        try:
            hit = cache.get(iri)
        except ValueError:
            hit = None
        if hit is None:
            host = _host(iri)
            wait = PAUSE - (time.monotonic() - last[host]) if host in last else 0
            if wait > 0:
                sleep(wait)
            hit = probe(iri, session)
            last[host] = time.monotonic()
            cache.put(iri, hit)
        out.append(hit)
    return out


def is_http(iri: str) -> bool:
    """Whether ``iri`` is an http or https IRI."""
    return urlsplit(iri).scheme.lower() in ("http", "https")


def _clean(col: pd.Series) -> list[str]:
    return sorted({s for s in col.dropna().astype(str).str.strip() if s})


def population_iris(paths: CorpusPaths) -> list[str]:
    """Distinct non-empty http(s) ontology IRIs of the analysed population, sorted."""
    from ontometer_corpus.ontology_metrics import load_ontology_metrics, structural_population

    col = structural_population(load_ontology_metrics(paths))["ontology_iri"]
    return [i for i in _clean(col) if is_http(i)]


# ---------------------------------------------------------------- commands
@click.group()
def main() -> None:
    """Check whether ontology IRIs resolve, dated."""


@main.command()
@click.option("--dir", "directory", type=click.Path(path_type=Path), required=True)
@corpus_paths
def crawl(directory: Path, paths: CorpusPaths) -> None:
    """Request every distinct ontology IRI once; answers are cached, bodies are not kept."""
    iris = population_iris(paths)
    session = requests.Session()
    session.max_redirects = MAX_REDIRECTS
    click.echo(f"  {len(iris):,} distinct IRIs")
    results = crawl_iris(iris, Cache(directory, "iris"), session)
    click.echo(pd.Series([classify(r) for r in results]).value_counts().to_string())


@main.command()
@click.option("--dir", "directory", type=click.Path(path_type=Path), required=True)
def analyse(directory: Path) -> None:
    """Write ``iri_resolution.parquet``: one row per cached IRI."""
    cache = Cache(directory, "iris")
    rows = [json.loads(p.read_text()) for p in sorted(cache.dir.glob("*.json"))]
    frame = resolution_table(rows)
    write_resolution_table(frame, directory / "iri_resolution.parquet")
    click.echo(f"  {len(frame):,} IRIs\n{frame['category'].value_counts().to_string()}")


# ---------------------------------------------------------------- figure and statistics
def _crawl(c: Corpus) -> pd.DataFrame:
    if c.iris_dir is None:
        raise click.UsageError("the IRI figure needs the crawl directory (iris_dir)")
    return pd.read_parquet(Path(c.iris_dir) / "iri_resolution.parquet")


def _table(c: Corpus) -> pd.DataFrame:
    """Crawl rows joined to the home registry of each analysed ontology."""
    onts = c.p4[["home_registry", "ontology_iri"]].copy()
    onts["iri"] = onts["ontology_iri"].astype("string").str.strip()
    out = onts.dropna(subset=["iri"]).merge(_crawl(c), on="iri", how="inner")
    return out.rename(columns={"home_registry": "registry"})


def fig_iri_resolution(c: Corpus) -> plt.Figure:
    """Per registry: what the ontology IRI resolves to, as shares of the ontologies checked."""
    import matplotlib.pyplot as plt

    from ontometer_corpus.paper.figstyle import (
        BRAND_BLUE,
        FULL,
        NEUTRAL,
        NEUTRAL_LIGHT,
        STATUS_CRITICAL,
        STATUS_SERIOUS,
        STATUS_WARNING,
        TEXT_MUTED,
    )

    frame = _table(c)
    sizes = frame["registry"].value_counts()
    order = sizes[sizes >= MIN_REGISTRY].index.tolist()
    shares = (
        pd.crosstab(frame["registry"], frame["category"], normalize="index").reindex(
            index=order, columns=list(CATEGORIES), fill_value=0
        )
        * 100
    )
    colors = {
        "rdf": BRAND_BLUE,
        "html": "#7f9cc4",
        "other content": NEUTRAL,
        "client error": STATUS_CRITICAL,
        "rate limited": STATUS_WARNING,
        "server error": STATUS_SERIOUS,
        "timeout": NEUTRAL_LIGHT,
        "tls error": "#8c6bb1",
        "connection error": TEXT_MUTED,
        "redirect loop": "#b8860b",
    }
    fig, ax = plt.subplots(figsize=(FULL, 0.25 * max(len(order), 1) + 1.0))
    left = pd.Series(0.0, index=order)
    for cat in CATEGORIES:
        if shares[cat].sum() == 0:
            continue
        ax.barh(
            range(len(order)),
            shares[cat].values,
            left=left.values,
            color=colors[cat],
            height=0.7,
            label=cat,
        )
        left += shares[cat]
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels(order)
    ax.set_ylim(len(order) - 0.5, -0.5)
    ax.set_xlim(0, 100)
    ax.set_xlabel("% of ontologies", color=TEXT_MUTED)
    ax.tick_params(axis="y", length=0)
    ax.legend(ncol=3, fontsize=6, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.25))
    fig.tight_layout(pad=0.2)
    return fig


def iri_stats(c: Corpus) -> None:
    """Fill ``c.stats`` with the ``iri*`` macros.

    ``iridatefirst`` and ``iridatelast`` are the first and last crawl dates; ``iridate`` is
    the date when they agree, else the range. ``iriexpected`` counts the distinct http(s)
    ontology IRIs of the population; a warning is printed when the crawl lacks some of them.
    """
    from ontometer_corpus.paper.figstyle import fmt_int, fmt_pct

    frame = _table(c)
    crawl = _crawl(c)
    s = c.stats
    dates = crawl["date"].dropna().astype(str).str[:10]
    first, last = (dates.min(), dates.max()) if len(dates) else ("n/a", "n/a")
    s["iridatefirst"], s["iridatelast"] = first, last
    s["iridate"] = first if first == last else f"{first} to {last}"
    expected = [i for i in _clean(c.p4["ontology_iri"]) if is_http(i)]
    s["iriexpected"] = fmt_int(len(expected))
    missing = set(expected) - set(crawl["iri"].astype(str))
    if missing:
        click.echo(
            f"  warning: the crawl lacks {len(missing):,} of {len(expected):,} ontology IRIs",
            err=True,
        )
    s["irin"] = fmt_int(len(frame))
    s["irirdf"] = fmt_pct((frame["category"] == "rdf").mean() * 100)
    s["irihtml"] = fmt_pct((frame["category"] == "html").mean() * 100)
    s["iriother"] = fmt_pct((frame["category"] == "other content").mean() * 100)
    s["iritimeout"] = fmt_pct((frame["category"] == "timeout").mean() * 100)
    s["irirate"] = fmt_pct((frame["category"] == "rate limited").mean() * 100)
    failed = frame["category"].isin(FAILED)
    s["irifailed"] = fmt_pct(failed.mean() * 100)
    s["iriredirected"] = fmt_pct((frame["n_redirects"] > 0).mean() * 100)
    sizes = frame["registry"].value_counts()
    big = sizes[sizes >= MIN_REGISTRY].index
    share = (
        frame[frame["registry"].isin(big)]
        .assign(rdf=lambda f: f["category"] == "rdf")
        .groupby("registry")["rdf"]
        .mean()
    )
    s["irinonhttp"] = fmt_int(
        sum(not is_http(i) for i in c.p4["ontology_iri"].dropna().astype(str).str.strip() if i)
    )
    for key in ("irirdfmin", "irirdfminregistry", "irirdfmax", "irirdfmaxregistry"):
        s[key] = "n/a"
    if len(share):
        s["irirdfmin"] = fmt_pct(share.min() * 100)
        s["irirdfminregistry"] = str(share.idxmin())
        s["irirdfmax"] = fmt_pct(share.max() * 100)
        s["irirdfmaxregistry"] = str(share.idxmax())


if __name__ == "__main__":
    main()
