(() => {
  const esc = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const title = value => String(value || "").replaceAll("_"," ").replace(/\\b\\w/g, c => c.toUpperCase());
  // Session-only manual authorization. Default is always OFF on page load.
  function setupManualControl() {
    const button = document.getElementById("sar-manual-toggle");
    const state = document.getElementById("sar-control-state");
    const note = document.getElementById("sar-control-note");
    const panel = button?.closest(".sar-control");
    if (!button || !state || !note) return;
    let enabled = false;
    const render = () => {
      button.setAttribute("aria-pressed", String(enabled));
      button.textContent = enabled ? "Disable local controls" : "Enable manually";
      button.classList.toggle("secondary", !enabled);
      panel?.classList.toggle("enabled", enabled);
      state.textContent = enabled ? "MANUALLY ENABLED · THIS SESSION ONLY" : "OFF · local processing is disabled";
      note.textContent = enabled
        ? "Manual authorization is ON for this dashboard session. No processing has started: this hosted dashboard has no connected local runner. SNAP / CFAR / training execution remains unavailable until a local runner is explicitly installed and connected."
        : "OFF by default. No local processing can start from this dashboard state. A local runner is not connected.";
    };
    button.addEventListener("click", () => { enabled = !enabled; render(); });
    render();
  }
  setupManualControl();

  async function loadSarLab() {
    const root = document.getElementById("sar-lab-stages");
    if (!root) return;
    try {
      const response = await fetch("data/research_pipeline_status.json?ts=" + Date.now(), {cache:"no-store"});
      if (!response.ok) throw new Error("Inventory HTTP " + response.status);
      const data = await response.json();
      const stages = Array.isArray(data.stages) ? data.stages : [];
      const implemented = stages.filter(x => x.implementation === "present").length;
      document.getElementById("sar-lab-build").textContent = "Inventory · " + (data.generated_at ? new Date(data.generated_at).toLocaleString() : "timestamp unavailable");
      document.getElementById("sar-lab-summary").innerHTML =
        '<div class="sar-stat"><b>' + implemented + ' / ' + stages.length + '</b><small>Source modules present</small></div>' +
        '<div class="sar-stat"><b>Not verified</b><small>Real-scene execution</small></div>' +
        '<div class="sar-stat"><b>Not verified</b><small>Scientific validation</small></div>';
      root.innerHTML = stages.map(stage => {
        const present = stage.implementation === "present";
        const files = (stage.files || []).map(file => '<code>' + esc(file) + '</code>').join('<br>');
        return '<article class="sar-stage"><div class="event-top"><h3>' + esc(stage.name) + '</h3><span class="sar-pill ' + (present ? 'present' : '') + '">' + (present ? 'SOURCE PRESENT' : 'SOURCE MISSING') + '</span></div>' +
          '<p>' + esc(stage.description) + '</p><div class="sar-meta">Execution: <b>NOT VERIFIED</b> · Validation: <b>NOT VERIFIED</b></div><div class="sar-meta">' + files + '</div></article>';
      }).join("") || '<div class="empty-state">No stage inventory was supplied.</div>';
      const cp = data.checkpoint_inventory || {};
      const cpText = cp.status === "found_in_checkout"
        ? "Checkpoint files found in this repository checkout: " + (cp.files || []).map(esc).join(", ")
        : "No .pt / .pth / .ckpt files were found in the checked repository folders. External storage and the original training environment were not inspected.";
      document.getElementById("sar-lab-checkpoints").textContent = cpText + " " + (cp.note || "");
    } catch (error) {
      document.getElementById("sar-lab-build").textContent = "Inventory unavailable";
      root.innerHTML = '<div class="empty-state">' + esc(error.message) + '. The dashboard does not infer execution status from missing inventory.</div>';
      document.getElementById("sar-lab-checkpoints").textContent = "Checkpoint status unavailable because the inventory file could not be loaded.";
    }
  }
  loadSarLab();
})();