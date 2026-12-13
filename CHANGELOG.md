# Changelog

All notable changes to the `ontometer-corpus` package are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the package uses
[Semantic Versioning](https://semver.org/). Releases of the tables are tagged
`corpus-YYYY-MM[.N]` and are not listed here; each package release names the table format it
reads.

## [Unreleased]

### Changed

- Dedup Pass E counts only classes, properties and SKOS concepts: a file declaring individuals alone is no longer an ontology, and a copy declaring vocabulary is preferred over one that declares none.

### Added

- T, the term subsumption DAG, is a corpus table beside the other two networks:
  `ontometer-corpus entity-network` writes `term_dag_nodes.parquet` and `term_dag_edges.parquet`
  to the corpus directory, and `paper figures` reads the size of T from them instead of the
  store's cache.
- `paper iris`: check whether each IRI an ontology declares resolves, and in which format; the table keeps each redirect chain, and timeouts and rate limits are reported apart from failures.
- `paper outside`: review the vocabularies that no registry holds; the sheet records who drafted and who confirmed each verdict, and `sheet` keeps an existing sheet unless given `--force`.
- `paper ancillary`: archive the inputs a paper's numbers rest on (every GitHub table the figures read, the review sheet with `--outside`, comparator snapshots up to `--limit-mb`, default 30), with a manifest of sources and hashes.
- `paper figures` takes `--iris` and `--outside`, and draws and reports upkeep, reuse kinds (with a `hubkinds.tex` table), metric shapes (shares at 0 and 1) and position over the ontologies that own a class hierarchy, IRI resolution and outside vocabularies.

## [0.1.0]

Reads table format 1 (`corpus-2026-08.1` and later).

### Added

- First release of the package: the namespace rules and path resolution (base install), table
  loaders (`tables`), the derivation pipeline (`build`), object-store exchange (`store`), the
  abstractness validation step (`validation`) and the resource paper's analysis (`paper`).
- One command, `ontometer-corpus`, with a subcommand per derivation step, `rebuild` for the whole
  chain, `store` for the object store and `paper` for the paper's figures, tables and numbers.
- `data/release.toml` names a table release and its format; the table loaders refuse a corpus
  directory of another format, and `store tag` / `store publish` refuse a tag whose
  `release.toml` names another release.

### Removed

- The OQuaRE table (`oquare_metrics.parquet`) and the `oq_*` columns of `ontology_metrics.parquet`
  are no longer derived; the `corpus-2026-08` tables keep them.
