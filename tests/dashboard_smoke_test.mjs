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
console.log("Dashboard runtime smoke test passed.");
