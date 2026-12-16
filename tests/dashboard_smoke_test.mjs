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

const context = {
  document,
  window: {},
  location: { hash: "" },
  history: { replaceState() {} },
  fetch: async (url) => {
    if (String(url).startsWith("data/latest_report.json")) {
      return { ok: true, json: async () => report };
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

const dossierHtml = context.renderDossierSummary({
  identity: { name: "<img src=x>", mmsi: "511100774" },
  identity_basis: "mmsi_only_secondary_identifier",
  sanctions_screening: {
    status: "exact_identifier_candidate",
    snapshot_record_count: 86176,
    exact_candidate_count: 1,
    review_candidate_count: 0,
    exact_identifier_candidates: [{
      subject_name: "SEA WISE",
      authority_subject_type: "Vessel",
      jurisdiction: "US",
      designation_reference: "56639",
      match_tier: "exact",
      confidence_score: 1,
      matched_fields: ["mmsi"],
      source_url: "https://sanctionslistservice.ofac.treas.gov/",
    }],
    review_candidates: [],
  },
  owner_operator_company_graph: { nodes: [], edges: [], notice: "No source-backed owner/operator relationship observations supplied." },
  associated_party_sanctions_screening: [{
    reported_party_name: "Reported Owner",
    authority_subject_name: "Sanctioned Owner Ltd",
    relationship_type: "owner",
    match_type: "fuzzy_name_review_candidate",
    name_similarity: 0.98,
    sanctions_source_url: "https://example.org/owner",
  }],
  identity_conflicts: [{
    alert_type: "mmsi_multiple_imo_identity_conflict",
    mmsi: "511100774",
    conflicting_imos: ["9074729", "9012345"],
    explanation: "One MMSI was reported with multiple valid IMO values.",
  }],
  latest_reported_position: {},
  track_summary: { observation_count: 0 },
  maritime_events: [{ type: "loitering", start: "2026-12-09T09:57:21Z", source_url: "https://globalfishingwatch.org/" }],
  satellite_evidence: [{
    candidate_id: "SAR-CANDIDATE-1",
    acquisition_time: "2026-12-10T03:00:00Z",
    detection_status: "unassigned",
    confidence: 0.72,
    source_url: "https://example.org/sar",
  }],
  explainable_alerts: [{ alert_type: "direct_vessel_sanctions_candidate", severity: "high_review", explanation: "Verify the authority record." }],
  limitations: ["Research indicator only; not proof of wrongdoing."],
  human_review_required: true,
}, "data/dossiers/MMSI_511100774.json");
assert.match(dossierHtml, /Automated vessel dossier summary/);
assert.match(dossierHtml, /Exact identifier candidate/);
assert.match(dossierHtml, /SEA WISE/);
assert.match(dossierHtml, /No individual vessel position/);
assert.match(dossierHtml, /not proof of wrongdoing/i);
assert.match(dossierHtml, /Sanctioned Owner Ltd/);
assert.match(dossierHtml, /Similarity 0.98/);
assert.match(dossierHtml, /multiple valid IMO values/);
assert.match(dossierHtml, /SAR-CANDIDATE-1/);
assert.match(dossierHtml, /unassigned/);
assert.match(dossierHtml, /Open dossier JSON/);
assert.doesNotMatch(dossierHtml, /<img src=x>/);
const gapFields = context.maritimeEventFields({
  record_type: "ais_gap",
  query_region: "Strait of Malacca",
  gap: {
    offPosition: { lat: 1.1, lon: 2.2 },
    onPosition: { lat: 3.3, lon: 4.4 },
    distanceKm: "100",
    durationHours: 12,
    impliedSpeedKnots: "2.7",
    intentionalDisabling: true,
  },
  regions: { mpa: ["MPA-1"], eez: ["EEZ-1"] },
  distances: { startDistanceFromShoreKm: 50 },
});
assert.ok(gapFields.some(([label, value]) => label === "Gap start position" && value === "1.1, 2.2"));
assert.ok(gapFields.some(([label, value]) => label === "Gap end position" && value === "3.3, 4.4"));
assert.ok(gapFields.some(([label, value]) => label === "Marine-area context" && value.includes("MPA-1")));
console.log("Dashboard runtime smoke test passed.");
