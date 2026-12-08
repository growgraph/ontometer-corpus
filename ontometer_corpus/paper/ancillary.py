"""Archive the inputs a paper's numbers rest on, with a manifest of sources and hashes."""

from __future__ import annotations

import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import click

from ontometer_corpus.paper.github_ontologies import PAPER_INPUTS as GITHUB_INPUTS
from ontometer_corpus.paper.outside_vocabularies import SHEET as OUTSIDE_SHEET

COMPARATORS_CITED = "cited by source and snapshot date"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy(src: Path, out: Path, name: str, files: dict[str, dict[str, str]]) -> None:
    dest = out / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    files[name] = {
        "source": src.name,
        "date": date.fromtimestamp(src.stat().st_mtime).isoformat(),
        "sha256": _sha256(dest),
    }


def build_ancillary(
    out: Path,
    iris_dir: Path | None,
    github_dir: Path | None,
    comparators_dir: Path | None,
    limit_mb: float = 30.0,
    *,
    outside_dir: Path | None = None,
) -> dict:
    """Copy the optional inputs into ``out`` and write ``manifest.json``.

    From ``github_dir`` every file the paper's figures read is copied (``GITHUB_INPUTS``).

    The comparator manifest and raw edge lists are copied only when together they stay
    under ``limit_mb``; otherwise the manifest says they are cited by source and date.
    Inputs that are not given or not present are listed under ``absent``.
    """
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, str]] = {}
    absent: list[str] = []
    manifest: dict = {"files": files, "absent": absent}

    for directory, name in (
        (iris_dir, "iri_resolution.parquet"),
        *((github_dir, name) for name in GITHUB_INPUTS),
        (outside_dir, OUTSIDE_SHEET),
    ):
        src = directory / name if directory else None
        if src is not None and src.exists():
            _copy(src, out, name, files)
        else:
            absent.append(name)

    raw: list[Path] = []
    listing = comparators_dir / "manifest.json" if comparators_dir else None
    if comparators_dir is not None:
        raw = sorted(p for p in (comparators_dir / "raw").glob("*") if p.is_file())
    if comparators_dir is None or not (raw or (listing and listing.exists())):
        absent.append("comparators")
    else:
        if listing is not None and listing.exists():
            _copy(listing, out, "comparators/manifest.json", files)
        if sum(p.stat().st_size for p in raw) <= limit_mb * 1024 * 1024:
            for src in raw:
                _copy(src, out, f"comparators/{src.relative_to(comparators_dir).as_posix()}", files)
        else:
            manifest["comparators"] = COMPARATORS_CITED

    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


@click.command()
@click.option("--out", type=click.Path(file_okay=False, path_type=Path), required=True)
@click.option("--iris", "iris_dir", type=click.Path(file_okay=False, exists=True, path_type=Path))
@click.option(
    "--github", "github_dir", type=click.Path(file_okay=False, exists=True, path_type=Path)
)
@click.option(
    "--comparators",
    "comparators_dir",
    type=click.Path(file_okay=False, exists=True, path_type=Path),
)
@click.option(
    "--outside", "outside_dir", type=click.Path(file_okay=False, exists=True, path_type=Path)
)
@click.option("--limit-mb", type=float, default=30.0, show_default=True)
def main(
    out: Path,
    iris_dir: Path | None,
    github_dir: Path | None,
    comparators_dir: Path | None,
    outside_dir: Path | None,
    limit_mb: float,
) -> None:
    """Collect the inputs a paper's numbers rest on, with a manifest."""
    manifest = build_ancillary(
        out, iris_dir, github_dir, comparators_dir, limit_mb, outside_dir=outside_dir
    )
    print(f"  {len(manifest['files'])} files, {len(manifest['absent'])} absent -> {out}")


if __name__ == "__main__":
    main()
