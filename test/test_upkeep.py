import pandas as pd

from ontometer_corpus.paper.upkeep import (
    iri_class,
    is_tool_default,
    licence_family,
    per_registry_extremes,
    registry_licences,
)


def test_licence_family_recognises_iris_prose_and_lists():
    assert licence_family([]) == "none"
    assert licence_family(["https://creativecommons.org/publicdomain/zero/1.0/"]) == "CC0"
    assert licence_family(["CC0 [https://creativecommons.org/publicdomain/zero/1.0/]."]) == "CC0"
    assert (
        licence_family(["http://creativecommons.org/licenses/by/4.0/", "free to use [CC BY 4.0]"])
        == "CC BY"
    )
    assert licence_family(["https://creativecommons.org/licenses/by-sa/4.0/"]) == "CC BY-SA"
    assert licence_family(["https://creativecommons.org/licenses/by-nc-sa/4.0/"]) == "CC BY-NC"
    assert licence_family(["http://spdx.org/licenses/CC-BY-4.0"]) == "CC BY"
    assert (
        licence_family(["Copyright [2014] EMBL. Licensed under the Apache License, Version 2.0"])
        == "Apache"
    )
    assert licence_family(["All rights reserved by the authors"]) == "other"


def test_registry_licences_reads_string_or_list():
    assert registry_licences(None) == []
    assert registry_licences('{"hasLicense": "https://creativecommons.org/licenses/by/4.0/"}') == [
        "https://creativecommons.org/licenses/by/4.0/"
    ]
    assert registry_licences(
        '{"license": {"label": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"}}'
    ) == ["https://creativecommons.org/licenses/by/4.0/", "CC BY 4.0"]
    assert registry_licences('{"license": []}') == []
    assert registry_licences('{"license": ["CC0", "CC-BY"]}') == ["CC0", "CC-BY"]


def test_iri_class_is_case_insensitive_and_handles_missing():
    assert iri_class(None) == "none" and iri_class("  ") == "none"
    assert iri_class("http://purl.obolibrary.org/obo/go.owl") == "persistent"
    assert iri_class("https://W3ID.org/def/x ") == "persistent"
    assert iri_class("https://doi.org/10.1/x") == "persistent"
    assert iri_class("http://dx.doi.org/10.1/x") == "persistent"
    assert iri_class("https://example.github.io/onto#") == "github"
    assert iri_class("https://raw.githubusercontent.com/a/b/main/o.ttl") == "github"
    assert iri_class("http://www.w3.org/ns/dcat") == "own domain"


def test_tool_default_iris():
    assert is_tool_default("http://www.semanticweb.org/alice/ontologies/2020/1/untitled-ontology-3")
    assert is_tool_default("http://www.owl-ontologies.com/Ontology1234.owl")
    assert not is_tool_default("http://purl.org/dc/terms/")


def test_per_registry_extremes_skip_small_registries():
    frame = pd.DataFrame({"registry": ["A"] * 25 + ["B"] * 19, "x": [True] * 25 + [False] * 19})
    lo, hi = per_registry_extremes(frame, "x")
    assert lo == ("A", 1.0) and hi == ("A", 1.0)


def test_licence_family_takes_first_recognised_declaration():
    assert licence_family(["CC BY 4.0", "CC0"]) == "CC BY"
    assert (
        licence_family(
            [
                "https://www.apache.org/licenses/LICENSE-2.0",
                "https://creativecommons.org/licenses/by/4.0/",
            ]
        )
        == "Apache"
    )
    assert licence_family(["", "  "]) == "none"


def test_malformed_iri_does_not_raise():
    assert iri_class("http://[bad") == "own domain"
    assert not is_tool_default("http://[bad")
