---
title: 'OHI Ontology Catalog'
description: 'Load published, immutable ontology releases from ohi.dev with size and SHA-256 verification.'
icon: 'book-open'
---

> Load published ontologies such as PROV-O, DCAT, or SKOS from the [OHI catalog](https://ohi.dev) by reference, verify the downloaded file against the catalog, and parse it with `OntologyIngestor`.

## Installation

```bash
pip install "semantica[ingest-ohi]"
```

OHI is free and open; no account or API key is needed.

## Search the catalog

```python
from semantica.ingest import OhiIngestor

ingestor = OhiIngestor()

for hit in ingestor.search("provenance", limit=5):
    print(hit["reference"], hit["title"], hit["formats"])
```

Each hit contains a `reference` that `ingest_ontology()` accepts, together
with the release metadata and available artifact formats.

## Load an ontology

```python
from semantica.ingest import OhiIngestor

ingestor = OhiIngestor()

ontology = ingestor.ingest_ontology("w3c/prov-o@2013")

print(len(ontology.data["classes"]), len(ontology.data["properties"]))
print(ontology.source_path)
print(ontology.metadata["ohi"]["artifact"]["sha256"])
```

`w3c/prov-o` selects the latest release; `w3c/prov-o@2013` pins a specific
version. Versions may also name a revision, for example
`w3c/prov-o@2013-revision-2026-12-01`.

## Verification

A release never changes once it is published. Before parsing, the ingestor:

- resolves the reference through the catalog and inspects the release;
- selects an OWL or RDFS artifact (Turtle first, then RDF/XML);
- downloads only over HTTPS from `api.ohi.dev`;
- checks the byte length and SHA-256 against the catalog entry.

A mismatch raises `ValidationError` and nothing is parsed. Because the file
is immutable and hash-checked, the same reference identifies the same ontology
bytes on every run.

## Choosing a format

By default Turtle is preferred over RDF/XML. Pass `format` to select a
specific artifact:

```python
ontology = ingestor.ingest_ontology(
    "w3c/prov-o@2013",
    format="owl-rdfxml",
)
```

Supported values are `owl-turtle`, `rdfs-turtle`, and `owl-rdfxml`.
LinkML, YAML, and SHACL artifacts are not ontologies and are not selected
automatically.

## Metadata

The parsed `OntologyData` has the artifact URL as `source_path`.
`metadata["ohi"]` records the catalog release:

```python
{
    "reference": "w3c/prov-o@2013",
    "base_url": "https://api.ohi.dev/files/packages/w3c/prov-o/2013/",
    "namespace": "w3c",
    "name": "prov-o",
    "version": "2013",
    "title": "PROV Ontology",
    "published_at": "2013-04-30T00:00:00Z",
    "licenses": ["W3C"],
    "keywords": ["provenance"],
    "original_sources": ["https://www.w3.org/TR/prov-o/"],
    "dependencies": [],
    "artifact": {
        "format": "owl-turtle",
        "rdf_format": "turtle",
        "origin": "UPSTREAM",
        "url": "https://api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.ttl",
        "sha256": "7d203989f67b38bca572253942acc5a1bf24ce3ccfece16f072dcb4be2b79a96",
        "size_bytes": 68795,
    },
}
```

The parsed ontology can be passed to the same downstream APIs as any other
`OntologyData`, for example `OntologyGenerator` or `TripletStore`.
