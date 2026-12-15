const state = {
  currentScan: null,
  currentDfm: null,
  currentPageNum: 1,
  activeCategory: "all",
  searchQuery: "",
  selectedBlockId: null,
  selectedFindingId: null,
  zoomMode: "fit",
};

const el = {
  healthBadge: document.getElementById("healthBadge"),
  supabaseBadge: document.getElementById("supabaseBadge"),
  stepUpload: document.getElementById("stepUpload"),
  stepPrep: document.getElementById("stepPrep"),
  stepRoute: document.getElementById("stepRoute"),
  stepDfm: document.getElementById("stepDfm"),
  stepDb: document.getElementById("stepDb"),
  kpiStrip: document.getElementById("kpiStrip"),
  kpiBlocks: document.getElementById("kpiBlocks"),
  kpiConfidence: document.getElementById("kpiConfidence"),
  kpiProcess: document.getElementById("kpiProcess"),
  kpiProcessConf: document.getElementById("kpiProcessConf"),
  kpiFindings: document.getElementById("kpiFindings"),
  kpiFindingsSub: document.getElementById("kpiFindingsSub"),
  kpiSupabaseStatus: document.getElementById("kpiSupabaseStatus"),
  kpiSupabaseCounts: document.getElementById("kpiSupabaseCounts"),
  dropZone: document.getElementById("dropZone"),
  fileInput: document.getElementById("fileInput"),
  browseBtn: document.getElementById("browseBtn"),
  sampleProcessSelect: document.getElementById("sampleProcessSelect"),
  sampleBtn: document.getElementById("sampleBtn"),
  ocrEngineSelect: document.getElementById("ocrEngineSelect"),
  tenantInput: document.getElementById("tenantInput"),
  scanProgress: document.getElementById("scanProgress"),
  scanProgressText: document.getElementById("scanProgressText"),
  persistenceBanner: document.getElementById("persistenceBanner"),
  historyList: document.getElementById("historyList"),
  historySourceLabel: document.getElementById("historySourceLabel"),
  refreshHistoryBtn: document.getElementById("refreshHistoryBtn"),
  drawingTitle: document.getElementById("drawingTitle"),
  drawingMeta: document.getElementById("drawingMeta"),
  pageSelect: document.getElementById("pageSelect"),
  zoomOutBtn: document.getElementById("zoomOutBtn"),
  zoomInBtn: document.getElementById("zoomInBtn"),
  zoomFitBtn: document.getElementById("zoomFitBtn"),
  zoomLabel: document.getElementById("zoomLabel"),
  toggleRedlines: document.getElementById("toggleRedlines"),
  toggleBoxes: document.getElementById("toggleBoxes"),
  canvasEmpty: document.getElementById("canvasEmpty"),
  canvasWrapper: document.getElementById("canvasWrapper"),
  pageImage: document.getElementById("pageImage"),
  overlaySvg: document.getElementById("overlaySvg"),
  processBar: document.getElementById("processBar"),
  routerPrompt: document.getElementById("routerPrompt"),
  routerStatusPill: document.getElementById("routerStatusPill"),
  routerOptions: document.getElementById("routerOptions"),
  confirmProcessSelect: document.getElementById("confirmProcessSelect"),
  overrideReasonSelect: document.getElementById("overrideReasonSelect"),
  runDfmBtn: document.getElementById("runDfmBtn"),
  exportPdfBtn: document.getElementById("exportPdfBtn"),
  exportCsvBtn: document.getElementById("exportCsvBtn"),
  blockCountBadge: document.getElementById("blockCountBadge"),
  dfmEmpty: document.getElementById("dfmEmpty"),
  dfmResultsWrap: document.getElementById("dfmResultsWrap"),
  dfmSeverityStrip: document.getElementById("dfmSeverityStrip"),
  dfmGeometryCard: document.getElementById("dfmGeometryCard"),
  dfmEvalList: document.getElementById("dfmEvalList"),
  dfmFindingsList: document.getElementById("dfmFindingsList"),
  supabaseEmpty: document.getElementById("supabaseEmpty"),
  supabaseInspector: document.getElementById("supabaseInspector"),
  sbSyncPill: document.getElementById("sbSyncPill"),
  sbProjectUrl: document.getElementById("sbProjectUrl"),
  sbVerifyMsg: document.getElementById("sbVerifyMsg"),
  verifySupabaseBtn: document.getElementById("verifySupabaseBtn"),
  sbTableCards: document.getElementById("sbTableCards"),
  sbDrawingKv: document.getElementById("sbDrawingKv"),
  copyDrawingIdBtn: document.getElementById("copyDrawingIdBtn"),
  sbPagesTbody: document.getElementById("sbPagesTbody"),
  sbMappedTables: document.getElementById("sbMappedTables"),
  sbBlocksTbody: document.getElementById("sbBlocksTbody"),
  toggleJsonBtn: document.getElementById("toggleJsonBtn"),
  sbRawJson: document.getElementById("sbRawJson"),
  summaryGrid: document.getElementById("summaryGrid"),
  blockSearchInput: document.getElementById("blockSearchInput"),
  categoryChips: document.getElementById("categoryChips"),
  blocksTbody: document.getElementById("blocksTbody"),
  rulesTbody: document.getElementById("rulesTbody"),
  ruleProcessSelect: document.getElementById("ruleProcessSelect"),
  ruleCodeInput: document.getElementById("ruleCodeInput"),
  ruleSeveritySelect: document.getElementById("ruleSeveritySelect"),
  ruleTitleInput: document.getElementById("ruleTitleInput"),
  ruleFormulaInput: document.getElementById("ruleFormulaInput"),
  ruleThresholdsInput: document.getElementById("ruleThresholdsInput"),
  saveRuleBtn: document.getElementById("saveRuleBtn"),
  ruleSaveMsg: document.getElementById("ruleSaveMsg"),
  rawTextBox: document.getElementById("rawTextBox"),
  copyRawTextBtn: document.getElementById("copyRawTextBtn"),
};

function setPipelineStage(stage) {
  const steps = [el.stepUpload, el.stepPrep, el.stepRoute, el.stepDfm, el.stepDb];
  steps.forEach((s) => s.classList.remove("active", "done"));
  if (stage === "scanning") {
    el.stepUpload.classList.add("done");
    el.stepPrep.classList.add("active");
  } else if (stage === "ocr_done") {
    el.stepUpload.classList.add("done");
    el.stepPrep.classList.add("done");
    el.stepRoute.classList.add("active");
  } else if (stage === "dfm_running") {
    el.stepUpload.classList.add("done");
    el.stepPrep.classList.add("done");
    el.stepRoute.classList.add("done");
    el.stepDfm.classList.add("active");
  } else if (stage === "dfm_done") {
    steps.forEach((s) => s.classList.add("done"));
  }
}

function activateTab(tabName) {
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === tabName));
  const map = {
    dfm: "tabDfm",
    supabase: "tabSupabase",
    summary: "tabSummary",
    blocks: "tabBlocks",
    rules: "tabRules",
    raw: "tabRaw",
  };
  Object.entries(map).forEach(([k, id]) => {
    document.getElementById(id).classList.toggle("active", k === tabName);
  });
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    el.healthBadge.textContent = `OCR: ${data.ocr_engine.toUpperCase()} Ready`;
    el.healthBadge.className = "pill pill-ok";

    if (data.supabase_connected && data.supabase_tables_ready) {
      el.supabaseBadge.textContent = "Supabase: Live Connected";
      el.supabaseBadge.className = "pill pill-ok";
    } else if (data.supabase_configured) {
      el.supabaseBadge.textContent = "Supabase: Schema Needed";
      el.supabaseBadge.className = "pill pill-warn";
    } else {
      el.supabaseBadge.textContent = "Supabase: Not Configured";
      el.supabaseBadge.className = "pill pill-warn";
    }
  } catch {
    el.healthBadge.textContent = "API Offline";
    el.healthBadge.className = "pill pill-warn";
  }
}

async function loadDfmRules() {
  try {
    const tenant = encodeURIComponent(el.tenantInput.value.trim() || "default");
    const res = await fetch(`/api/m17/rules?tenant_id=${tenant}`);
    const data = await res.json();
    const rules = data.rules || [];
    if (!rules.length) {
      el.rulesTbody.innerHTML = '<tr><td colspan="6" class="empty-state">No rules found.</td></tr>';
      return;
    }
    el.rulesTbody.innerHTML = rules
      .map(
        (r) => `
        <tr data-rule-id="${escapeHtml(r.id || "")}" data-rule-code="${escapeHtml(r.rule_code)}">
          <td><code>${escapeHtml(r.rule_code)}</code></td>
          <td>${escapeHtml(formatProcess(r.process_type))}</td>
          <td><span class="pill ${severityPillClass(r.severity)}">${escapeHtml(r.severity)}</span></td>
          <td>${r.is_active ? '<span class="pill pill-ok">active</span>' : '<span class="pill pill-warn">off</span>'}</td>
          <td>
            <strong>${escapeHtml(r.title)}</strong>
            <div class="muted">${escapeHtml(r.formula_description || "")}</div>
            <div class="muted" style="font-size:11px; margin-top:4px;"><code>${escapeHtml(JSON.stringify(r.thresholds || {}))}</code></div>
          </td>
          <td>
            ${r.id ? `<button class="btn-link rule-toggle-btn" data-id="${escapeHtml(r.id)}" data-active="${r.is_active ? "1" : "0"}">${r.is_active ? "Disable" : "Enable"}</button>
            <button class="btn-link rule-delete-btn" data-id="${escapeHtml(r.id)}" style="margin-left:6px; color:#b91c1c;">Delete</button>` : '<span class="muted">default</span>'}
          </td>
        </tr>`
      )
      .join("");

    el.rulesTbody.querySelectorAll(".rule-toggle-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.id;
        const nextActive = btn.dataset.active !== "1";
        const r = await fetch(`/api/m17/rules/${encodeURIComponent(id)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_active: nextActive }),
        });
        if (r.ok) await loadDfmRules();
        else {
          const err = await r.json().catch(() => ({}));
          alert(err.detail || "Failed to update rule.");
        }
      });
    });

    el.rulesTbody.querySelectorAll(".rule-delete-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.id;
        if (!confirm("Delete this rule?")) return;
        const r = await fetch(`/api/m17/rules/${encodeURIComponent(id)}`, { method: "DELETE" });
        if (r.ok) await loadDfmRules();
        else {
          const err = await r.json().catch(() => ({}));
          alert(err.detail || "Failed to delete rule.");
        }
      });
    });
  } catch {
    el.rulesTbody.innerHTML = '<tr><td colspan="6" class="empty-state">Failed to load rules.</td></tr>';
  }
}

async function saveManualRule() {
  const msg = el.ruleSaveMsg;
  msg.textContent = "Saving rule...";
  msg.style.color = "";
  let thresholds = {};
  try {
    thresholds = JSON.parse(el.ruleThresholdsInput.value || "{}");
    if (typeof thresholds !== "object" || Array.isArray(thresholds) || thresholds === null) {
      throw new Error("Thresholds must be a JSON object.");
    }
  } catch (e) {
    msg.textContent = `Invalid thresholds JSON: ${e.message}`;
    msg.style.color = "#b91c1c";
    return;
  }

  const payload = {
    tenant_id: (el.tenantInput.value || "default").trim() || "default",
    process_type: el.ruleProcessSelect.value,
    rule_code: (el.ruleCodeInput.value || "").trim().toUpperCase(),
    title: (el.ruleTitleInput.value || "").trim(),
    severity: el.ruleSeveritySelect.value,
    formula_description: (el.ruleFormulaInput.value || "").trim(),
    thresholds,
    is_active: true,
  };

  if (!payload.rule_code || !payload.title) {
    msg.textContent = "Rule code and title are required.";
    msg.style.color = "#b91c1c";
    return;
  }

  try {
    const res = await fetch("/api/m17/rules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Failed to save rule");
    msg.textContent = `${data.message} It will be evaluated on the next DFM run.`;
    msg.style.color = "#166534";
    el.ruleCodeInput.value = "";
    el.ruleTitleInput.value = "";
    el.ruleFormulaInput.value = "";
    await loadDfmRules();
  } catch (e) {
    msg.textContent = e.message;
    msg.style.color = "#b91c1c";
  }
}

async function loadHistory(autoSelectFirst = false) {
  try {
    const res = await fetch("/api/m17/drawings?limit=25");
    const data = await res.json();
    const drawings = data.drawings || [];
    el.historySourceLabel.textContent = data.from_supabase
      ? `${drawings.length} record(s) from Supabase`
      : `${drawings.length} record(s) from local fallback`;

    if (!drawings.length) {
      el.historyList.innerHTML = '<li class="empty-state">No drawings scanned yet.</li>';
      return;
    }

    const activeId = state.currentScan?.drawing?.id;
    el.historyList.innerHTML = drawings
      .map(
        (d) => `
        <li class="history-item ${d.id === activeId ? "active" : ""}" data-id="${d.id}">
          <div class="history-item-top">
            <span class="history-item-title">${escapeHtml(d.filename)}</span>
            <span class="mini-tag">${d.ocr_block_count} blk</span>
          </div>
          <div class="history-item-meta">
            ${formatProcess(d.confirmed_process || d.predicted_process)} &bull; ${d.page_count}p &bull; ${formatShortDate(d.created_at)}
          </div>
        </li>`
      )
      .join("");

    el.historyList.querySelectorAll(".history-item").forEach((item) => {
      item.addEventListener("click", () => fetchDrawing(item.dataset.id));
    });

    if (autoSelectFirst && !state.currentScan && drawings.length > 0) {
      await fetchDrawing(drawings[0].id);
    }
  } catch {
    el.historyList.innerHTML = '<li class="empty-state">Failed to load history.</li>';
  }
}

function setLoading(loading, message = "Running Vision Prep & EasyOCR...") {
  el.scanProgressText.textContent = message;
  el.scanProgress.classList.toggle("hidden", !loading);
  el.browseBtn.disabled = loading;
  el.sampleBtn.disabled = loading;
  el.runDfmBtn.disabled = loading;
}

async function uploadAndScan(file) {
  setPipelineStage("scanning");
  setLoading(true, `Scanning ${file.name} (300 DPI + EasyOCR + Supabase)...`);
  const form = new FormData();
  form.append("file", file);
  form.append("tenant_id", el.tenantInput.value.trim() || "default");
  form.append("ocr_engine", el.ocrEngineSelect.value);

  try {
    const res = await fetch("/api/m17/drawings/scan", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Upload failed");
    state.currentDfm = null;
    renderScanResult(data);
    await loadHistory();
  } catch (err) {
    showBanner(false, err.message);
  } finally {
    setLoading(false);
  }
}

async function runSampleScan() {
  const proc = el.sampleProcessSelect.value;
  setPipelineStage("scanning");
  setLoading(true, `Generating ${formatProcess(proc)} sample, scanning OCR & saving...`);
  try {
    const tenant = encodeURIComponent(el.tenantInput.value.trim() || "default");
    const engine = encodeURIComponent(el.ocrEngineSelect.value);
    const res = await fetch(
      `/api/m17/drawings/scan-sample?tenant_id=${tenant}&process=${encodeURIComponent(proc)}&ocr_engine=${engine}`,
      { method: "POST" }
    );
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Sample scan failed");
    state.currentDfm = null;
    renderScanResult(data);
    await loadHistory();
  } catch (err) {
    showBanner(false, err.message);
  } finally {
    setLoading(false);
  }
}

async function fetchDrawing(drawingId) {
  setLoading(true, "Loading drawing, OCR blocks & DFM findings from Supabase...");
  try {
    const [dwgRes, findRes] = await Promise.all([
      fetch(`/api/m17/drawings/${drawingId}`),
      fetch(`/api/m17/drawings/${drawingId}/findings`),
    ]);
    const dwgData = await dwgRes.json();
    if (!dwgRes.ok) throw new Error(dwgData.detail || "Failed to load drawing");
    const findData = findRes.ok ? await findRes.json() : { findings: [] };

    const summary = dwgData.drawing.dfm_summary || {};
    if (dwgData.drawing.last_dfm_run_at || (findData.findings || []).length > 0) {
      state.currentDfm = {
        saved_to_supabase: findData.from_supabase,
        drawing_id: drawingId,
        active_process: summary.active_process || dwgData.drawing.confirmed_process || dwgData.drawing.predicted_process,
        agent_name: summary.agent_name || formatProcess(dwgData.drawing.confirmed_process || dwgData.drawing.predicted_process),
        geometry_summary: summary.geometry_summary || [],
        evaluations: summary.evaluations || [],
        findings: findData.findings || [],
        severity_counts: findData.severity_counts || summary.severity_counts || {},
        sheet_metal_inspection: summary.sheet_metal_inspection || null,
      };
    } else {
      state.currentDfm = null;
    }

    renderScanResult(dwgData);
    await loadHistory();
  } catch (err) {
    showBanner(false, err.message);
  } finally {
    setLoading(false);
  }
}

async function runDfmCheck() {
  if (!state.currentScan) return;
  const drawingId = state.currentScan.drawing.id;
  const selectedProcess = el.confirmProcessSelect.value;
  const overrideReason = el.overrideReasonSelect.value || null;

  setPipelineStage("dfm_running");
  setLoading(true, `Running ${formatProcess(selectedProcess)} Agent (Shapely Geometry + Rules)...`);

  try {
    const res = await fetch(`/api/m17/drawings/${drawingId}/run-dfm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        process_type: selectedProcess,
        override_reason: overrideReason,
      }),
    });
    const dfmData = await res.json();
    if (!res.ok) throw new Error(dfmData.detail || "DFM agent failed");

    state.currentDfm = dfmData;
    state.currentScan.drawing.confirmed_process = dfmData.active_process;
    state.currentScan.drawing.last_dfm_run_at = new Date().toISOString();

    showBanner(dfmData.saved_to_supabase, dfmData.persistence_note);
    renderProcessRouter(state.currentScan.drawing);
    renderDfmResults();
    renderSupabaseInspector(state.currentScan);
    renderOverlayBoxes();
    activateTab("dfm");
    setPipelineStage("dfm_done");
  } catch (err) {
    showBanner(false, err.message);
  } finally {
    setLoading(false);
  }
}

function renderProcessRouter(d) {
  el.processBar.classList.remove("hidden");
  const isConfirmed = Boolean(d.confirmed_process && state.currentDfm);
  el.processBar.classList.toggle("confirmed", isConfirmed);

  const predicted = d.predicted_process || "unknown";
  const selected = d.confirmed_process || (predicted !== "unknown" ? predicted : "cnc_machining");
  el.confirmProcessSelect.value = selected;

  const predPct = Math.round((d.process_confidence || 0) * 100);
  const meta = d.metadata || {};
  const scores = meta.process_scores || {};
  const evidence = meta.rule_evidence || {};

  if (isConfirmed) {
    el.routerStatusPill.textContent = "Confirmed & Routed";
    el.routerStatusPill.className = "pill pill-ok";
    el.routerPrompt.textContent = `Routed to ${formatProcess(d.confirmed_process)} Agent (Detected: ${formatProcess(predicted)} ${predPct}%)`;
  } else if (predicted === "unknown") {
    el.routerStatusPill.textContent = "Select Process";
    el.routerStatusPill.className = "pill pill-warn";
    el.routerPrompt.textContent = "Could not auto-identify process — select CNC, Sheet Metal, or Casting & Forging to run checks.";
  } else {
    el.routerStatusPill.textContent = "Awaiting Confirmation";
    el.routerStatusPill.className = "pill pill-warn";
    el.routerPrompt.textContent = `Detected ${formatProcess(predicted)} (${predPct}%) — confirm to run ${formatProcess(predicted)} checks, or choose another agent:`;
  }

  const routes = [
    {
      key: "cnc_machining",
      title: "CNC Machining",
      checks: "Checks: Pocket Corner R, Tap-Drill Depth, Tool Reach",
    },
    {
      key: "sheet_metal",
      title: "Sheet Metal",
      checks: "Checks: Hole-to-Edge, Hole-to-Bend, Bend Relief",
    },
    {
      key: "casting_forging",
      title: "Casting & Forging",
      checks: "Checks: Wall Draft Angle, Wall-Thickness Ratio",
    },
  ];

  el.routerOptions.innerHTML = routes
    .map((r) => {
      const fallbackPct =
        r.key === predicted ? predPct : Math.max(0, Math.round((100 - predPct) / 2));
      const pct = scores[r.key] !== undefined ? Math.round(scores[r.key]) : fallbackPct;
      const evList = evidence[r.key] || (r.key === predicted ? d.process_signals || [] : []);
      const evSummary = evList.length ? evList.slice(0, 2).join(" • ") : "No direct keywords matched";
      const isSelected = selected === r.key;
      const recBadge = r.key === predicted ? '<span class="mini-tag">Detected</span>' : "";
      return `
        <div class="route-option ${isSelected ? "selected" : ""}" data-route="${r.key}">
          <div class="route-option-top">
            <span class="route-name">${escapeHtml(r.title)} ${recBadge}</span>
            <span class="route-pct">${pct}%</span>
          </div>
          <div class="route-bar-bg"><div class="route-bar-fill" style="width:${Math.min(100, Math.max(2, pct))}%"></div></div>
          <div class="route-checks">${escapeHtml(r.checks)}</div>
          <div class="route-evidence">${escapeHtml(evSummary)}</div>
        </div>`;
    })
    .join("");

  const updateButtonAndReason = (routeKey) => {
    el.confirmProcessSelect.value = routeKey;
    const overridden = predicted !== "unknown" && routeKey !== predicted;
    el.overrideReasonSelect.classList.toggle("hidden", !overridden);
    el.runDfmBtn.textContent = `Confirm & Run ${formatProcess(routeKey)} Agent`;
  };

  updateButtonAndReason(selected);

  el.routerOptions.querySelectorAll(".route-option").forEach((card) => {
    card.addEventListener("click", () => {
      const routeKey = card.dataset.route;
      el.routerOptions.querySelectorAll(".route-option").forEach((c) => c.classList.remove("selected"));
      card.classList.add("selected");
      updateButtonAndReason(routeKey);
    });
  });
}

function showBanner(savedToSupabase, note) {
  el.persistenceBanner.classList.remove("hidden", "banner-ok", "banner-warn");
  el.persistenceBanner.classList.add(savedToSupabase ? "banner-ok" : "banner-warn");
  el.persistenceBanner.textContent = note;
}

function renderScanResult(scan) {
  state.currentScan = scan;
  state.activeCategory = "all";
  state.searchQuery = "";
  state.selectedBlockId = null;
  state.selectedFindingId = null;
  state.currentPageNum = scan.pages.length ? scan.pages[0].page_number : 1;
  el.blockSearchInput.value = "";

  setPipelineStage(state.currentDfm ? "dfm_done" : "ocr_done");
  showBanner(scan.saved_to_supabase, scan.persistence_note);

  const d = scan.drawing;
  const blocks = scan.blocks || [];
  const pages = scan.pages || [];
  const avgConf = blocks.length
    ? Math.round((blocks.reduce((a, b) => a + (b.confidence || 0), 0) / blocks.length) * 100)
    : 0;

  // KPI strip
  el.kpiStrip.classList.remove("hidden");
  el.kpiBlocks.textContent = String(d.ocr_block_count);
  el.kpiConfidence.textContent = `Avg OCR confidence: ${avgConf}%`;
  el.kpiProcess.textContent = formatProcess(d.confirmed_process || d.predicted_process);
  el.kpiProcessConf.textContent = d.confirmed_process
    ? "Confirmed routing"
    : `${Math.round((d.process_confidence || 0) * 100)}% keyword confidence`;

  const findingsCount = state.currentDfm ? (state.currentDfm.findings || []).length : null;
  el.kpiFindings.textContent = findingsCount === null ? "Pending" : String(findingsCount);
  el.kpiFindingsSub.textContent =
    findingsCount === null
      ? "Click Confirm & Run M17 Agent"
      : `${state.currentDfm.severity_counts?.critical || 0} critical • ${state.currentDfm.severity_counts?.warning || 0} warn`;

  el.kpiSupabaseStatus.textContent = scan.saved_to_supabase ? "Synced" : "Fallback";
  el.kpiSupabaseCounts.textContent = `1 dwg • ${pages.length}p • ${blocks.length} ocr • ${findingsCount ?? 0} dfm`;

  // Viewer metadata
  el.drawingTitle.textContent = d.filename;
  el.drawingMeta.textContent = `Drawing UUID: ${d.id} • Tenant: ${d.tenant_id}`;
  el.blockCountBadge.textContent = `${d.ocr_block_count} blocks`;
  el.rawTextBox.textContent = d.raw_ocr_text || "(No text detected)";

  if (pages.length > 1) {
    el.pageSelect.innerHTML = pages.map((p) => `<option value="${p.page_number}">Page ${p.page_number}</option>`).join("");
    el.pageSelect.value = String(state.currentPageNum);
    el.pageSelect.classList.remove("hidden");
  } else {
    el.pageSelect.classList.add("hidden");
  }

  renderProcessRouter(d);

  renderDfmResults();
  renderSupabaseInspector(scan);
  renderExtractedSummary(blocks);
  renderCategoryChips(scan.category_counts || {});
  renderCurrentPage();
  renderBlocksTable();
}

function renderDfmResults() {
  const dfm = state.currentDfm;
  if (!dfm) {
    el.dfmEmpty.classList.remove("hidden");
    el.dfmResultsWrap.classList.add("hidden");
    return;
  }

  el.dfmEmpty.classList.add("hidden");
  el.dfmResultsWrap.classList.remove("hidden");

  const findings = dfm.findings || [];
  const counts = dfm.severity_counts || {};
  const crit = counts.critical || 0;
  const warn = counts.warning || 0;
  const rev = counts.review || 0;

  el.kpiFindings.textContent = String(findings.length);
  el.kpiFindingsSub.textContent = `${crit} critical • ${warn} warning • ${rev} review`;
  if (state.currentScan) {
    el.kpiSupabaseCounts.textContent = `1 dwg • ${state.currentScan.pages.length}p • ${state.currentScan.blocks.length} ocr • ${findings.length} dfm`;
  }

  el.dfmSeverityStrip.innerHTML = `
    <div class="sev-box sev-critical"><strong>${crit}</strong><span>Critical</span></div>
    <div class="sev-box sev-warning"><strong>${warn}</strong><span>Warning</span></div>
    <div class="sev-box sev-review"><strong>${rev}</strong><span>Review</span></div>
  `;

  const geo = (dfm.geometry_summary && dfm.geometry_summary[0]) || {};
  const sm = dfm.sheet_metal_inspection || null;
  let smBannerHtml = "";
  if (sm) {
    const interp = sm.drawing_interpretation || {};
    const mcp = sm.mcp_status || {};
    const mcpLabel = mcp.connected ? `FreeCAD MCP: ${escapeHtml(mcp.document_name || "Connected")}` : "FreeCAD MCP: Fallback (OCR + OpenCV + Shapely)";
    const conflictsHtml = (sm.conflicts || []).length
      ? `<div class="sm-conflict-box">Conflict Alert: ${escapeHtml(sm.conflicts.join(" | "))}</div>`
      : "";
    smBannerHtml = `
      <div class="sm-inspection-banner">
        <div class="sm-inspection-top">
          <div>
            <strong>Sheet Metal Intelligence</strong>
            <span class="pill pill-blue" style="margin-left:6px;">${mcpLabel}</span>
          </div>
          <span class="verdict-pill verdict-${escapeHtml(sm.final_inspection_verdict || "NOT_EVALUABLE")}">
            Verdict: ${escapeHtml(sm.final_inspection_verdict || "NOT_EVALUABLE")}
          </span>
        </div>
        <div class="sm-inspection-meta">
          <span>Material: <b>${escapeHtml(interp.material || "Unspecified")}</b></span>
          <span>Thickness: <b>${interp.thickness_mm != null ? `${interp.thickness_mm} mm` : "Missing"}</b></span>
          <span>Bend R: <b>${interp.bend_radius_mm != null ? `R${interp.bend_radius_mm} mm` : "Missing"}</b></span>
          <span>Features: <b>${(sm.detected_sheet_metal_features || []).length}</b></span>
        </div>
        ${conflictsHtml}
      </div>`;
  }

  el.dfmGeometryCard.innerHTML = `
    ${smBannerHtml}
    <strong>${escapeHtml(dfm.agent_name)}</strong> &bull;
    Part contours: <b>${geo.part_contours ?? 0}</b> &bull;
    Holes: <b>${geo.holes_detected ?? 0}</b> &bull;
    Pockets: <b>${geo.pockets_detected ?? 0}</b> &bull;
    Bend lines: <b>${geo.bend_lines_detected ?? 0}</b> &bull;
    Scale: <code>${geo.mm_per_px ?? "-"} mm/px</code> (${escapeHtml(geo.scale_source || "-")})
  `;

  if (sm && Array.isArray(sm.dfm_rule_findings) && sm.dfm_rule_findings.length) {
    const activeVerdict = state.smVerdictFilter || "ALL";
    const countsByV = { ALL: sm.dfm_rule_findings.length, FAIL: 0, REVIEW: 0, PASS: 0, NOT_EVALUABLE: 0 };
    sm.dfm_rule_findings.forEach((r) => {
      countsByV[r.verdict] = (countsByV[r.verdict] || 0) + 1;
    });
    const chipsHtml = Object.entries(countsByV)
      .map(
        ([v, n]) =>
          `<button class="chip ${activeVerdict === v ? "active" : ""}" data-verdict="${v}">${v} (${n})</button>`
      )
      .join("");
    const visibleRules = sm.dfm_rule_findings.filter(
      (r) => activeVerdict === "ALL" || r.verdict === activeVerdict
    );
    el.dfmEvalList.innerHTML = `
      <div class="sm-verdict-filters">${chipsHtml}</div>
      ${visibleRules
        .map(
          (r) => `
          <div class="eval-row">
            <div>
              <code>${escapeHtml(r.rule_id)}</code> <strong>${escapeHtml(r.rule_name || r.rule_id)}</strong>
              <span class="muted">(${escapeHtml(r.feature_id)} &bull; ${escapeHtml(r.measurement_source)})</span>
              <div class="muted">${escapeHtml(r.explanation)}</div>
            </div>
            <span class="verdict-pill verdict-${escapeHtml(r.verdict)}">${escapeHtml(r.verdict)}</span>
          </div>`
        )
        .join("")}`;

    el.dfmEvalList.querySelectorAll(".chip[data-verdict]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.smVerdictFilter = btn.dataset.verdict;
        renderDfmResults();
      });
    });
  } else {
    el.dfmEvalList.innerHTML = (dfm.evaluations || [])
      .map(
        (ev) => `
        <div class="eval-row">
          <div>
            <code>${escapeHtml(ev.rule_code)}</code> <strong>${escapeHtml(ev.title)}</strong>
            <div class="muted">${escapeHtml(ev.details)}</div>
          </div>
          <span class="pill ${ev.status === "passed" ? "pill-ok" : "pill-danger"}">
            ${ev.status === "passed" ? "PASS" : "FLAGGED"}
          </span>
        </div>`
      )
      .join("");
  }

  if (!findings.length) {
    el.dfmFindingsList.innerHTML = '<div class="banner banner-ok">All M17 manufacturability checks passed with zero open findings.</div>';
    return;
  }

  el.dfmFindingsList.innerHTML = findings
    .map(
      (f, idx) => `
      <div class="finding-card sev-${f.severity} ${state.selectedFindingId === f.id ? "active" : ""}" data-finding-id="${f.id}">
        <div class="finding-head">
          <div class="finding-title">#${idx + 1} ${escapeHtml(f.rule_code)} — ${escapeHtml(f.title || f.rule_code)}</div>
          <span class="pill ${severityPillClass(f.severity)}">${escapeHtml(f.severity.toUpperCase())}</span>
        </div>
        <div class="finding-metrics">
          Measured: ${f.measured_value ?? "-"} ${escapeHtml(f.unit || "")} | Limit: ${f.threshold_limit ?? "-"} ${escapeHtml(f.unit || "")} | Page ${f.page_number}
        </div>
        <div class="finding-advice">${escapeHtml(f.ai_advice)}</div>
        <div class="finding-actions">
          <span class="muted">Status: <strong>${escapeHtml(f.status)}</strong></span>
          <div>
            <button class="btn-link resolve-btn" data-id="${f.id}" data-status="${f.status === "resolved" ? "open" : "resolved"}">
              ${f.status === "resolved" ? "Reopen" : "Mark Resolved"}
            </button>
          </div>
        </div>
      </div>`
    )
    .join("");

  el.dfmFindingsList.querySelectorAll(".finding-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.classList.contains("resolve-btn")) return;
      state.selectedFindingId = card.dataset.findingId;
      renderDfmResults();
      renderOverlayBoxes();
    });
  });

  el.dfmFindingsList.querySelectorAll(".resolve-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const fid = btn.dataset.id;
      const nextStatus = btn.dataset.status;
      const res = await fetch(`/api/m17/findings/${fid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (res.ok) {
        const updated = await res.json();
        const target = state.currentDfm.findings.find((item) => item.id === fid);
        if (target) target.status = updated.status;
        renderDfmResults();
      }
    });
  });
}

function renderSupabaseInspector(scan) {
  el.supabaseEmpty.classList.add("hidden");
  el.supabaseInspector.classList.remove("hidden");

  const receipt = scan.supabase_receipt || { target_url: "-", tables_written: {} };
  const d = scan.drawing;
  const pages = scan.pages || [];
  const blocks = scan.blocks || [];
  const findingsCount = state.currentDfm ? (state.currentDfm.findings || []).length : 0;

  el.sbSyncPill.textContent = scan.saved_to_supabase ? "Live Supabase Postgres" : "Local Fallback Mode";
  el.sbSyncPill.className = `pill ${scan.saved_to_supabase ? "pill-ok" : "pill-warn"}`;
  el.sbProjectUrl.textContent = receipt.target_url || "-";
  el.sbVerifyMsg.textContent = scan.persistence_note;

  const counts = receipt.tables_written || {};
  el.sbTableCards.innerHTML = [
    ["m17_drawings", counts.m17_drawings ?? 1],
    ["m17_drawing_pages", counts.m17_drawing_pages ?? pages.length],
    ["m17_ocr_blocks", counts.m17_ocr_blocks ?? blocks.length],
    ["m17_dfm_findings", findingsCount],
    ["ocr_blocks.title_block", counts["ocr_blocks.title_block"] ?? (scan.mapped_blocks?.title_block?.length || 0)],
    ["ocr_blocks.notes_block", counts["ocr_blocks.notes_block"] ?? (scan.mapped_blocks?.notes_block?.length || 0)],
    ["ocr_blocks.dimension_block", counts["ocr_blocks.dimension_block"] ?? (scan.mapped_blocks?.dimension_block?.length || 0)],
    ["ocr_blocks.material_finish_block", counts["ocr_blocks.material_finish_block"] ?? (scan.mapped_blocks?.material_finish_block?.length || 0)],
  ]
    .map(
      ([tbl, n]) => `
      <div class="sb-table-card">
        <div class="sb-table-name">${tbl}</div>
        <div class="sb-table-count">${n} row${n === 1 ? "" : "s"}</div>
      </div>`
    )
    .join("");

  const mapped = scan.mapped_blocks || {};
  const mappedSections = [
    ["title_block", "Title Block (ocr_blocks.title_block)"],
    ["notes_block", "Notes Block (ocr_blocks.notes_block)"],
    ["dimension_block", "Dimensions & Threads (ocr_blocks.dimension_block)"],
    ["gdt_block", "GD&T Frames (ocr_blocks.gdt_block)"],
    ["material_finish_block", "Material & Finish (ocr_blocks.material_finish_block)"],
  ];
  el.sbMappedTables.innerHTML = mappedSections
    .map(([tbl, label]) => {
      const rows = mapped[tbl] || [];
      if (!rows.length) {
        return `<div class="summary-card"><h3>${label}: 0 rows</h3><div class="muted">No rows mapped for this drawing.</div></div>`;
      }
      const preview = rows
        .slice(0, 6)
        .map((r) => {
          const validBadge = r.is_valid === false ? "INVALID" : "VALID";
          const summary =
            r.part_number || r.drawing_number
              ? `Part: ${r.part_number || "-"} | Dwg: ${r.drawing_number || "-"} | Rev: ${r.revision_details || "-"} | Units: ${r.units || "-"}`
              : r.note_text || r.raw_text || JSON.stringify(r);
          return `<div class="summary-tag">[${validBadge}] ${escapeHtml(summary)}</div>`;
        })
        .join("");
      return `<div class="summary-card"><h3>${label}: ${rows.length} row${rows.length === 1 ? "" : "s"}</h3><div class="summary-tags">${preview}</div></div>`;
    })
    .join("");

  const kvEntries = [
    ["id", d.id],
    ["tenant_id", d.tenant_id],
    ["filename", d.filename],
    ["status", d.status],
    ["predicted_process", `${d.predicted_process} (${Math.round((d.process_confidence || 0) * 100)}%)`],
    ["confirmed_process", d.confirmed_process || "null (pending)"],
    ["ocr_engine", d.ocr_engine],
    ["processing_ms", `${d.processing_ms ?? 0} ms`],
  ];
  el.sbDrawingKv.innerHTML = kvEntries
    .map(
      ([k, v]) => `
      <div class="kv-item">
        <div class="kv-key">${escapeHtml(k)}</div>
        <div class="kv-val">${escapeHtml(v)}</div>
      </div>`
    )
    .join("");

  el.sbPagesTbody.innerHTML = pages
    .map(
      (p) => `
      <tr>
        <td>${p.page_number}</td>
        <td><code>${escapeHtml((p.id || "").slice(0, 8))}...</code></td>
        <td>${p.width_px} &times; ${p.height_px}</td>
        <td>${p.dpi}</td>
        <td>${p.skew_angle_deg}&deg;</td>
        <td>${p.is_vector_pdf ? "Yes" : "No"}</td>
      </tr>`
    )
    .join("");

  el.sbBlocksTbody.innerHTML = blocks
    .map(
      (b) => `
      <tr class="${state.selectedBlockId === b.id ? "active" : ""}" data-block-id="${b.id}">
        <td><code>${escapeHtml((b.id || "").slice(0, 8))}...</code></td>
        <td><span class="cat-badge cat-${b.category}">${escapeHtml(b.category)}</span></td>
        <td>${escapeHtml(b.text)}</td>
        <td><code>(${Math.round(b.bbox_x)}, ${Math.round(b.bbox_y)}, ${Math.round(b.bbox_w)}, ${Math.round(b.bbox_h)})</code></td>
        <td><code>${escapeHtml(Object.keys(b.parsed_metadata || {}).length ? JSON.stringify(b.parsed_metadata) : "{}")}</code></td>
      </tr>`
    )
    .join("");

  el.sbBlocksTbody.querySelectorAll("tr[data-block-id]").forEach((row) => {
    row.addEventListener("click", () => selectBlockById(row.dataset.blockId));
  });

  el.sbRawJson.textContent = JSON.stringify(
    {
      m17_drawings: d,
      m17_drawing_pages: pages,
      m17_ocr_blocks_sample: blocks.slice(0, 8),
      m17_dfm_findings: state.currentDfm?.findings || [],
    },
    null,
    2
  );
}

function renderExtractedSummary(blocks) {
  if (!blocks.length) {
    el.summaryGrid.innerHTML = '<div class="empty-state">No OCR blocks detected.</div>';
    return;
  }

  const groups = [
    { title: "Title Block & Metadata", cats: ["title_block"] },
    { title: "Material & Surface Finish", cats: ["material", "surface_finish"] },
    { title: "Dimensions, Tolerances & Threads", cats: ["dimension", "tolerance", "thread"] },
    { title: "GD&T & Engineering Notes", cats: ["gdt", "note", "general"] },
  ];

  el.summaryGrid.innerHTML = groups
    .map((g) => {
      const items = blocks.filter((b) => g.cats.includes(b.category));
      if (!items.length) return "";
      return `
        <div class="summary-card">
          <h3>${escapeHtml(g.title)} (${items.length})</h3>
          <div class="summary-tags">
            ${items
              .map(
                (b) =>
                  `<span class="summary-tag" title="Confidence ${Math.round((b.confidence || 0) * 100)}%">${escapeHtml(b.text)}</span>`
              )
              .join("")}
          </div>
        </div>`;
    })
    .filter(Boolean)
    .join("");
}

function renderCategoryChips(counts) {
  const entries = Object.entries(counts);
  const total = entries.reduce((acc, [, n]) => acc + n, 0);
  const chips = [
    `<button class="chip ${state.activeCategory === "all" ? "active" : ""}" data-cat="all">All (${total})</button>`,
    ...entries.map(
      ([cat, n]) =>
        `<button class="chip ${state.activeCategory === cat ? "active" : ""}" data-cat="${cat}">${cat} (${n})</button>`
    ),
  ];
  el.categoryChips.innerHTML = chips.join("");
  el.categoryChips.querySelectorAll(".chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeCategory = btn.dataset.cat;
      renderCategoryChips(counts);
      renderOverlayBoxes();
      renderBlocksTable();
    });
  });
}

function getFilteredPageBlocks() {
  if (!state.currentScan) return [];
  const q = state.searchQuery.trim().toLowerCase();
  return (state.currentScan.blocks || []).filter((b) => {
    if (b.page_number !== state.currentPageNum) return false;
    if (state.activeCategory !== "all" && b.category !== state.activeCategory) return false;
    if (q && !b.text.toLowerCase().includes(q) && !b.category.toLowerCase().includes(q)) return false;
    return true;
  });
}

function applyZoom() {
  if (state.zoomMode === "fit") {
    el.canvasWrapper.style.width = "100%";
    el.zoomLabel.textContent = "Fit";
  } else {
    el.canvasWrapper.style.width = `${Math.round(state.zoomMode * 100)}%`;
    el.zoomLabel.textContent = `${Math.round(state.zoomMode * 100)}%`;
  }
}

function renderCurrentPage() {
  const scan = state.currentScan;
  if (!scan || !scan.pages.length) return;
  const page = scan.pages.find((p) => p.page_number === state.currentPageNum) || scan.pages[0];

  el.canvasEmpty.classList.add("hidden");
  el.canvasWrapper.classList.remove("hidden");
  el.pageImage.src = page.preprocessed_image_url || `/uploads/${scan.drawing.id}/page_${page.page_number}.png`;
  el.overlaySvg.setAttribute("viewBox", `0 0 ${page.width_px} ${page.height_px}`);
  applyZoom();
  renderOverlayBoxes();
}

function selectBlockById(blockId) {
  state.selectedBlockId = blockId;
  renderOverlayBoxes();
  renderBlocksTable();
  if (state.currentScan) renderSupabaseInspector(state.currentScan);
}

function renderOverlayBoxes() {
  const layers = [];

  if (el.toggleBoxes.checked) {
    const blocks = getFilteredPageBlocks();
    layers.push(
      blocks
        .map((b) => {
          const isActive = state.selectedBlockId === b.id ? "active" : "";
          return `<rect class="ocr-rect cat-${b.category} ${isActive}"
            data-block-id="${b.id}"
            x="${b.bbox_x}" y="${b.bbox_y}" width="${b.bbox_w}" height="${b.bbox_h}">
            <title>${escapeHtml(b.text)} (${Math.round((b.confidence || 0) * 100)}%)</title>
          </rect>`;
        })
        .join("")
    );
  }

  if (el.toggleRedlines.checked && state.currentDfm) {
    const pageFindings = (state.currentDfm.findings || []).filter(
      (f) => f.page_number === state.currentPageNum
    );
    layers.push(
      pageFindings
        .map((f, idx) => {
          const bb = f.bbox || {};
          const x = Number(bb.x || 0);
          const y = Number(bb.y || 0);
          const w = Number(bb.w || 60);
          const h = Number(bb.h || 40);
          const isActive = state.selectedFindingId === f.id ? "active" : "";
          const tagY = Math.max(2, y - 28);
          return `
            <g class="redline-group" data-finding-id="${f.id}">
              <rect class="redline-rect sev-${f.severity} ${isActive}" x="${x}" y="${y}" width="${w}" height="${h}">
                <title>#${idx + 1} ${escapeHtml(f.rule_code)}: ${escapeHtml(f.ai_advice)}</title>
              </rect>
              <rect class="redline-tag-bg sev-${f.severity}" x="${x}" y="${tagY}" width="128" height="26" rx="4" />
              <text class="redline-tag-text" x="${x + 8}" y="${tagY + 19}">#${idx + 1} ${escapeHtml(f.rule_code)}</text>
            </g>`;
        })
        .join("")
    );
  }

  el.overlaySvg.innerHTML = layers.join("");

  el.overlaySvg.querySelectorAll(".ocr-rect").forEach((rect) => {
    rect.addEventListener("click", () => selectBlockById(rect.dataset.blockId));
  });
  el.overlaySvg.querySelectorAll(".redline-group").forEach((grp) => {
    grp.addEventListener("click", () => {
      state.selectedFindingId = grp.dataset.findingId;
      renderDfmResults();
      renderOverlayBoxes();
      activateTab("dfm");
    });
  });
}

function renderBlocksTable() {
  const blocks = getFilteredPageBlocks();
  if (!blocks.length) {
    el.blocksTbody.innerHTML = '<tr><td colspan="5" class="empty-state">No matching OCR blocks on this page.</td></tr>';
    return;
  }

  el.blocksTbody.innerHTML = blocks
    .map(
      (b, idx) => `
      <tr class="${state.selectedBlockId === b.id ? "active" : ""}" data-block-id="${b.id}">
        <td>${idx + 1}</td>
        <td><span class="cat-badge cat-${b.category}">${escapeHtml(b.category)}</span></td>
        <td>${escapeHtml(b.text)}</td>
        <td>${Math.round((b.confidence || 0) * 100)}%</td>
        <td>${escapeHtml(b.source_type)}</td>
      </tr>`
    )
    .join("");

  el.blocksTbody.querySelectorAll("tr[data-block-id]").forEach((row) => {
    row.addEventListener("click", () => selectBlockById(row.dataset.blockId));
  });
}

function severityPillClass(sev) {
  if (sev === "critical") return "pill-danger";
  if (sev === "warning") return "pill-warn";
  return "pill-blue";
}

function formatProcess(value) {
  const labels = {
    cnc_machining: "CNC Machining",
    sheet_metal: "Sheet Metal",
    casting_forging: "Casting / Forging",
    unknown: "Unknown",
  };
  return labels[value] || value;
}

function formatShortDate(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Event wiring
el.browseBtn.addEventListener("click", () => el.fileInput.click());
el.fileInput.addEventListener("change", (e) => {
  if (e.target.files && e.target.files[0]) {
    uploadAndScan(e.target.files[0]);
    e.target.value = "";
  }
});

el.dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  el.dropZone.classList.add("dragover");
});
el.dropZone.addEventListener("dragleave", () => el.dropZone.classList.remove("dragover"));
el.dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  el.dropZone.classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files[0]) {
    uploadAndScan(e.dataTransfer.files[0]);
  }
});

el.sampleBtn.addEventListener("click", runSampleScan);
el.refreshHistoryBtn.addEventListener("click", () => loadHistory(false));
el.toggleBoxes.addEventListener("change", renderOverlayBoxes);
el.toggleRedlines.addEventListener("change", renderOverlayBoxes);
el.pageSelect.addEventListener("change", (e) => {
  state.currentPageNum = Number(e.target.value);
  state.selectedBlockId = null;
  state.selectedFindingId = null;
  renderCurrentPage();
  renderBlocksTable();
});

el.zoomInBtn.addEventListener("click", () => {
  const cur = state.zoomMode === "fit" ? 1.0 : state.zoomMode;
  state.zoomMode = Math.min(2.5, Number((cur + 0.25).toFixed(2)));
  applyZoom();
});
el.zoomOutBtn.addEventListener("click", () => {
  const cur = state.zoomMode === "fit" ? 1.0 : state.zoomMode;
  state.zoomMode = Math.max(0.5, Number((cur - 0.25).toFixed(2)));
  applyZoom();
});
el.zoomFitBtn.addEventListener("click", () => {
  state.zoomMode = "fit";
  applyZoom();
});

el.blockSearchInput.addEventListener("input", (e) => {
  state.searchQuery = e.target.value;
  renderOverlayBoxes();
  renderBlocksTable();
});

el.runDfmBtn.addEventListener("click", runDfmCheck);

el.exportPdfBtn.addEventListener("click", () => {
  if (!state.currentScan) return;
  window.open(`/api/m17/drawings/${state.currentScan.drawing.id}/report?format=pdf`, "_blank");
});
el.exportCsvBtn.addEventListener("click", () => {
  if (!state.currentScan) return;
  window.open(`/api/m17/drawings/${state.currentScan.drawing.id}/report?format=csv`, "_blank");
});

el.verifySupabaseBtn.addEventListener("click", async () => {
  if (!state.currentScan) return;
  el.verifySupabaseBtn.disabled = true;
  el.verifySupabaseBtn.textContent = "Querying Supabase...";
  try {
    const res = await fetch(`/api/m17/drawings/${state.currentScan.drawing.id}/verify`);
    const v = await res.json();
    el.sbVerifyMsg.textContent = v.message;
    el.sbSyncPill.textContent = v.verified ? "Live Query Verified" : "Verification Failed";
    el.sbSyncPill.className = `pill ${v.verified ? "pill-ok" : "pill-warn"}`;
  } finally {
    el.verifySupabaseBtn.disabled = false;
    el.verifySupabaseBtn.textContent = "Verify Live in Supabase";
  }
});

el.toggleJsonBtn.addEventListener("click", () => {
  const hidden = el.sbRawJson.classList.toggle("hidden");
  el.toggleJsonBtn.textContent = hidden ? "Show JSON Payload" : "Hide JSON Payload";
});

el.copyDrawingIdBtn.addEventListener("click", async () => {
  if (!state.currentScan) return;
  await navigator.clipboard.writeText(state.currentScan.drawing.id);
  el.copyDrawingIdBtn.textContent = "Copied!";
  setTimeout(() => { el.copyDrawingIdBtn.textContent = "Copy ID"; }, 1200);
});

el.copyRawTextBtn.addEventListener("click", async () => {
  await navigator.clipboard.writeText(el.rawTextBox.textContent);
  el.copyRawTextBtn.textContent = "Copied!";
  setTimeout(() => { el.copyRawTextBtn.textContent = "Copy Raw Text"; }, 1200);
});

el.saveRuleBtn.addEventListener("click", saveManualRule);

document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => activateTab(tab.dataset.tab));
});

checkHealth();
loadDfmRules();
loadHistory(true);
