"use strict";

/* ===================== Theme ===================== */
const THEME_KEY = "chatbot-eval-theme";

function initTheme() {
  const saved = safeGet(THEME_KEY);
  if (saved === "light" || saved === "dark") {
    document.documentElement.setAttribute("data-theme", saved);
  }
}

function toggleTheme() {
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const current = document.documentElement.getAttribute("data-theme") || (prefersDark ? "dark" : "light");
  const next = current === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", next);
  safeSet(THEME_KEY, next);
}

document.getElementById("theme-toggle").addEventListener("click", toggleTheme);
initTheme();

/* ===================== Storage helpers (private window / blocked storage safe) ===================== */
function safeGet(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}
function safeSet(key, value) {
  try { localStorage.setItem(key, value); } catch { /* ignore */ }
}

/* ===================== Target settings (per-browser, never sent to this server) =====================
 * Generic "which assistant/site to test" settings, shared by the Ask a Question
 * and Check an Answer tabs. Saved only in this browser's localStorage, exactly
 * like the existing Access Key field - never written to this app's own server.
 */
const TARGET_SETTINGS_KEY = "chatbot-eval-target-settings";

function getTargetSettings() {
  try {
    const raw = safeGet(TARGET_SETTINGS_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return {
      backendMode: parsed.backendMode === "pwa" ? "pwa" : "direct",
      baseUrl: typeof parsed.baseUrl === "string" ? parsed.baseUrl : "",
      loginEmail: typeof parsed.loginEmail === "string" ? parsed.loginEmail : "",
      loginPassword: typeof parsed.loginPassword === "string" ? parsed.loginPassword : "",
      otp: typeof parsed.otp === "string" ? parsed.otp : "",
    };
  } catch {
    return { backendMode: "direct", baseUrl: "", loginEmail: "", loginPassword: "", otp: "" };
  }
}

function saveTargetSettings(settings) {
  safeSet(TARGET_SETTINGS_KEY, JSON.stringify(settings));
}

/** Add backend_mode / pwa_* fields to a request body when "Login with an account" is selected. */
function applyTargetSettings(body) {
  const settings = getTargetSettings();
  if (settings.backendMode !== "pwa") return body;
  body.backend_mode = "pwa";
  body.pwa_base_url = settings.baseUrl;
  body.pwa_login_email = settings.loginEmail;
  body.pwa_login_password = settings.loginPassword;
  body.pwa_otp = settings.otp;
  return body;
}

/* ===================== Nav / tabs ===================== */
const tabButtons = document.querySelectorAll(".tabs__btn");
const views = {
  tester: document.getElementById("view-tester"),
  runeval: document.getElementById("view-runeval"),
  dashboard: document.getElementById("view-dashboard"),
  settings: document.getElementById("view-settings"),
};
let dashboardLoaded = false;
let runEvalCasesLoaded = false;

function switchToView(target) {
  tabButtons.forEach((b) => {
    const active = b.dataset.view === target;
    b.classList.toggle("is-active", active);
    b.setAttribute("aria-selected", String(active));
  });
  Object.entries(views).forEach(([name, el]) => {
    el.hidden = name !== target;
    el.classList.toggle("is-active", name === target);
  });
  if (target === "dashboard" && !dashboardLoaded) {
    dashboardLoaded = true;
    loadDashboard();
  }
  if (target === "runeval" && !runEvalCasesLoaded) {
    runEvalCasesLoaded = true;
    loadRunEvalTestCases();
  }
}

tabButtons.forEach((btn) => {
  btn.addEventListener("click", () => switchToView(btn.dataset.view));
});

/* ===================== Backend health status ===================== */
const statusPill = document.getElementById("status-pill");
const statusLabel = statusPill.querySelector(".status-pill__label");
const statusPopover = document.getElementById("status-popover");
const popoverDot = document.getElementById("popover-dot");
const popoverHeadline = document.getElementById("popover-headline");
const popoverDetails = document.getElementById("popover-details");
const popoverErrorHint = document.getElementById("popover-error-hint");

function formatUptime(seconds) {
  if (typeof seconds !== "number" || seconds < 0) return "-";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${s}s`;
  return `${s}s`;
}

function renderDatasetCell(id, available) {
  const el = document.getElementById(id);
  el.textContent = available ? "Available" : "Not generated";
  el.classList.toggle("is-good", available === true);
  el.classList.toggle("is-bad", available === false);
}

let lastHealth = null;

async function checkHealth() {
  try {
    const res = await fetch("/health", { cache: "no-store" });
    if (!res.ok) throw new Error("bad status");
    const data = await res.json();
    lastHealth = data;

    statusPill.classList.remove("is-offline");
    statusPill.classList.add("is-online");
    statusLabel.textContent = "Server Online";

    statusPopover.classList.remove("is-offline");
    statusPopover.classList.add("is-online");
    popoverHeadline.textContent = `Server Online · ${data.provider || "unknown AI engine"}`;
    document.getElementById("popover-provider").textContent = data.provider || "-";
    document.getElementById("popover-model").textContent = data.model || "-";
    document.getElementById("popover-uptime").textContent = formatUptime(data.uptime_seconds);
    document.getElementById("popover-version").textContent = data.version ? `v${data.version}` : "-";
    renderDatasetCell("popover-results", data.results_available);
    renderDatasetCell("popover-scores", data.scores_available);
    popoverDetails.hidden = false;
    popoverErrorHint.hidden = true;
  } catch {
    lastHealth = null;
    statusPill.classList.remove("is-online");
    statusPill.classList.add("is-offline");
    statusLabel.textContent = "Server Offline";

    statusPopover.classList.remove("is-online");
    statusPopover.classList.add("is-offline");
    popoverHeadline.textContent = "Server Offline";
    popoverDetails.hidden = true;
    popoverErrorHint.hidden = false;
  }
}

function setPopoverOpen(open) {
  statusPopover.hidden = !open;
  statusPill.setAttribute("aria-expanded", String(open));
}

statusPill.addEventListener("click", () => {
  const open = statusPill.getAttribute("aria-expanded") === "true";
  setPopoverOpen(!open);
  if (!open) checkHealth();
});
document.addEventListener("click", (event) => {
  if (!statusPopover.hidden && !event.target.closest(".status-wrap")) setPopoverOpen(false);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !statusPopover.hidden) {
    setPopoverOpen(false);
    statusPill.focus();
  }
});

checkHealth();
setInterval(checkHealth, 30000);

/* ===================== API Tester ===================== */
const TOKEN_KEY = "chatbot-eval-token";
const API_URL_KEY = "chatbot-eval-tester-api-url";
const DEFAULT_ENDPOINT = "/v1/query";

const testerApiUrlInput = document.getElementById("tester-api-url");
const testerApiUrlSaveBtn = document.getElementById("tester-api-url-save");
const testerApiUrlStatus = document.getElementById("tester-api-url-status");
const testerEndpointLabel = document.getElementById("tester-endpoint-label");

function currentTesterEndpoint() {
  return safeGet(API_URL_KEY) || DEFAULT_ENDPOINT;
}

function renderTesterEndpoint() {
  const endpoint = currentTesterEndpoint();
  testerEndpointLabel.textContent =
    endpoint === DEFAULT_ENDPOINT
      ? "Currently testing: this app's own built-in assistant."
      : `Currently testing: ${endpoint}`;
}

function setTesterUrlStatus(state) {
  if (state === "saved") {
    testerApiUrlStatus.textContent = "Saved.";
    testerApiUrlStatus.className = "field__note-status is-saved";
  } else if (state === "unsaved") {
    testerApiUrlStatus.textContent = "Unsaved changes - click the check to save.";
    testerApiUrlStatus.className = "field__note-status is-unsaved";
  } else {
    testerApiUrlStatus.textContent = "";
    testerApiUrlStatus.className = "field__note-status";
  }
}

testerApiUrlInput.value = safeGet(API_URL_KEY) || "";
renderTesterEndpoint();

testerApiUrlInput.addEventListener("input", () => setTesterUrlStatus("unsaved"));

function saveTesterApiUrl() {
  const value = testerApiUrlInput.value.trim();
  safeSet(API_URL_KEY, value);
  renderTesterEndpoint();
  setTesterUrlStatus("saved");
}
testerApiUrlSaveBtn.addEventListener("click", saveTesterApiUrl);
testerApiUrlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    saveTesterApiUrl();
  }
});

const tokenInput = document.getElementById("token-input");
const tokenToggle = document.getElementById("token-toggle");
const form = document.getElementById("tester-form");
const submitBtn = document.getElementById("submit-btn");
const questionInput = document.getElementById("question-input");
const questionError = document.getElementById("question-error");
const intentInput = document.getElementById("intent-input");
const systemPromptInput = document.getElementById("system-prompt-input");

const resultEmpty = document.getElementById("result-empty");
const resultLoading = document.getElementById("result-loading");
const resultError = document.getElementById("result-error");
const resultErrorText = document.getElementById("result-error-text");
const resultBody = document.getElementById("result-body");
const resultModel = document.getElementById("result-model");
const resultContextCount = document.getElementById("result-context-count");
const resultAnswer = document.getElementById("result-answer");
const resultContexts = document.getElementById("result-contexts");

const savedToken = safeGet(TOKEN_KEY);
if (savedToken) tokenInput.value = savedToken;
tokenInput.addEventListener("change", () => safeSet(TOKEN_KEY, tokenInput.value));

tokenToggle.addEventListener("click", () => {
  const visible = tokenInput.getAttribute("data-visible") === "true";
  tokenInput.setAttribute("data-visible", String(!visible));
  tokenInput.type = visible ? "password" : "text";
  tokenToggle.setAttribute("aria-label", visible ? "Show token" : "Hide token");
});

function setResultState(state) {
  resultEmpty.hidden = state !== "empty";
  resultLoading.hidden = state !== "loading";
  resultError.hidden = state !== "error";
  resultBody.hidden = state !== "body";
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const question = questionInput.value.trim();
  const hasQuestion = question.length > 0;
  questionError.hidden = hasQuestion;
  questionInput.setAttribute("aria-invalid", String(!hasQuestion));
  if (!hasQuestion) {
    questionInput.focus();
    return;
  }

  const token = tokenInput.value.trim();
  const intent = intentInput.value;
  const systemPrompt = systemPromptInput.value.trim();
  const endpoint = currentTesterEndpoint();

  submitBtn.classList.add("is-loading");
  submitBtn.disabled = true;
  setResultState("loading");

  try {
    // Always goes through this server's own /v1/call-api, never straight to a
    // custom endpoint from the browser - that way a third-party API's CORS
    // policy (which we don't control) never breaks the test.
    const body = { question, intent };
    if (systemPrompt) body.system_prompt = systemPrompt;
    if (endpoint && endpoint !== DEFAULT_ENDPOINT) body.api_url = endpoint;
    if (token) body.api_token = token;
    applyTargetSettings(body);

    const res = await fetch("/v1/call-api", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (res.status === 401 || res.status === 403) {
      throw new Error("Unauthorized - check the bearer token and try again.");
    }
    if (!res.ok) {
      let detail = `Request failed (${res.status}).`;
      try {
        const errBody = await res.json();
        if (errBody && errBody.detail) detail = String(errBody.detail);
      } catch { /* ignore parse failure, keep generic detail */ }
      throw new Error(detail);
    }

    const data = await res.json();
    resultModel.textContent = data.model || "unknown model";
    const contexts = Array.isArray(data.contexts) ? data.contexts : [];
    resultContextCount.textContent = `${contexts.length} source${contexts.length === 1 ? "" : "s"}`;
    resultAnswer.textContent = data.answer || "";

    resultContexts.innerHTML = "";
    if (contexts.length === 0) {
      const empty = document.createElement("p");
      empty.className = "context-empty";
      empty.textContent = "No source documents were used for this answer (document search is not turned on yet).";
      resultContexts.appendChild(empty);
    } else {
      contexts.forEach((ctx) => {
        const div = document.createElement("div");
        div.className = "context-item";
        div.textContent = ctx;
        resultContexts.appendChild(div);
      });
    }

    setResultState("body");
  } catch (err) {
    const isNetworkError = err instanceof TypeError;
    resultErrorText.textContent = isNetworkError
      ? "Could not reach the server. Please check your connection and try again."
      : err.message || "Something went wrong.";
    setResultState("error");
  } finally {
    submitBtn.classList.remove("is-loading");
    submitBtn.disabled = false;
  }
});

/* ===================== Run Evaluation ===================== */
const runevalLoadCase = document.getElementById("runeval-load-case");
const modeApiBtn = document.getElementById("mode-api-btn");
const modeManualBtn = document.getElementById("mode-manual-btn");
const runevalApiFields = document.getElementById("runeval-api-fields");
const runevalManualFields = document.getElementById("runeval-manual-fields");
const runevalForm = document.getElementById("runeval-form");
const runevalSubmitBtn = document.getElementById("runeval-submit-btn");
const runevalQuestion = document.getElementById("runeval-question");
const runevalQuestionError = document.getElementById("runeval-question-error");
const runevalGroundTruth = document.getElementById("runeval-ground-truth");
const runevalGroundTruthError = document.getElementById("runeval-ground-truth-error");
const runevalApiUrl = document.getElementById("runeval-api-url");
const runevalApiToken = document.getElementById("runeval-api-token");
const runevalTokenToggle = document.getElementById("runeval-token-toggle");
const runevalIntent = document.getElementById("runeval-intent");
const runevalSystemPrompt = document.getElementById("runeval-system-prompt");
const runevalAnswer = document.getElementById("runeval-answer");
const runevalAnswerError = document.getElementById("runeval-answer-error");
const runevalContextsInput = document.getElementById("runeval-contexts");

const runevalEmpty = document.getElementById("runeval-empty");
const runevalLoading = document.getElementById("runeval-loading");
const runevalErrorState = document.getElementById("runeval-error");
const runevalErrorText = document.getElementById("runeval-error-text");
const runevalResultBody = document.getElementById("runeval-result-body");
const runevalSavedChip = document.getElementById("runeval-saved-chip");
const runevalModelChip = document.getElementById("runeval-model-chip");
const runevalAnswerOut = document.getElementById("runeval-answer-out");
const runevalScores = document.getElementById("runeval-scores");
const runevalWarnings = document.getElementById("runeval-warnings");
const runevalViewDashboardBtn = document.getElementById("runeval-view-dashboard-btn");

let runevalMode = "api";
let runEvalTestCases = [];

// Reuse the same stored bearer token as the API Tester tab, kept in sync both ways -
// most setups only have one token, no reason to type it twice.
if (savedToken) runevalApiToken.value = savedToken;
tokenInput.addEventListener("change", () => {
  runevalApiToken.value = tokenInput.value;
});
runevalApiToken.addEventListener("change", () => {
  safeSet(TOKEN_KEY, runevalApiToken.value);
  tokenInput.value = runevalApiToken.value;
});

runevalTokenToggle.addEventListener("click", () => {
  const visible = runevalApiToken.getAttribute("data-visible") === "true";
  runevalApiToken.setAttribute("data-visible", String(!visible));
  runevalApiToken.type = visible ? "password" : "text";
  runevalTokenToggle.setAttribute("aria-label", visible ? "Show token" : "Hide token");
});

function setRunEvalMode(mode) {
  runevalMode = mode;
  modeApiBtn.classList.toggle("is-active", mode === "api");
  modeApiBtn.setAttribute("aria-checked", String(mode === "api"));
  modeManualBtn.classList.toggle("is-active", mode === "manual");
  modeManualBtn.setAttribute("aria-checked", String(mode === "manual"));
  runevalApiFields.hidden = mode !== "api";
  runevalManualFields.hidden = mode !== "manual";
}
modeApiBtn.addEventListener("click", () => setRunEvalMode("api"));
modeManualBtn.addEventListener("click", () => setRunEvalMode("manual"));

async function loadRunEvalTestCases() {
  try {
    const cases = await fetchJson("/v1/test-cases");
    runEvalTestCases = Array.isArray(cases) ? cases : [];
    runevalLoadCase.innerHTML =
      '<option value="">- Start from scratch -</option>' +
      runEvalTestCases
        .map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(`${c.id} - ${(c.question || "").slice(0, 60)}`)}</option>`)
        .join("");
  } catch {
    // Non-fatal - the picker just stays at "Start from scratch".
  }
}

runevalLoadCase.addEventListener("change", () => {
  const selected = runEvalTestCases.find((c) => c.id === runevalLoadCase.value);
  if (!selected) return;
  runevalQuestion.value = selected.question || "";
  runevalGroundTruth.value = selected.ground_truth || "";
  if (selected.intent) runevalIntent.value = selected.intent;
});

/* ===================== Upload a replacement test_cases.json ===================== */
const runevalUploadBtn = document.getElementById("runeval-upload-btn");
const runevalUploadInput = document.getElementById("runeval-upload-input");
const runevalUploadStatus = document.getElementById("runeval-upload-status");

function setUploadStatus(text, kind) {
  runevalUploadStatus.textContent = text;
  runevalUploadStatus.className = kind ? `field__note-status is-${kind}` : "field__note-status";
}

function validateUploadedCases(data) {
  if (!Array.isArray(data) || data.length === 0) {
    return "The file must contain a list of at least one question.";
  }
  const seen = new Set();
  for (let i = 0; i < data.length; i++) {
    const c = data[i];
    if (!c || typeof c !== "object") return `Entry ${i + 1} in the file is not set up correctly.`;
    if (!c.id || !String(c.id).trim()) return `Entry ${i + 1} is missing an ID.`;
    if (!c.question || !String(c.question).trim()) return `The entry with ID "${c.id}" is missing a question.`;
    if (seen.has(c.id)) return `The ID "${c.id}" is used more than once.`;
    seen.add(c.id);
  }
  return null;
}

runevalUploadBtn.addEventListener("click", () => runevalUploadInput.click());

runevalUploadInput.addEventListener("change", async () => {
  const file = runevalUploadInput.files[0];
  if (!file) return;

  setUploadStatus("Reading file...", null);

  try {
    const text = await file.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error("That file is not in the correct format.");
    }

    const validationError = validateUploadedCases(data);
    if (validationError) throw new Error(validationError);

    setUploadStatus("Uploading...", null);
    const res = await fetch("/v1/test-cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cases: data }),
    });
    const resBody = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(resBody.detail || `Upload failed (${res.status}).`);

    setUploadStatus(`Added ${resBody.saved} question${resBody.saved === 1 ? "" : "s"}. Your previous list was saved as a backup.`, "saved");
    await loadRunEvalTestCases();
  } catch (err) {
    setUploadStatus(err.message || "Upload failed.", "error");
  } finally {
    runevalUploadInput.value = "";
  }
});

function setRunEvalState(state) {
  runevalEmpty.hidden = state !== "empty";
  runevalLoading.hidden = state !== "loading";
  runevalErrorState.hidden = state !== "error";
  runevalResultBody.hidden = state !== "body";
}

runevalForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const question = runevalQuestion.value.trim();
  const groundTruth = runevalGroundTruth.value.trim();
  runevalQuestionError.hidden = question.length > 0;
  runevalGroundTruthError.hidden = groundTruth.length > 0;
  if (!question) { runevalQuestion.focus(); return; }
  if (!groundTruth) { runevalGroundTruth.focus(); return; }

  const body = { question, ground_truth: groundTruth, mode: runevalMode, intent: runevalIntent.value };

  if (runevalMode === "manual") {
    const answer = runevalAnswer.value.trim();
    runevalAnswerError.hidden = answer.length > 0;
    if (!answer) { runevalAnswer.focus(); return; }
    body.answer = answer;
    body.contexts = runevalContextsInput.value.split("\n").map((line) => line.trim()).filter(Boolean);
  } else {
    if (runevalApiUrl.value.trim()) body.api_url = runevalApiUrl.value.trim();
    if (runevalApiToken.value.trim()) body.api_token = runevalApiToken.value.trim();
    if (runevalSystemPrompt.value.trim()) body.system_prompt = runevalSystemPrompt.value.trim();
    applyTargetSettings(body);
  }

  runevalSubmitBtn.classList.add("is-loading");
  runevalSubmitBtn.disabled = true;
  setRunEvalState("loading");

  try {
    const res = await fetch("/v1/live-eval", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status}).`);

    runevalSavedChip.textContent = `Saved as ${data.id}`;
    runevalModelChip.textContent = data.model || "-";
    runevalAnswerOut.textContent = data.answer || "";

    const metricEntries = Object.entries(data.scores || {}).filter(([, v]) => typeof v === "number");
    runevalScores.innerHTML = metricEntries.length
      ? metricEntries
          .map(([name, value]) => `
            <div class="modal__metric">
              <span>${escapeHtml(METRIC_LABELS[name] || name)}</span>
              <span class="score-chip ${scoreClass(value)}">${value.toFixed(2)}</span>
            </div>`)
          .join("")
      : '<p class="context-empty">No metrics could be computed for this case.</p>';

    if (data.errors && data.errors.length) {
      runevalWarnings.textContent = `Some metrics failed to score: ${data.errors.join(" ")}`;
      runevalWarnings.hidden = false;
    } else {
      runevalWarnings.hidden = true;
    }

    setRunEvalState("body");

    // Keep the dashboard fresh so the new case shows up without a manual refresh.
    if (dashboardLoaded) loadDashboard();
  } catch (err) {
    runevalErrorText.textContent =
      err instanceof TypeError
        ? "Could not reach the server. Please check your connection and try again."
        : err.message || "Something went wrong.";
    setRunEvalState("error");
  } finally {
    runevalSubmitBtn.classList.remove("is-loading");
    runevalSubmitBtn.disabled = false;
  }
});

runevalViewDashboardBtn.addEventListener("click", () => switchToView("dashboard"));

/* ===================== QA Dashboard ===================== */
const statsRow = document.getElementById("stats-row");
const dashLoading = document.getElementById("dash-loading");
const dashError = document.getElementById("dash-error");
const dashErrorText = document.getElementById("dash-error-text");
const dashEmpty = document.getElementById("dash-empty");
const dashNoMatch = document.getElementById("dash-no-match");
const tableWrap = document.getElementById("table-wrap");
const tableBody = document.getElementById("data-table-body");
const searchInput = document.getElementById("search-input");
const filterIntent = document.getElementById("filter-intent");
const filterCaseType = document.getElementById("filter-case-type");
const filterOrigin = document.getElementById("filter-origin");
const refreshBtn = document.getElementById("refresh-btn");

const ORIGIN_LABELS = { pipeline: "Automated", live_api: "Live test", manual: "Manual" };

const METRIC_FIELDS = [
  "answer_relevancy",
  "answer_correctness",
  "answer_similarity",
  "faithfulness",
  "context_precision",
  "context_recall",
  "non_advice",
  "hallucination",
  "contextual_relevancy",
];
const TABLE_METRICS = ["faithfulness", "answer_correctness", "answer_relevancy", "context_recall"];
const METRIC_LABELS = {
  answer_relevancy: "Answer relevancy",
  answer_correctness: "Answer correctness",
  answer_similarity: "Answer similarity",
  faithfulness: "Faithfulness",
  context_precision: "Context precision",
  context_recall: "Context Recall",
  non_advice: "Non-advice",
  hallucination: "Hallucination",
  contextual_relevancy: "Contextual relevancy",
};

let allCases = [];
let filteredCases = [];
let sortKey = null;
let sortDir = "desc";
let debounceHandle = null;

function dashShow(state) {
  dashLoading.hidden = state !== "loading";
  dashError.hidden = state !== "error";
  dashEmpty.hidden = state !== "empty";
  tableWrap.hidden = state !== "table" && state !== "no-match";
  dashNoMatch.hidden = state !== "no-match";
  if (state === "table" || state === "no-match") tableWrap.hidden = state !== "table";
}

async function fetchJson(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`${url} responded ${res.status}`);
  return res.json();
}

async function loadDashboard() {
  dashShow("loading");
  try {
    // A real network failure (server unreachable) should surface as an error, not be
    // mistaken for "no QA results generated yet" - only a clean 404/empty response
    // falls back to [].
    const orEmpty = (err) => {
      if (err instanceof TypeError) throw err;
      return [];
    };
    const [results, scores, liveCases] = await Promise.all([
      fetchJson("/v1/results").catch(orEmpty),
      fetchJson("/v1/scores").catch(orEmpty),
      fetchJson("/v1/live-cases").catch(orEmpty),
    ]);

    const resultsById = new Map((Array.isArray(results) ? results : []).map((r) => [r.id, r]));
    const scoreRows = Array.isArray(scores) ? scores : [];

    const pipelineCases = scoreRows.map((row) => {
      const extra = resultsById.get(row.id) || {};
      return {
        id: row.id || extra.id || "",
        question: row.question || row.user_input || extra.question || "",
        answer: row.answer || row.response || extra.answer || "",
        reference: row.reference || "",
        contexts: Array.isArray(row.retrieved_contexts) ? row.retrieved_contexts : (Array.isArray(extra.contexts) ? extra.contexts : []),
        intent: row.intent || extra.intent || "",
        case_type: row.case_type || extra.case_type || "",
        source: row.source || extra.source || "",
        origin: "pipeline",
        metrics: Object.fromEntries(METRIC_FIELDS.map((f) => [f, typeof row[f] === "number" ? row[f] : null])),
      };
    });

    // Cases added through the Run Evaluation tab - kept in their own file
    // server-side (qa/results/live_cases.json), merged in here for display.
    const liveRows = (Array.isArray(liveCases) ? liveCases : []).map((row) => ({
      id: row.id || "",
      question: row.question || "",
      answer: row.answer || "",
      reference: row.reference || "",
      contexts: Array.isArray(row.retrieved_contexts) ? row.retrieved_contexts : [],
      intent: row.intent || "",
      case_type: row.case_type || "live",
      source: row.source || "",
      origin: row.source === "manual" ? "manual" : "live_api",
      metrics: Object.fromEntries(METRIC_FIELDS.map((f) => [f, typeof row[f] === "number" ? row[f] : null])),
    }));

    allCases = pipelineCases.concat(liveRows);

    if (allCases.length === 0) {
      dashShow("empty");
      return;
    }

    populateFilterOptions();
    renderStats();
    applyFiltersAndRender();
  } catch (err) {
    const isNetworkError = err instanceof TypeError;
    dashErrorText.textContent = isNetworkError
      ? "Could not reach the server. Check the status indicator in the top right, or contact your technical team."
      : err.message || "Could not load test results.";
    dashShow("error");
    statsRow.innerHTML = ""; // don't leave stale totals from a previous successful load visible
  }
}

function populateFilterOptions() {
  const intents = Array.from(new Set(allCases.map((c) => c.intent).filter(Boolean))).sort();
  const caseTypes = Array.from(new Set(allCases.map((c) => c.case_type).filter(Boolean))).sort();

  filterIntent.innerHTML = '<option value="">All intents</option>' +
    intents.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
  filterCaseType.innerHTML = '<option value="">All case types</option>' +
    caseTypes.map((v) => `<option value="${escapeHtml(v)}">${escapeHtml(v)}</option>`).join("");
}

function average(values) {
  const nums = values.filter((v) => typeof v === "number" && !Number.isNaN(v));
  if (nums.length === 0) return null;
  return nums.reduce((a, b) => a + b, 0) / nums.length;
}

function scoreClass(value) {
  if (typeof value !== "number") return "is-na";
  if (value >= 0.8) return "is-good";
  if (value >= 0.5) return "is-mid";
  return "is-bad";
}

function renderStats() {
  const tiles = [
    { label: "Total cases", value: String(allCases.length), cls: "" },
    ...TABLE_METRICS.map((metric) => {
      const avg = average(allCases.map((c) => c.metrics[metric]));
      return {
        label: METRIC_LABELS[metric],
        value: avg === null ? "-" : avg.toFixed(2),
        cls: avg === null ? "" : `is-${scoreClass(avg).split("-")[1]}`,
      };
    }),
  ];
  statsRow.innerHTML = tiles
    .map(
      (t) => `
      <div class="stat-tile">
        <div class="stat-tile__label">${escapeHtml(t.label)}</div>
        <div class="stat-tile__value ${t.cls}">${escapeHtml(t.value)}</div>
      </div>`
    )
    .join("");
}

function applyFiltersAndRender() {
  const q = searchInput.value.trim().toLowerCase();
  const intent = filterIntent.value;
  const caseType = filterCaseType.value;
  const origin = filterOrigin.value;

  filteredCases = allCases.filter((c) => {
    if (intent && c.intent !== intent) return false;
    if (caseType && c.case_type !== caseType) return false;
    if (origin && c.origin !== origin) return false;
    if (q && !c.question.toLowerCase().includes(q)) return false;
    return true;
  });

  if (sortKey) {
    filteredCases.sort((a, b) => {
      const av = sortKey in a.metrics ? a.metrics[sortKey] : a[sortKey];
      const bv = sortKey in b.metrics ? b.metrics[sortKey] : b[sortKey];
      let cmp;
      if (typeof av === "number" && typeof bv === "number") cmp = av - bv;
      else cmp = String(av ?? "").localeCompare(String(bv ?? ""));
      return sortDir === "asc" ? cmp : -cmp;
    });
  }

  renderTable();
}

function renderTable() {
  if (filteredCases.length === 0) {
    dashShow("no-match");
    return;
  }
  dashShow("table");

  tableBody.innerHTML = filteredCases
    .map((c) => {
      const metricCells = TABLE_METRICS.map((m) => {
        const v = c.metrics[m];
        const cls = scoreClass(v);
        const label = typeof v === "number" ? v.toFixed(2) : "-";
        return `<td data-label="${escapeHtml(METRIC_LABELS[m])}"><span class="score-chip ${cls}">${label}</span></td>`;
      }).join("");
      const originLabel = ORIGIN_LABELS[c.origin] || c.origin || "-";
      return `
        <tr tabindex="0" data-id="${escapeHtml(c.id)}">
          <td data-label="ID">${escapeHtml(c.id)}</td>
          <td data-label="Question" class="col-wide"><span class="truncate" title="${escapeHtml(c.question)}">${escapeHtml(c.question)}</span></td>
          <td data-label="Intent">${escapeHtml(c.intent)}</td>
          <td data-label="Type">${escapeHtml(c.case_type)}</td>
          <td data-label="Origin"><span class="origin-badge is-${escapeHtml(c.origin)}">${escapeHtml(originLabel)}</span></td>
          ${metricCells}
        </tr>`;
    })
    .join("");

  document.querySelectorAll("#data-table th[data-sort]").forEach((th) => {
    const key = th.dataset.sort;
    th.classList.toggle("is-sorted", key === sortKey);
    if (key === sortKey) th.setAttribute("data-dir", sortDir);
  });
}

document.querySelectorAll("#data-table th[data-sort]").forEach((th) => {
  th.addEventListener("click", () => {
    const key = th.dataset.sort;
    if (sortKey === key) {
      sortDir = sortDir === "asc" ? "desc" : "asc";
    } else {
      sortKey = key;
      sortDir = "desc";
    }
    applyFiltersAndRender();
  });
});

tableBody.addEventListener("click", (event) => {
  const row = event.target.closest("tr[data-id]");
  if (row) openCaseDetail(row.dataset.id);
});
tableBody.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const row = event.target.closest("tr[data-id]");
  if (row) {
    event.preventDefault();
    openCaseDetail(row.dataset.id);
  }
});

searchInput.addEventListener("input", () => {
  clearTimeout(debounceHandle);
  debounceHandle = setTimeout(applyFiltersAndRender, 200);
});
filterIntent.addEventListener("change", applyFiltersAndRender);
filterCaseType.addEventListener("change", applyFiltersAndRender);
filterOrigin.addEventListener("change", applyFiltersAndRender);
refreshBtn.addEventListener("click", loadDashboard);

/* ===================== Case detail modal ===================== */
const modalBackdrop = document.getElementById("modal-backdrop");
const modalTitle = document.getElementById("modal-title");
const modalBody = document.getElementById("modal-body");
const modalClose = document.getElementById("modal-close");

function openCaseDetail(id) {
  const c = allCases.find((item) => item.id === id);
  if (!c) return;

  modalTitle.textContent = `Case ${c.id}`;

  const metricsHtml = METRIC_FIELDS
    .filter((f) => c.metrics[f] !== null && c.metrics[f] !== undefined)
    .map((f) => `<div class="modal__metric"><span>${escapeHtml(METRIC_LABELS[f])}</span><span class="score-chip ${scoreClass(c.metrics[f])}">${c.metrics[f].toFixed(2)}</span></div>`)
    .join("");

  const contextsHtml = c.contexts.length
    ? c.contexts.map((ctx) => `<div class="context-item">${escapeHtml(ctx)}</div>`).join("")
    : '<p class="context-empty">No contexts recorded.</p>';

  modalBody.innerHTML = `
    <div class="modal__section">
      <h3>Question</h3>
      <p>${escapeHtml(c.question)}</p>
    </div>
    <div class="modal__section">
      <h3>Answer</h3>
      <p>${escapeHtml(c.answer)}</p>
    </div>
    ${c.reference ? `<div class="modal__section"><h3>Correct Answer</h3><p>${escapeHtml(c.reference)}</p></div>` : ""}
    <div class="modal__section">
      <h3>Scores</h3>
      <div class="modal__metrics">${metricsHtml || '<p class="context-empty">No scores recorded.</p>'}</div>
    </div>
    <div class="modal__section">
      <h3>Sources Used (${c.contexts.length})</h3>
      ${contextsHtml}
    </div>
    <div class="modal__section">
      <h3>Details</h3>
      <p>Intent: ${escapeHtml(c.intent) || "-"} · Type: ${escapeHtml(c.case_type) || "-"} · Source: ${escapeHtml(c.source) || "-"} · Entry: ${escapeHtml(ORIGIN_LABELS[c.origin] || c.origin || "-")}</p>
    </div>
    ${
      c.origin !== "pipeline"
        ? `<div class="modal__footer"><button type="button" class="btn btn--danger" id="modal-delete-btn" data-id="${escapeHtml(c.id)}">Delete this case</button></div>`
        : ""
    }
  `;

  modalBackdrop.hidden = false;
  modalClose.focus();
}

modalBody.addEventListener("click", async (event) => {
  const btn = event.target.closest("#modal-delete-btn");
  if (!btn) return;
  const id = btn.dataset.id;
  btn.disabled = true;
  btn.textContent = "Deleting…";
  try {
    const res = await fetch(`/v1/live-cases/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (!res.ok) throw new Error(`Delete failed (${res.status}).`);
    closeModal();
    loadDashboard();
  } catch {
    btn.disabled = false;
    btn.textContent = "Delete this case";
  }
});

function closeModal() {
  modalBackdrop.hidden = true;
}
modalClose.addEventListener("click", closeModal);
modalBackdrop.addEventListener("click", (event) => {
  if (event.target === modalBackdrop) closeModal();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !modalBackdrop.hidden) closeModal();
});

/* ===================== Settings tab ===================== */
const settingsForm = document.getElementById("settings-form");
const settingsBackendMode = document.getElementById("settings-backend-mode");
const settingsPwaFields = document.getElementById("settings-pwa-fields");
const settingsBaseUrl = document.getElementById("settings-base-url");
const settingsLoginEmail = document.getElementById("settings-login-email");
const settingsLoginPassword = document.getElementById("settings-login-password");
const settingsPasswordToggle = document.getElementById("settings-password-toggle");
const settingsOtp = document.getElementById("settings-otp");
const settingsOtpToggle = document.getElementById("settings-otp-toggle");
const settingsSaveStatus = document.getElementById("settings-save-status");

function renderSettingsPwaVisibility() {
  settingsPwaFields.hidden = settingsBackendMode.value !== "pwa";
}

function loadSettingsForm() {
  const settings = getTargetSettings();
  settingsBackendMode.value = settings.backendMode;
  settingsBaseUrl.value = settings.baseUrl;
  settingsLoginEmail.value = settings.loginEmail;
  settingsLoginPassword.value = settings.loginPassword;
  settingsOtp.value = settings.otp;
  renderSettingsPwaVisibility();
}

function wireMaskedToggle(input, toggleBtn) {
  toggleBtn.addEventListener("click", () => {
    const visible = input.getAttribute("data-visible") === "true";
    input.setAttribute("data-visible", String(!visible));
    input.type = visible ? "password" : "text";
    toggleBtn.setAttribute("aria-label", visible ? "Show" : "Hide");
  });
}
wireMaskedToggle(settingsLoginPassword, settingsPasswordToggle);
wireMaskedToggle(settingsOtp, settingsOtpToggle);

settingsBackendMode.addEventListener("change", renderSettingsPwaVisibility);

settingsForm.addEventListener("submit", (event) => {
  event.preventDefault();
  saveTargetSettings({
    backendMode: settingsBackendMode.value === "pwa" ? "pwa" : "direct",
    baseUrl: settingsBaseUrl.value.trim(),
    loginEmail: settingsLoginEmail.value.trim(),
    loginPassword: settingsLoginPassword.value,
    otp: settingsOtp.value,
  });
  settingsSaveStatus.textContent = "Saved on this device.";
  settingsSaveStatus.className = "field__note-status is-saved";
  setTimeout(() => {
    settingsSaveStatus.textContent = "";
    settingsSaveStatus.className = "field__note-status";
  }, 3000);
});

loadSettingsForm();
