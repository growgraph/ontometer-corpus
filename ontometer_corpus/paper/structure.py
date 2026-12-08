"""Shape of the per-ontology structural metrics and of the position measures.

Each metric is described by its point masses (the structural bounds 0 and, for metrics
bounded in [0, 1], 1), the median above them and a dip test of unimodality on the
remaining values after jittering. Distributions are drawn by registry group. Nothing here relates position to structure.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import matplotlib.pyplot as plt
import numpy
import pandas as pd
from matplotlib.ticker import NullFormatter

from ontometer_corpus.paper.figstyle import (
    FULL,
    INK,
    TEXT_MUTED,
    fmt_dec,
    fmt_p,
    fmt_pct,
    panel,
    tint,
)

if TYPE_CHECKING:
    from ontometer_corpus.paper.figures import Corpus

#: ``(column in the metrics table, stat key, axis label, bounded in [0, 1])``.
STRUCTURE_METRICS: tuple[tuple[str, str, str, bool], ...] = (
    ("class_count", "classes", "classes", False),
    ("property_count", "properties", "properties", False),
    ("max_depth_long", "depth", "longest subclass chain", False),
    ("branching", "branching", "subclasses per parent", False),
    ("multiple_inheritance_rate", "multinh", "multiple inheritance", True),
    ("orphan_rate", "orphan", "orphan classes", True),
    ("restriction_density", "restriction", "restrictions per class", False),
    ("axiom_density_logical", "axioms", "logical axioms per entity", False),
    ("schema_density", "density", "schema density", True),
    ("coupling_ratio", "coupling", "coupling ratio", True),
    ("in_degree", "indeg", "reused by", False),
    ("out_degree", "outdeg", "reuses", False),
)
#: ``(column in the abstractness table, stat key, axis label, bounded in [0, 1])``.
POSITION_MEASURES: tuple[tuple[str, str, str, bool], ...] = (
    ("Ca", "ca", "afferent coupling", False),
    ("Ce", "ce", "efferent coupling", False),
    ("I", "instab", "instability", True),
    ("layer", "layer", "layer", False),
    ("upper_share", "upper", "upper share", True),
)
#: The dip test needs at least this many values after the structural point masses.
MIN_DIP = 50
#: Metrics drawn on a log axis (counts and degrees).
LOG_COLUMNS = {
    "class_count",
    "property_count",
    "max_depth_long",
    "branching",
    "restriction_density",
    "axiom_density_logical",
    "in_degree",
    "out_degree",
    "Ca",
    "Ce",
}
SEED = 0


def _structural_masses(x: numpy.ndarray, bounded: bool) -> list[tuple[float, float]]:
    """The structural bounds present in ``x`` as ``(value, share)``: 0, and 1 when ``bounded``."""
    bounds = (0.0, 1.0) if bounded else (0.0,)
    return [(v, float((x == v).mean())) for v in bounds if (x == v).any()]


def holm(p: list[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the input order."""
    order = numpy.argsort(p)
    adjusted = numpy.empty(len(p))
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(p) - rank) * p[i])
        adjusted[i] = min(running, 1.0)
    return adjusted.tolist()


def shape(values: pd.Series, bounded: bool = False, seed: int = SEED) -> dict[str, Any]:
    """Point masses, median above them and a dip test after jittering.

    A point mass is a structural bound only: exact 0, and exact 1 when the metric is
    ``bounded`` in [0, 1]; each is removed whatever its share and listed in
    ``point_masses`` as ``(value, share)``. Other ties stay and are jittered.
    ``zero_share`` and ``one_share`` are the shares of rows at 0 and 1; ``positive_median``
    is the median of what remains; ``dip_p`` is the dip-test p-value of the jittered
    remainder, ``nan`` below ``MIN_DIP``.
    """
    from diptest import diptest

    from ontometer_corpus.paper.stats import dequantise

    x = values.dropna().to_numpy(dtype=float)
    masses = _structural_masses(x, bounded)
    above = x[~numpy.isin(x, [v for v, _ in masses])]
    dip_p = numpy.nan
    if len(above) >= MIN_DIP:
        dip_p = float(diptest(dequantise(above, numpy.random.default_rng(seed)))[1])
    return {
        "n": len(x),
        "zero_share": float((x == 0).mean()),
        "one_share": float((x == 1).mean()),
        "point_masses": masses,
        "positive_median": float(numpy.median(above)) if len(above) else numpy.nan,
        "dip_p": dip_p,
    }


def _structure_frame(c: Corpus) -> pd.DataFrame:
    """Structural metrics of the analysed ontologies, with their home registry.

    The branching factor is undefined (NaN) where the ontology has no subclass chain, so
    its population is the one of the longest subclass chain.
    """
    frame = c.p4[
        ["home_registry", *[m[0] for m in STRUCTURE_METRICS if m[0] in c.p4.columns]]
    ].copy()
    if "branching" in frame.columns and "max_depth_long" in frame.columns:
        frame.loc[frame["max_depth_long"].isna(), "branching"] = numpy.nan
    return frame


def _position_frame(c: Corpus) -> pd.DataFrame:
    """Position measures of the analysed ontologies that own a class hierarchy, with their home registry.

    An ontology that owns no class, or has no subclass hierarchy, takes no position in G.
    """
    frame = pd.read_parquet(c.paths.ontology_abstractness_path)
    frame = frame[frame["node_id"].isin(c.p4.index)]
    frame = frame[(frame["hierarchy_nodes"] > 0) & (frame["n_home_classes"] > 0)].copy()
    frame["registry"] = frame["node_id"].map(c.home)
    return frame


def _distribution_figure(
    c: Corpus,
    frame: pd.DataFrame,
    registry: str,
    measures: tuple[tuple[str, str, str, bool], ...],
    ncols: int,
    height: float,
) -> plt.Figure:
    """One panel per measure: boxes by registry group over the values after the structural point masses."""
    from ontometer_corpus.paper.figures import OTHER, _registry_axis

    measures = tuple(m for m in measures if m[0] in frame.columns)
    groups = [*dict.fromkeys(c.group[r] for r in c.source_order)]
    group = frame[registry].map(lambda r: c.group.get(r, OTHER))
    nrows = -(-len(measures) // ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(FULL, height), sharey=True, squeeze=False)
    rng = numpy.random.default_rng(SEED)
    for i, (ax, (col, _key, label, bounded)) in enumerate(zip(axes.flat, measures, strict=False)):
        log = col in LOG_COLUMNS
        values = frame[col].dropna()
        info = shape(values, bounded)
        masked = [v for v, _ in info["point_masses"]]
        masses = [f"{share:.0%} at {v:g}" for v, share in info["point_masses"]]
        if len(masses) > 3:
            masses = [*masses[:2], f"{len(masses) - 2} more masses"]
        data = []
        for g in groups:
            v = values[group.loc[values.index] == g].to_numpy(dtype=float)
            if masked:
                v = v[~numpy.isin(v, masked)]
            data.append(v[v > 0] if log else v)
        for yi, (g, v) in enumerate(zip(groups, data, strict=True)):
            ax.scatter(
                v,
                yi + rng.uniform(-0.28, 0.28, len(v)),
                s=0.6,
                color=c.group_color[g],
                alpha=0.25,
                linewidths=0,
                rasterized=True,
                zorder=1,
            )
        bp = ax.boxplot(
            [v if len(v) else [numpy.nan] for v in data],
            positions=range(len(groups)),
            orientation="horizontal",
            patch_artist=True,
            widths=0.5,
            showfliers=False,
            medianprops=dict(color=INK, linewidth=1.0),
            whiskerprops=dict(color=TEXT_MUTED, linewidth=0.5),
            capprops=dict(linewidth=0),
            zorder=2,
        )
        for patch, g in zip(bp["boxes"], groups, strict=True):
            patch.set(facecolor=tint(c.group_color[g], 0.45), edgecolor=c.group_color[g])
            patch.set_linewidth(0.6)
        if log:
            ax.set_xscale("log")
            ax.xaxis.set_minor_formatter(NullFormatter())
        panel(ax, "abcdefghijkl"[i], label)
        ax.set_xlabel(", ".join(masses), fontsize=6, color=TEXT_MUTED)
        ax.tick_params(axis="y", length=0)
        if i % ncols:
            ax.spines["left"].set_visible(False)
    for ax in list(axes.flat)[len(measures) :]:
        ax.set_visible(False)
    for row in axes:
        _registry_axis(row[0], groups)
    fig.tight_layout(w_pad=0.4, h_pad=0.6)
    return fig


def fig_structure(c: Corpus) -> plt.Figure:
    """Structural metrics by registry group, after removing the structural point masses; their shares are printed."""
    frame = _structure_frame(c)
    return _distribution_figure(c, frame, "home_registry", STRUCTURE_METRICS, 3, 5.6)


def fig_position(c: Corpus) -> plt.Figure:
    """The position measures by registry group, after removing the structural point masses; their shares are printed."""
    frame = _position_frame(c)
    return _distribution_figure(c, frame, "registry", POSITION_MEASURES, 3, 3.3)


def structure_stats(c: Corpus) -> None:
    """Fill ``c.stats`` with ``shape<key>zero|one|median|dip|dipraw`` (dip Holm-adjusted), ``shapetestn``, ``shapebimodaln``.

    ``shape<key>one`` is the share at exactly 1 for a measure bounded in [0, 1], and a dash otherwise.
    """
    structure = _structure_frame(c)
    position = _position_frame(c)
    columns = [
        *((m, structure) for m in STRUCTURE_METRICS if m[0] in structure.columns),
        *((m, position) for m in POSITION_MEASURES),
    ]
    infos = [shape(frame[col], bounded) for (col, _key, _label, bounded), frame in columns]
    tested = [i for i, info in enumerate(infos) if not numpy.isnan(info["dip_p"])]
    adjusted = dict(zip(tested, holm([infos[i]["dip_p"] for i in tested]), strict=True))
    s = c.stats
    for i, ((_col, key, _label, bounded), _frame) in enumerate(columns):
        info = infos[i]
        s[f"shape{key}zero"] = fmt_pct(info["zero_share"] * 100)
        s[f"shape{key}one"] = fmt_pct(info["one_share"] * 100) if bounded else "--"
        s[f"shape{key}median"] = fmt_dec(info["positive_median"])
        s[f"shape{key}dipraw"] = fmt_p(info["dip_p"]) if i in adjusted else "n/a"
        s[f"shape{key}dip"] = fmt_p(adjusted[i]) if i in adjusted else "n/a"
    s["shapetestn"] = str(len(tested))
    s["shapebimodaln"] = str(sum(p < 0.05 for p in adjusted.values()))
