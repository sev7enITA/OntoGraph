# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Optional interoperability check with RDFLib, outside the core runtime."""

import json
import sys

from ontograph._local_files import read_regular


def offline_graph(graph):
    """Allow inline prefix declarations and reject context loading anywhere in the graph."""
    context = graph["@context"]
    if not isinstance(context, dict) or not all(
        isinstance(key, str) and not key.startswith("@") and isinstance(value, str)
        and value.startswith(("https://", "http://")) for key, value in context.items()
    ):
        raise ValueError("Expected inline JSON-LD prefix declarations")
    pending = [value for key, value in graph.items() if key != "@context"]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            if "@context" in item or "@import" in item:
                raise ValueError("Nested JSON-LD contexts are outside the projection format")
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return graph


def main(report_file):
    from rdflib import Graph, URIRef
    from rdflib.compare import isomorphic

    report = json.loads(read_regular(report_file).decode("utf-8"))
    release = report["releases"][1]
    graph = offline_graph(release["graph"])
    original = Graph().parse(data=json.dumps(graph), format="json-ld")
    round_trip = Graph().parse(data=original.serialize(format="nt"), format="nt")
    if not isomorphic(original, round_trip):
        raise ValueError("JSON-LD to N-Triples round trip changed the graph")

    concepts = round_trip.query(
        """
        PREFIX skos: <http://www.w3.org/2004/02/skos/core#>
        SELECT ?concept WHERE {
          ?concept skos:broader <urn:ontograph:aurora-21:node:asset>
        }
        """
    )
    if {str(row[0]).split(":")[-1] for row in concepts} != {"building", "unit"}:
        raise ValueError("SPARQL taxonomy query did not return building and unit")

    release_iri = URIRef("urn:ontograph:aurora-21:release:" + release["release"])
    derived_from = URIRef("http://www.w3.org/ns/prov#wasDerivedFrom")
    if (release_iri, derived_from, None) not in original:
        raise ValueError("Release provenance edge missing")
    print(f"Passed JSON-LD round trip on {len(original)} triples, taxonomy query and PROV-O derivation")


if __name__ == "__main__":
    main(sys.argv[1])
