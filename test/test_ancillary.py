"""The ancillary bundle: inputs copied with a manifest, comparators bounded by size."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ontometer_corpus.paper.ancillary import build_ancillary
from ontometer_corpus.paper.github_ontologies import PAPER_INPUTS


def _inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    iris = tmp_path / "iris"
    iris.mkdir()
    (iris / "iri_resolution.parquet").write_bytes(b"iri-bytes")
    github = tmp_path / "github"
    github.mkdir()
    (github / "github_ontologies.parquet").write_bytes(b"github-bytes")
    comparators = tmp_path / "comparators"
    (comparators / "raw").mkdir(parents=True)
    (comparators / "raw" / "lod-data.json").write_bytes(b"x" * 2048)
    (comparators / "manifest.json").write_text(json.dumps({"lod": {"date": "2026-01-01"}}))
    return iris, github, comparators


def test_comparators_left_out_over_limit(tmp_path: Path) -> None:
    iris, github, comparators = _inputs(tmp_path)
    out = tmp_path / "bundle"
    manifest = build_ancillary(out, iris, github, comparators, limit_mb=0.000001)
    assert manifest["comparators"] == "cited by source and snapshot date"
    assert not (out / "comparators" / "raw").exists()
    assert (out / "comparators" / "manifest.json").exists()
    assert (out / "iri_resolution.parquet").read_bytes() == b"iri-bytes"
    assert (out / "manifest.json").exists()


def test_comparators_copied_and_hashed(tmp_path: Path) -> None:
    iris, github, comparators = _inputs(tmp_path)
    out = tmp_path / "bundle"
    manifest = build_ancillary(out, iris, github, comparators, limit_mb=10)
    entry = manifest["files"]["comparators/raw/lod-data.json"]
    assert entry["sha256"] == hashlib.sha256(b"x" * 2048).hexdigest()
    assert (out / "comparators" / "raw" / "lod-data.json").exists()
    assert (
        manifest["files"]["github_ontologies.parquet"]["sha256"]
        == hashlib.sha256(b"github-bytes").hexdigest()
    )
    assert json.loads((out / "manifest.json").read_text()) == manifest


def test_absent_inputs_are_recorded(tmp_path: Path) -> None:
    out = tmp_path / "bundle"
    manifest = build_ancillary(out, None, None, None)
    assert manifest["files"] == {}
    assert set(manifest["absent"]) == {
        "iri_resolution.parquet",
        *PAPER_INPUTS,
        "comparators",
        "outside_review.csv",
    }


def test_every_github_input_the_figures_read_is_copied(tmp_path: Path) -> None:
    github = tmp_path / "github"
    github.mkdir()
    for name in PAPER_INPUTS:
        (github / name).write_bytes(name.encode())
    (github / "sample.csv").write_bytes(b"not read by the figures")
    out = tmp_path / "bundle"
    manifest = build_ancillary(out, None, github, None)
    assert {
        "github_ontologies.parquet",
        "plan.csv",
        "sample_enriched.csv",
        "recall.csv",
        "signals.csv",
        "baseline.csv",
    } == set(PAPER_INPUTS)
    for name in PAPER_INPUTS:
        assert (out / name).read_bytes() == name.encode()
        assert name in manifest["files"] and name not in manifest["absent"]
    assert not (out / "sample.csv").exists()


def test_figures_read_only_the_archived_github_inputs() -> None:
    import re

    import ontometer_corpus.paper.figures as figures

    source = Path(figures.__file__).read_text()
    assert not re.search(r"github_dir / \"", source)


def test_outside_sheet_is_copied(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "outside_review.csv").write_bytes(b"a,b\n1,2\n")
    out = tmp_path / "bundle"
    manifest = build_ancillary(out, None, None, None, outside_dir=outside)
    assert (out / "outside_review.csv").read_bytes() == b"a,b\n1,2\n"
    entry = manifest["files"]["outside_review.csv"]
    assert entry["sha256"] == hashlib.sha256(b"a,b\n1,2\n").hexdigest()
    assert "outside_review.csv" not in manifest["absent"]


def test_outside_sheet_missing_is_absent(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    manifest = build_ancillary(tmp_path / "bundle", None, None, None, outside_dir=outside)
    assert "outside_review.csv" in manifest["absent"]
    assert "outside_review.csv" not in manifest["files"]
