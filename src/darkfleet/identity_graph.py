"""Conservative, provenance-preserving maritime entity relationship graph.

Nodes are merged only by strong identifiers: valid IMO for vessels, or an
explicit stable company identifier supplied by the source. Name-only parties
remain distinct review candidates. Relationship labels describe what a source
reported; they are not legal conclusions about beneficial ownership or control.
"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Iterable, Mapping

from .identity import is_valid_imo, normalize_imo


def _time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("observed_at must include a timezone")
    return parsed


def _party_node(party: Mapping[str, Any]) -> tuple[str | None, dict[str, Any]]:
    name = str(party.get("name", "")).strip()
    identifier_type = str(party.get("identifier_type", "")).strip().casefold()
    identifier = str(party.get("identifier", "")).strip()
    if identifier_type and identifier:
        key = f"company:{identifier_type}:{identifier.casefold()}"
        return key, {
            "node_id": key, "node_type": "company_or_legal_entity",
            "name": name or None, "identifier_type": identifier_type,
            "identifier": identifier, "identity_basis": "source_stable_identifier",
        }
    if name:
        key = f"unresolved_party:{len(name)}:{name.casefold()}"
        return None, {
            "node_id": key, "node_type": "unresolved_party_candidate",
            "name": name, "identity_basis": "name_only_not_merged",
        }
    return None, {}


def build_relationship_graph(
    observations: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Build vessel-to-party and party-to-party edges from source observations."""
    nodes: dict[str, dict[str, Any]] = {}
    unresolved: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_edges: set[tuple[Any, ...]] = set()

    for index, observation in enumerate(observations):
        imo = normalize_imo(str(observation.get("vessel_imo", "")))
        if not imo or not is_valid_imo(imo):
            rejected.append({"input_index": index, "reason": "missing_or_invalid_vessel_imo"})
            continue
        if not observation.get("source_id") or not observation.get("source_url") or not observation.get("observed_at"):
            rejected.append({"input_index": index, "reason": "missing_source_or_observation_timestamp"})
            continue
        try:
            _time(str(observation["observed_at"]))
        except (TypeError, ValueError):
            rejected.append({"input_index": index, "reason": "invalid_timezone_aware_observed_at"})
            continue

        vessel_id = f"vessel:imo:{imo}"
        nodes.setdefault(vessel_id, {
            "node_id": vessel_id, "node_type": "vessel",
            "imo": imo, "identity_basis": "valid_imo",
        })
        party_key, party_node = _party_node(observation.get("party", {}))
        if not party_node:
            rejected.append({"input_index": index, "reason": "missing_party_identity"})
            continue
        if party_key:
            nodes.setdefault(party_key, party_node)
            source_node_id = party_key
        else:
            party_node["node_id"] = f"unresolved_party_candidate:{index}"
            unresolved.append({
                **party_node,
                "source_id": observation["source_id"],
                "source_url": observation["source_url"],
                "observed_at": observation["observed_at"],
            })
            source_node_id = party_node["node_id"]

        relationship = str(observation.get("relationship_type", "")).strip().casefold()
        allowed = {"owner", "operator", "manager", "charterer", "parent_company",
                   "subsidiary_of", "reported_controller", "reported_owner_operator", "previous_reported_owner_operator"}
        if relationship not in allowed:
            rejected.append({"input_index": index, "reason": "unsupported_relationship_type"})
            continue

        edge = {
            "from_node": vessel_id if relationship in {"owner", "operator", "manager", "charterer", "reported_owner_operator", "previous_reported_owner_operator"} else source_node_id,
            "to_node": source_node_id if relationship in {"owner", "operator", "manager", "charterer", "reported_owner_operator", "previous_reported_owner_operator"} else observation.get("related_party_node_id"),
            "relationship_type": relationship,
            "observed_at": str(observation["observed_at"]),
            "source_id": str(observation["source_id"]),
            "source_url": str(observation["source_url"]),
            "source_record_id": observation.get("source_record_id"),
            "ownership_percentage": observation.get("ownership_percentage"),
            "control_basis": observation.get("control_basis"),
            "legal_effect": "not_determined",
            "human_review_required": party_key is None or relationship in {"reported_controller", "parent_company", "subsidiary_of"},
        }
        if relationship in {"parent_company", "subsidiary_of", "reported_controller"}:
            # Party-to-party edges require a stable, already-defined target node.
            target = observation.get("related_party_node_id")
            if not target or target not in nodes:
                rejected.append({"input_index": index, "reason": "related_party_target_not_resolved"})
                continue
            edge["from_node"] = source_node_id
            edge["to_node"] = target
        edge_key = (edge["from_node"], edge["to_node"], relationship,
                    edge["observed_at"], edge["source_id"], edge["source_record_id"])
        if edge_key not in seen_edges:
            edges.append(edge)
            seen_edges.add(edge_key)

    return {
        "schema_version": "1.0",
        "nodes": sorted(nodes.values(), key=lambda node: node["node_id"]),
        "edges": edges,
        "unresolved_name_only_parties": unresolved,
        "rejected_observations": rejected,
        "summary": {
            "node_count": len(nodes), "edge_count": len(edges),
            "unresolved_party_observations": len(unresolved),
            "rejected_observations": len(rejected),
        },
        "notice": "Reported relationships are not proof of legal ownership, beneficial ownership, control, or wrongdoing.",
    }
