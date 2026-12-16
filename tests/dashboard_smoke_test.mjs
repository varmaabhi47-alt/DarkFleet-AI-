import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const elements = new Map();
function makeElement(id) {
  return {
    id, value: "", textContent: "", innerHTML: "", dataset: {}, style: {},
    classList: {
      add() {}, remove() {}, toggle() {}, contains() { return false; },
    },
    addEventListener() {}, scrollIntoView() {}, appendChild() {},
    querySelectorAll() { return []; },
  };
}
const document = {
  getElementById(id) {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  },
  querySelectorAll() { return []; },
  addEventListener() {},
};

const report = {
  generated_at: "2026-12-16T00:00:00Z",
  pipeline_status: {
    overall: "success",
    completed_at: "2026-12-16T00:00:00Z",
    errors: [],
    sources: {
      old_feed: { status: "success", completed_at: "2020-01-01T00:00:00Z" },
      undated_feed: { status: "success" },
    },
  },
  events: [],
  flagged_vessels: [],
  sar_verifications: [],
  gfw_collection: { retrieved_at: "2026-12-16T00:00:00Z", regions: {} },
};

const dossier = {
  vessel_key: "IMO:9074729",
  identity: { imo: "9074729", mmsi: "123456789", name: "TEST SHIP" },
  sanctions_screening: {
    status: "exact_identifier_candidate",
    exact_candidate_count: 1,
    review_candidate_count: 0,
    exact_identifier_candidates: [{
      subject_name: "TEST SHIP", jurisdiction: "US",
      designation_reference: "SDN-1", authority_subject_type: "Vessel",
      source_url: "https://example.org/ofac",
    }],
    review_candidates: [],
  },
  associated_party_sanctions_screening: [{
    relationship_type: "owner", reported_party_name: "Example Owner",
    match_type: "exact_normalized_name_candidate", name_similarity: 1,
    jurisdiction: "US", sanctions_source_url: "https://example.org/owner",
  }],
  owner_operator_company_graph: { nodes: [{ id: "vessel" }], edges: [{ id: "edge" }] },
  identity_history_summary: { reported_changes_requiring_review: 0 },
  track_summary: { observation_count: 4, first_observed_at: "2026-12-01T00:00:00Z", last_observed_at: "2026-12-02T00:00:00Z" },
  maritime_events: [],
  satellite_evidence: [],
  explainable_alerts: [{
    alert_type: "direct_vessel_sanctions_candidate", severity: "high_review",
    explanation: "Identifier candidate requires human review.",
    evidence_count: 1, evidence_sources: ["https://example.org/ofac"],
  }],
};

const context = {
  document,
  window: {},
  location: { hash: "" },
  history: { replaceState() {} },
  fetch: async (url) => {
    if (String(url).startsWith("data/latest_report.json")) {
      return { ok: true, json: async () => report };
    }
    if (String(url).startsWith("data/dossiers/IMO_9074729.json")) {
      return { ok: true, json: async () => dossier };
    }
    return { ok: false, status: 404 };
  },
  console,
  setTimeout,
  clearTimeout,
};

vm.runInNewContext(readFileSync("site/app.js", "utf8"), context);
await new Promise((resolve) => setTimeout(resolve, 0));

assert.match(elements.get("connection").textContent, /REPORT LOADED/);
assert.match(elements.get("health-banner").innerHTML, /Source-level status/);
assert.match(elements.get("source-preview").innerHTML, /STALE · SUCCESS/);
assert.match(elements.get("source-preview").innerHTML, /FRESHNESS UNKNOWN · SUCCESS/);
assert.equal(typeof context.renderVesselProfile, "function");
await context.renderVesselProfile({ imo: "9074729", mmsi: "123456789", name: "TEST SHIP", sanctions_matches: [] });
assert.match(elements.get("vessel-profile").innerHTML, /DarkFleet investigation dossier/);
assert.match(elements.get("vessel-profile").innerHTML, /TEST SHIP/);
assert.match(elements.get("vessel-profile").innerHTML, /Example Owner/);
assert.match(elements.get("vessel-profile").innerHTML, /Reported relationship graph/);
console.log("Dashboard runtime and vessel dossier smoke tests passed.");
