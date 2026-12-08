"""Upkeep of published ontologies by registry: licences, persistent IRIs, versions, tool defaults.

Every figure here is a share of the analysed ontologies (``Corpus.p4``, latest versions),
per registry with at least ``MIN_REGISTRY`` ontologies where registries are compared.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import matplotlib.pyplot as plt
import pandas as pd

from ontometer_corpus.paper.figstyle import (
    BRAND_BLUE,
    FULL,
    NEUTRAL_LIGHT,
    TEXT_MUTED,
    fmt_int,
    fmt_pct,
    panel,
    reference_line,
)

if TYPE_CHECKING:
    from ontometer_corpus.paper.figures import Corpus

MIN_REGISTRY = 20
LICENCE_FAMILIES = ("CC0", "CC BY", "CC BY-SA", "CC BY-NC", "Apache", "MIT", "GPL", "other", "none")

_TOOL_DEFAULT_HOSTS = {
    "www.semanticweb.org",
    "www.owl-ontologies.com",
    "example.org",
    "www.example.org",
    "example.com",
}
_PERSISTENT_HOSTS = {"w3id.org", "doi.org", "dx.doi.org", "identifiers.org"}
_MIT = re.compile(r"\bmit\b")


def _declaration_family(text: str) -> str | None:
    text = text.lower()
    if "publicdomain/zero" in text or "cc0" in text:
        return "CC0"
    if "by-nc" in text or "noncommercial" in text:
        return "CC BY-NC"
    if "by-sa" in text:
        return "CC BY-SA"
    if any(k in text for k in ("creativecommons.org/licenses/by", "cc-by", "cc by")):
        return "CC BY"
    if "apache" in text:
        return "Apache"
    if _MIT.search(text):
        return "MIT"
    if "gpl" in text or "gnu general public" in text:
        return "GPL"
    return None


def licence_family(declarations: list[str]) -> str:
    """Family of the first recognised declaration; ``other`` if text but none recognised."""
    for declaration in declarations:
        family = _declaration_family(declaration)
        if family:
            return family
    return "other" if any(d.strip() for d in declarations) else "none"


def registry_licences(metadata_json: str | None) -> list[str]:
    """Licence values (``hasLicense``, ``license``; string, list, or object with ``@id``/``url``/``label``) of registry metadata."""
    if not metadata_json:
        return []
    try:
        meta = json.loads(metadata_json)
    except (TypeError, ValueError):
        return []
    if not isinstance(meta, dict):
        return []
    out: list[str] = []
    for key in ("hasLicense", "license"):
        value = meta.get(key)
        items = value if isinstance(value, list) else [value]
        for item in items:
            parts = (
                [item.get(k) for k in ("@id", "url", "label")] if isinstance(item, dict) else [item]
            )
            out.extend(p for p in parts if isinstance(p, str) and p.strip())
    return out


def _host(iri: str | None) -> str:
    if not iri or not iri.strip():
        return ""
    try:
        return (urlsplit(iri.strip()).hostname or "").lower()
    except ValueError:
        return ""


def iri_class(iri: str | None) -> str:
    """One of ``persistent`` (purl, w3id, doi, identifiers), ``github``, ``own domain``, ``none``."""
    if not iri or not iri.strip():
        return "none"
    host = _host(iri)
    if host.startswith("purl.") or host in _PERSISTENT_HOSTS:
        return "persistent"
    if host in ("github.com", "raw.githubusercontent.com") or host.endswith(".github.io"):
        return "github"
    return "own domain"


def is_tool_default(iri: str | None) -> bool:
    """Whether the IRI sits on a host that editors and examples generate by default."""
    return _host(iri) in _TOOL_DEFAULT_HOSTS


def _shares(frame: pd.DataFrame, column: str) -> pd.Series:
    sizes = frame["registry"].value_counts()
    big = sizes[sizes >= MIN_REGISTRY].index
    sub = frame[frame["registry"].isin(big)]
    return sub[column].astype(float).groupby(sub["registry"]).mean()


def per_registry_extremes(
    frame: pd.DataFrame, column: str
) -> tuple[tuple[str, float], tuple[str, float]]:
    """(registry, share) at the minimum and the maximum over registries with enough rows."""
    shares = _shares(frame, column)
    return (
        (str(shares.idxmin()), float(shares.min())),
        (str(shares.idxmax()), float(shares.max())),
    )


def _declarations(raw: str | None) -> list[str]:
    try:
        value = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    return [v for v in value if isinstance(v, str) and v.strip()] if isinstance(value, list) else []


def upkeep_frame(c: Corpus) -> pd.DataFrame:
    """Per analysed ontology (indexed like ``c.p4``): licences, IRI class, versioning, reuse."""
    rows = c._sql(
        "SELECT file_hash, licence, source_registry_metadata, ontology_version_iri, "
        "ontology_version_info FROM corpus_registry WHERE is_latest_version = 1"
    ).drop_duplicates("file_hash")
    p4 = c.p4
    joined = (
        p4[["file_hash", "home_registry", "ontology_iri"]]
        .reset_index()
        .merge(rows, on="file_hash", how="left")
        .set_index(p4.index.name or "index")
    )
    joined.index.name = p4.index.name
    out = pd.DataFrame(index=p4.index)
    out["registry"] = joined["home_registry"]
    file_lic = joined["licence"].map(_declarations)
    reg_lic = joined["source_registry_metadata"].map(registry_licences)
    out["lic_file"] = file_lic.map(lambda d: licence_family(d))
    out["lic_registry"] = reg_lic.map(lambda d: licence_family(d))
    out["lic_any"] = (out["lic_file"] != "none") | (out["lic_registry"] != "none")
    out["iri_class"] = joined["ontology_iri"].map(iri_class)
    out["versioned"] = (
        joined["ontology_version_iri"].notna() | joined["ontology_version_info"].notna()
    )
    out["tool_default"] = joined["ontology_iri"].map(is_tool_default)
    degree = dict(c.corpus_links.in_degree())
    out["reused"] = pd.Series(out.index, index=out.index).map(lambda n: degree.get(n, 0) > 0)
    return out


def fig_upkeep(c: Corpus) -> plt.Figure:
    """Per registry: licence in the file, licence anywhere, persistent IRI, version metadata."""
    frame = upkeep_frame(c).copy()
    frame["lic_file_b"] = frame["lic_file"] != "none"
    frame["persistent"] = frame["iri_class"] == "persistent"
    panels = [
        ("lic_file_b", "file licence"),
        ("lic_any", "any licence"),
        ("persistent", "persistent IRI"),
        ("versioned", "versioned"),
    ]
    order = frame["registry"].value_counts().loc[lambda s: s >= MIN_REGISTRY].index.tolist()
    fig, axes = plt.subplots(1, 4, figsize=(FULL, 0.25 * len(order) + 0.8), sharey=True)
    for ax, (column, title), letter in zip(axes, panels, "abcd", strict=True):
        shares = _shares(frame, column).reindex(order) * 100
        ax.barh(range(len(order)), shares.values, color=BRAND_BLUE, height=0.7)
        ax.barh(
            range(len(order)),
            100 - shares.values,
            left=shares.values,
            color=NEUTRAL_LIGHT,
            height=0.7,
        )
        reference_line(ax, frame[column].mean() * 100)
        ax.set_xlim(0, 100)
        ax.set_xlabel("% of ontologies" if letter == "a" else "%", color=TEXT_MUTED)
        panel(ax, letter, title)
    axes[0].set_yticks(range(len(order)))
    axes[0].set_yticklabels(order)
    axes[0].set_ylim(len(order) - 0.5, -0.5)
    axes[0].tick_params(axis="y", length=0)
    fig.tight_layout(pad=0.2)
    return fig


def upkeep_stats(c: Corpus) -> None:
    """Fill ``c.stats`` with the upkeep numbers (``upkeep*`` macros)."""
    f = upkeep_frame(c)
    n = len(f)
    persistent = f["iri_class"] == "persistent"
    default = f["tool_default"]
    s = c.stats
    s["upkeepn"] = fmt_int(n)
    s["upkeeplicfile"] = fmt_pct((f["lic_file"] != "none").mean() * 100)
    s["upkeeplicregistry"] = fmt_pct((f["lic_registry"] != "none").mean() * 100)
    s["upkeeplicany"] = fmt_pct(f["lic_any"].mean() * 100)
    (lo_r, lo), (hi_r, hi) = per_registry_extremes(f, "lic_any")
    s["upkeeplicanymin"] = fmt_pct(lo * 100)
    s["upkeeplicanyminregistry"] = lo_r
    s["upkeeplicanymax"] = fmt_pct(hi * 100)
    s["upkeeplicanymaxregistry"] = hi_r
    s["upkeeppersistent"] = fmt_pct(persistent.mean() * 100)
    for key, registry in (("obo", "OBO"), ("lov", "LOV")):
        mine = persistent[f["registry"] == registry]
        s[f"upkeeppersistent{key}"] = fmt_pct(mine.mean() * 100)
    s["upkeepversioned"] = fmt_pct(f["versioned"].mean() * 100)
    s["upkeepdefaultn"] = fmt_int(default.sum())
    s["upkeepdefaultshare"] = fmt_pct(default.mean() * 100)
    s["upkeepdefaultreused"] = fmt_int((default & f["reused"]).sum())
    s["upkeepreusedall"] = fmt_pct(f["reused"].mean() * 100)
    sizes = f["registry"].value_counts()
    big = sizes[sizes >= MIN_REGISTRY].index
    higher = compared = 0
    for registry in big:
        sub = f[f["registry"] == registry]
        with_lic, without = sub[sub["lic_any"]], sub[~sub["lic_any"]]
        if len(with_lic) and len(without):
            compared += 1
            higher += with_lic["reused"].mean() > without["reused"].mean()
    s["upkeeplicreusedhigher"] = fmt_int(higher)
    s["upkeeplicregistries"] = fmt_int(compared)
    s["upkeepregistries"] = fmt_int(len(big))
