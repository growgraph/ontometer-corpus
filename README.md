# ontometer-corpus <img src="docs/assets/logo.png" alt="ontometer-corpus logo" height="32" width="32"/>

A corpus of public ontologies, processed into tables: what each ontology is, how ontologies
depend on one another, and how abstract and how reused they are. The ontologies were collected
from public registries (the OntoPortal instances BioPortal, AgroPortal, BiodivPortal, MatPortal,
TechnoPortal and OntoPortal-Astro, plus OBO Foundry, Ontohub, Open Knowledge Graphs and LOV),
then parsed and deduplicated across registries and versions.

The tables are derived by the Python package in this repository, `ontometer-corpus`, which also
holds the analysis behind the paper that describes the corpus. You do not need the package to
*read* the data: every table is Parquet, SQLite, JSON Lines or TSV, and the network recipes below
need only `pandas` and `networkx`. The package adds ready-made loaders, the pipeline that
rebuilds the tables, and the commands that regenerate the paper's figures and numbers
([documentation](https://growgraph.github.io/ontometer-corpus/)).

The raw ontology files are **not** in this repository (see [The raw files](#the-raw-files)).

## Contents

- [Quick start: the ontology network in memory](#quick-start-the-ontology-network-in-memory)
- [What is in `data/`](#what-is-in-data)
- [How the tables join](#how-the-tables-join)
- [The dependency network](#the-dependency-network)
- [The specialisation network, and G(t)](#the-specialisation-network-and-gt)
- [The term subsumption DAG, T](#the-term-subsumption-dag-t)
- [The registry database, `corpus.db`](#the-registry-database-corpusdb)
- [The raw files](#the-raw-files)
- [The package](#the-package)
- [Versions, citing, licence](#versions-citing-licence)

<!-- --8<-- [start:tables] -->
## Quick start: the ontology network in memory

```bash
git clone https://github.com/growgraph/ontometer-corpus
pip install pandas pyarrow networkx
```

```python
import json

import networkx as nx
import pandas as pd

nodes = pd.read_parquet("ontometer-corpus/data/network_nodes.parquet")
edges = pd.read_parquet("ontometer-corpus/data/network_edges.parquet")

G = nx.MultiDiGraph()
for row in nodes.to_dict("records"):
    for key in ("own_namespaces", "referenced_namespaces", "imports"):
        row[key] = json.loads(row[key]) if row[key] else []
    G.add_node(row.pop("node_id"), **row)
for row in edges.to_dict("records"):
    for key in ("reference_iris", "reference_kinds", "resolutions"):
        row[key] = json.loads(row[key]) if row[key] else []
    G.add_edge(row.pop("source"), row.pop("target"), key=row["edge_type"], **row)

corpus = [n for n, d in G.nodes(data=True) if not d["is_external"]]
G.number_of_nodes(), G.number_of_edges(), len(corpus)
```

`G` is the **dependency network**: one node per ontology in the corpus plus one per external
target it references, and directed edges `ontology → what it depends on`, keyed by
`edge_type` (`import` or `usage`). Each (source, target, edge type) occurs once, so the key is
unique. The whole graph fits comfortably in memory. With the package installed
(`pip install "ontometer-corpus[tables]"`), the same graph is one call:

```python
from ontometer_corpus.network.construction import load_network

G = load_network("ontometer-corpus/data")  # networkx.MultiDiGraph
```

## What is in `data/`

| File | One row per | What it holds |
|---|---|---|
| `manifest.jsonl` | fetch attempt | The capture record: registry, `source_id`, `canonical_url`, retrieval date, `status` (`ok`/`fail`), `error`, the `file_hash` and store path of what was downloaded, and the registry's own metadata entry (projected to a field allowlist, contact details removed). The primary record: everything else is derived from it and the raw files |
| `corpus.db` | registry entry | SQLite. `corpus_registry`: every fetched file with its parse result, ontology identity (IRI, version IRI), counts, namespaces, imports, licence, and the dedup outcome. `fetch_attempts`: every attempt, successes and failures. See [below](#the-registry-database-corpusdb) |
| `objects.tsv` | raw file | `file_hash`, `size`, `path` of every raw file the corpus references, to check an object store against |
| `network_nodes.parquet` | network node | Dependency-network nodes: corpus ontologies (counts, namespaces, imports, registry) and external targets (`external_iri`, `external_kind`) |
| `network_edges.parquet` | (source, target, edge type) | Dependency-network edges: `import` (`owl:imports`) or `usage` (terms used from a namespace the target owns), with the evidence behind each |
| `namespace_usage.parquet` | (file, namespace) | Distinct terms a file uses from a namespace, by how: logically, as annotation, or only declared |
| `term_coupling.parquet` | file | How many of a file's terms are external, over all terms, domain terms and logically used terms; counts of logical statements and restrictions |
| `structural_metrics.parquet` | file | Shape of the class hierarchy: roots, depth (mean, max, histogram), branching, multiple inheritance, orphans, cycles |
| `ontology_metrics.parquet` | ontology | One wide table joining the above: counts, hierarchy shape, coupling and position in the reuse network (degrees, PageRank, betweenness, IDF-weighted reuse). Indexed by network `node` |
| `ontology_abstractness.parquet` | ontology (release family) | Term-based abstractness: `A_local`, `A_global`, `A_class`; dependency metrics `Ca`, `Ce`, `I`, `D`; `layer`, reuse `community`; population flags `subject`, `kb_like`, `flat`. Index `onto` (0..n-1) |
| `term_dag_nodes.parquet` | term | Terms of **T**, the corpus-wide term subsumption DAG: integer `term` id, `iri`, and `home`, the `onto` that owns the term's namespace (-1 when no corpus ontology does) |
| `term_dag_edges.parquet` | (onto, child, parent) | Asserted `subClassOf` edges of T between `term` ids, one row per ontology `onto` asserting it, with its authority `kind` (0 own-internal, 1 own-foreign, 2 bridge, 3 copy). The distinct (child, parent) pairs are T |
| `ontology_specialisations.parquet` | (child, parent) ontology pair | The **specialisation network**: the child asserts one of its classes under a class of the parent; `n_terms` such assertions; `panel_first`, the first release that asserts it where known |
| `concept_redeclarations.parquet` | normalised class label | Labels declared as an own class in at least three home ontologies: `n_homes`, `n_terms`, and `cover`, the largest share of those declarations one common ancestor unites (copied edges left out), with that `best_common_ancestor` and `example_iris`. Matching is lexical |
| `abstractness_panel.parquet` | release | Abstractness per release, for families with several dated releases, and how the hierarchy changed from the previous release |
| `ontology_dates.parquet` | release family | First-evidence birth date: from the registry, the web archive or Wikidata (`birth_source`), and `as_of`, the capture date |
| `abstractness_growth.parquet` | ontology | Birth, first specialisation and dependency counts under two dating rules (`*_bounded`, `*_first_evidence`) |
| `dating_cache.jsonl` | lookup | Cached web-archive and Wikidata answers behind `ontology_dates`, so dating reruns offline |
| `redistribution.yaml` | — | Which declared licences allow the raw files to be republished |
| `dedup_review.csv` | pair of copies | Verdicts (`same`, `part` for a module or variant, `distinct`) on the merges deduplication made that the registries' names do not confirm, and on pairs it kept apart that share an acronym, title or ontology IRI. Drafted by an LLM; `ontometer-corpus paper dedup-audit` scores deduplication against them |
| `dedup_review_llm.csv` | pair of copies | The LLM's verdicts as first drafted, kept for comparison with the authors'; currently the same as `dedup_review.csv` |
| `dedup_review_blind.csv` | pair of copies | The authors' own verdicts on the same pairs, made without seeing the LLM's, with the evidence they were shown. Each pair was judged by one author |
| `zenodo.yaml` | — | Metadata for the archived release of the raw files |

Definitions of the abstractness and dependency measures:
[Abstractness](https://growgraph.github.io/ontometer-corpus/abstractness/). Dates:
[Dates](https://growgraph.github.io/ontometer-corpus/dates/). Node and edge model:
[Network](https://growgraph.github.io/ontometer-corpus/network/).

## How the tables join

Different tables count different things, so they carry different keys:

| Key | Meaning | Found in |
|---|---|---|
| `file_hash` | SHA-256 of the raw file bytes; the identity of a downloaded file | everywhere: `manifest.jsonl`, `corpus.db`, `objects.tsv`, network nodes, every per-file table |
| `content_hash` | SHA-256 of the sorted class and property IRIs; equal for two serialisations of the same ontology | `corpus.db`, network nodes, `term_coupling`, `ontology_abstractness`, `abstractness_panel` |
| `source_id` | The registry's identifier of one submission, `<registry>:<acronym>::<submission>` | `manifest.jsonl`, `corpus.db`, `ontology_abstractness`, `abstractness_panel` |
| family | `source_id` before the last `::` (`bp:PTO::355` → `bp:PTO`): all releases of one ontology | `family` columns of the abstractness, dates and growth tables |
| `node_id` | Dependency-network node: the ontology IRI, `row:<id>` for a file without a usable IRI, `external:<iri>` for an external target | network tables, `ontology_metrics` (as `node`), `ontology_abstractness` (as `node_id`) |
| `onto` | Position 0..n-1 in `ontology_abstractness`; `child`/`parent` in `ontology_specialisations` refer to it | abstractness and growth tables, `term_dag_edges`, `home` in `term_dag_nodes` |
| `term` | Integer id of a term in T; `child`/`parent` in `term_dag_edges` refer to it | `term_dag_nodes`, `term_dag_edges` |

**Which rows are "the corpus".** `corpus.db` holds every file fetched. The analysis population
is the rows with `is_latest_version = 1 AND parse_status = 'ok'`: one latest, parsed,
non-duplicate file per ontology, with copies of the same ontology in several registries counted
once. These are the corpus nodes of the dependency network and the rows of the per-file
tables. The abstractness and growth tables further leave out SKOS-dominated sources
(`kind` `thesaurus` or `mostly_skos`), which have no class hierarchy to measure.

`registry` and `home_registry` are the registry an ontology *belongs to* (OBO for an OBO PURL,
otherwise the first registry that holds a copy); `source_registry` is only where the kept copy
was downloaded from.

## The dependency network

Built in the [quick start](#quick-start-the-ontology-network-in-memory).

**Nodes.** Corpus ontologies have `is_external = False`, the counts `triple_count`,
`class_count`, `property_count`, `individual_count`, the JSON lists `own_namespaces`,
`referenced_namespaces`, `imports`, and `file_hash` / `content_hash` to join on. External nodes
(`is_external = True`) are targets that resolve to no corpus ontology; `external_kind` says what
they are where that is clear (`language` for RDF, RDFS, OWL, XSD and the like).

**Edges.** `import` edges come from `owl:imports`; `resolution` records how the target was
matched. `usage` edges mean the source uses terms from a namespace the target owns, whether or
not it imports it. A usage edge carries `reference_kind` (`domain_vocabulary`, `language`,
`metadata_or_identifier`, `malformed_or_local`) and term counts by how the terms are used:
`n_logical_terms` (in axioms: subclass, domain and range, restrictions, typing),
`n_annotation_terms`, `n_declared_terms` (null where a file was too large to re-read).
`reference_iris` lists the raw IRIs or namespaces behind the edge.

Common views:

```python
# Undeclared reuse: an ontology uses another's terms without importing it.
undeclared = [
    (u, v) for u, v, k in G.edges(keys=True)
    if k == "usage" and not G.has_edge(u, v, key="import")
]

# Logical reuse: imports, plus usage of domain vocabulary inside axioms
# (drops metadata-only reuse such as dcterms:creator on the header).
logical = nx.DiGraph()
for u, v, k, d in G.edges(keys=True, data=True):
    if k == "import" or (
        d.get("reference_kind") == "domain_vocabulary" and (d.get("n_logical_terms") or 0) > 0
    ):
        logical.add_edge(u, v)

# Most reused corpus ontologies.
sorted(logical.subgraph(corpus).in_degree, key=lambda x: -x[1])[:10]
```

Attach any per-file table through `file_hash`:

```python
metrics = pd.read_parquet("ontometer-corpus/data/structural_metrics.parquet").set_index("file_hash")
for n in corpus:
    fh = G.nodes[n]["file_hash"]
    if fh in metrics.index:
        G.nodes[n]["max_depth"] = metrics.at[fh, "max_depth_long"]
```

or read `ontology_metrics.parquet`, which already joins them per node.

**The networks of the paper.** The recipes above keep all 2,084 ontologies. The paper, and the
network metrics in `ontology_metrics.parquet`, leave out the 125 SKOS-dominated sources, so their
networks are smaller. `load_views` builds them, with every edge weighted by how rare its target is
(`idf_weight`):

```python
from ontometer_corpus.ontology_metrics import load_views
from ontometer_corpus.paths import CorpusPaths

views = load_views(CorpusPaths.resolve("ontometer-corpus/data"))
views.g_all   # N, the full network: 12,186 nodes, 37,829 edges
views.g       # N_L, the logical-reuse view: 4,443 nodes, 11,068 edges
```

## The specialisation network, and G(t)

A second, finer network: ontology A → ontology B when A places one of its own classes under a
class that B owns. It is built from term-level hierarchies, so it says *who builds on whom*,
where the dependency network says *who uses whom*. It may contain cycles (two ontologies
specialising each other's classes).

```python
onto = pd.read_parquet("ontometer-corpus/data/ontology_abstractness.parquet")
spec = pd.read_parquet("ontometer-corpus/data/ontology_specialisations.parquet")

S = nx.DiGraph()
S.add_nodes_from(onto.set_index("onto")[["family", "registry", "A_local"]].to_dict("index").items())
S.add_weighted_edges_from(spec[["child", "parent", "n_terms"]].itertuples(index=False), weight="n_terms")
```

Nodes are `onto` indices (join `family`, `node_id` or `source_id` from `onto` for names).

**Over time.** With `ontology_dates.parquet`, these two tables are enough to rebuild G(t), the
specialisation network as it stood at any date, without the raw files. Each ontology is placed
at its first-evidence birth and each pair at its first observed assertion (or, when that is
unknown, the child's birth, and never before the parent's). The package does the placing:

```python
import numpy as np
import pandas as pd
from ontometer_corpus.growth_network import load_tracked
from ontometer_corpus.paths import CorpusPaths

net = load_tracked(CorpusPaths.resolve("ontometer-corpus/data"))
t = (pd.Timestamp("2015-01-01") - pd.Timestamp("1970-01-01")).days   # times are days since 1970

parent = net.dep.parent.to_numpy()
arrival = np.maximum(net.eps, net.b_bnd[parent])
alive = net.b_bnd <= t                       # ontologies that existed at t (undated: NaN, never)
G_t = nx.DiGraph()
G_t.add_nodes_from(np.flatnonzero(alive))
G_t.add_edges_from(net.dep.loc[arrival <= t, ["child", "parent"]].itertuples(index=False))
```

Dated coverage is incomplete and uneven across registries (an undated ontology has a `NaN`
birth); report it alongside any result over time. The interactive version is the
[abstractness race](https://growgraph.github.io/ontometer-corpus/growth/).

## The term subsumption DAG, T

The finest of the three networks: term A → term B when some corpus ontology asserts
`A subClassOf B`. It keeps the edges an ontology is entitled to assert (about its own terms, or
placing another's term under its own) and leaves out copies of other ontologies' hierarchies,
except for terms no corpus ontology owns, where the copies are the only evidence. The
specialisation network above is T read at the level of ontologies: each own-foreign edge
(`kind` 1) whose parent has a home counts once in `n_terms` of the pair (`onto`, the parent's
`home`).

```python
nodes = pd.read_parquet("ontometer-corpus/data/term_dag_nodes.parquet")
edges = pd.read_parquet("ontometer-corpus/data/term_dag_edges.parquet")

pairs = edges[["child", "parent"]].drop_duplicates()       # T's edges
T = nx.DiGraph()
T.add_edges_from(pairs.itertuples(index=False))
iri = nodes.set_index("term")["iri"]                        # term id -> IRI
```

T has millions of nodes: a `networkx` graph of all of it needs several GB of memory, so for
closures over the whole DAG work on the integer arrays (`scipy.sparse` or the routines in
`ontometer_corpus.metrics.abstractness`).

## The registry database, `corpus.db`

Open it read-only with any SQLite client:

```python
import sqlite3

con = sqlite3.connect("file:ontometer-corpus/data/corpus.db?mode=ro", uri=True)
latest = pd.read_sql_query(
    """SELECT source_id, home_registry, ontology_iri, file_hash, kind,
              triple_count, class_count, property_count, licence
       FROM corpus_registry
       WHERE is_latest_version = 1 AND parse_status = 'ok'""",
    con,
)
```

`corpus_registry`, one row per fetched file:

| Columns | Meaning |
|---|---|
| `source_id`, `source_registry`, `home_registry`, `canonical_url`, `retrieval_date`, `source_version`, `source_version_date` | where and when it was fetched |
| `source_registry_metadata` | the registry's entry (JSON, allowlisted fields) |
| `retrieved_file`, `file_hash` | the raw file in the object store |
| `parse_status`, `parse_error`, `parse_format` | `ok`, `fail` or `unsupported`, and the format that parsed |
| `ontology_iri`, `ontology_version_iri`, `ontology_version_info`, `iri_source`, `shared_iri` | identity declared inside the file; `shared_iri = 1` when distinct ontologies claim one IRI |
| `triple_count`, `class_count`, `property_count`, `individual_count`, `declared_individual_count`, `skos_concept_count`, `kind` | size; `kind` is `no_skos`, `mostly_owl`, `mostly_skos` or `thesaurus` |
| `imports`, `own_namespaces`, `referenced_namespaces`, `licence` | JSON lists |
| `content_hash`, `is_duplicate`, `canonical_entry_id`, `is_latest_version` | dedup: a duplicate points at the row that replaced it |

`fetch_attempts` lists every fetch, `ok` or `fail` with its `error`.

## The raw files

The ontology files themselves live in an **object store**, outside this repository: each file
named by the SHA-256 of its bytes, `objects/<first two hex>/<file_hash><ext>`, the path recorded
as `retrieved_file`. `objects.tsv` lists every file this corpus version refers to, so a store can
be checked against it.

- The files whose declared licence allows redistribution (`redistribution.yaml`) are to be
  published as the Hugging Face dataset `growgraph/ontometer-corpus`; that dataset is not
  public yet.
- The others are fetched again from their `canonical_url`, and kept only if the bytes still
  match `file_hash`.

`ontometer-corpus store` does both (`pull`, `fetch-withheld`, `verify`); see
[Object store](https://growgraph.github.io/ontometer-corpus/store/).

The tables here are enough to study the networks and metrics; the raw files are needed only to
recompute them or to go down to individual terms.
<!-- --8<-- [end:tables] -->

## The package

`ontometer-corpus` is on PyPI. The base install is small (the namespace rules and path
resolution); each part of the work is an extra:

| Install | For |
|---|---|
| `pip install ontometer-corpus` | the namespace rules (`ontometer_corpus.namespaces`) and path resolution |
| `pip install "ontometer-corpus[tables]"` | loading the tables and the networks |
| `pip install "ontometer-corpus[build]"` | rebuilding the tables from the raw files |
| `pip install "ontometer-corpus[store]"` | getting, checking and publishing the object store |
| `pip install "ontometer-corpus[validation]"` | the abstractness validation step |
| `pip install "ontometer-corpus[paper]"` | the figures, tables and numbers of the paper |

The package reads this directory as its *corpus directory*, passed as `--corpus` or
`ONTOMETER_CORPUS`, and the object store as `--store` or `ONTOMETER_STORE`:

```bash
export ONTOMETER_CORPUS=/path/to/ontometer-corpus/data
export ONTOMETER_STORE=/path/to/ontometer-store
ontometer-corpus --help                         # one subcommand per derivation step
ontometer-corpus rebuild --out /tmp/rebuild     # every derived table, from parse to G(t); never fetches
ontometer-corpus paper figures --out /tmp/fig   # the paper's figures and \stat numbers
```

| Python | Returns |
|---|---|
| `ontometer_corpus.network.construction.load_network(dir)` | the dependency network, `networkx.MultiDiGraph` |
| `ontometer_corpus.ontology_metrics.load_views(paths)` | the network as the metrics see it (full and logical-reuse views) |
| `ontometer_corpus.growth_network.load_tracked(paths)` | the specialisation network placed in time |
| `ontometer_corpus.paths.CorpusPaths.resolve(dir, store)` | `paths` for the calls above |

The pipeline stage by stage, what a rebuild does and does not reproduce, and how to regenerate
the paper: [documentation](https://growgraph.github.io/ontometer-corpus/).

**This is a snapshot.** Registries change, so a new crawl gives a different corpus, not this
one. That is why these tables are versioned rather than regenerated: `manifest.jsonl` records
exactly what was captured, and when.

## Versions, citing, licence

A corpus version is a commit of this repository; table releases are `corpus-YYYY-MM` tags (the month
of the crawl; `.N` marks a later derivation of the same crawl), named with their table format in
`data/release.toml`, and archived on Zenodo: [10.5281/zenodo.24404202](https://doi.org/10.5281/zenodo.24404202) resolves to the
latest release, and each release has its own DOI (`corpus-2026-08.2`:
[10.5281/zenodo.25065518](https://doi.org/10.5281/zenodo.25065518); `corpus-2026-08.1`:
[10.5281/zenodo.24573666](https://doi.org/10.5281/zenodo.24573666); `corpus-2026-08`:
[10.5281/zenodo.24404203](https://doi.org/10.5281/zenodo.24404203)). `corpus-2026-08.1` and
`corpus-2026-08.2` are the same crawl with revised deduplication. Name the
commit or tag when you report results, and the `ontometer-corpus` version that read it. Package
releases are tagged `vX.Y.Z` and listed in [CHANGELOG.md](CHANGELOG.md), with the table format each
reads; the loaders refuse tables of another format.

Authors: Alexander Belikov (GrowGraph) and David Bareham (CESDIP, CY Cergy Paris Université).

### Licence

The tables in `data/` are © 2025–2026 Alexander Belikov and David Bareham, released under the
[Creative Commons Attribution 4.0 International licence](data/LICENSE) (CC BY 4.0). You may share
and adapt them for any purpose if you credit the corpus: cite it as in
[CITATION.cff](CITATION.cff) and name the commit or tag you used.

**Registry metadata.** `manifest.jsonl` and `corpus.db` (`source_registry_metadata`) also carry
text the registries publish about each ontology: names, acronyms, descriptions, notes and
titles. That text keeps its registry's terms, so credit the registry when you reuse it:

| Registry | Terms for its metadata |
|---|---|
| OBO Foundry, OKG | CC0 (OKG's text comes from Wikidata; its `category` is OKG's own, Apache-2.0) |
| LOV | CC BY 4.0 |
| AgroPortal, TechnoPortal, OntoPortal-Astro | an open licence the portals call equivalent to CC BY |
| BioPortal | use allowed with credit to the original provider |
| BiodivPortal, MatPortal | no terms stated |
| Ontohub, LOD Cloud | only URLs are kept |

Links to each registry's terms and the citation it asks for are in
[`data/redistribution.yaml`](data/redistribution.yaml) under `registry_metadata`.

The ontology files the tables describe are not included here and keep their own licences (see
[The raw files](#the-raw-files)). The code in this repository (`ontometer_corpus/`, `test/`,
`docs/`) is released under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE).

### Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Contributions are accepted under the
[Growgraph Contributor License Agreement](CLA.md).
