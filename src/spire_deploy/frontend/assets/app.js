const sourceTypes = [
  "VoiceNote",
  "SITREP",
  "AARNote",
  "Checklist",
  "Telemetry",
  "Weather",
  "InstructorObservation",
];

const appState = {
  apiKey: localStorage.getItem("system3.apiKey") || "",
  missionId: localStorage.getItem("system3.missionId") || "mission-compound-iron",
  actor: localStorage.getItem("system3.actor") || "instructor.viper",
  missions: [],
  dashboard: null,
  coaProposal: null,
  agenticAdaptation: null,
  events: [],
};

const dom = {};

document.addEventListener("DOMContentLoaded", () => {
  cacheDom();
  hydrateInputs();
  bindEvents();
  renderEmpty();
  if (appState.apiKey) {
    refreshDashboard();
  } else {
    setStatus("API key required", "Enter a service key to load the mission.");
  }
});

function cacheDom() {
  [
    "connectionForm",
    "apiKeyInput",
    "missionIdInput",
    "actorInput",
    "sourceTypeInput",
    "classificationInput",
    "evidenceForm",
    "evidenceTextInput",
    "calibrationTextInput",
    "refreshButton",
    "captureCalibrationButton",
    "generateCoaButton",
    "agenticAdaptButton",
    "eventsButton",
    "connectionStatus",
    "stateStatus",
    "pendingCount",
    "injectCount",
    "missionTitle",
    "missionMarking",
    "missionObjective",
    "teamList",
    "phaseLine",
    "stateTime",
    "metricsGrid",
    "observationsList",
    "calibrationList",
    "recommendationsList",
    "approvedInjectsList",
    "lessonsList",
    "coaList",
    "agenticList",
    "eventsList",
    "toast",
  ].forEach((id) => {
    dom[id] = document.getElementById(id);
  });
}

function hydrateInputs() {
  dom.apiKeyInput.value = appState.apiKey;
  renderMissionOptions();
  dom.actorInput.value = appState.actor;
  sourceTypes.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = formatEnum(value);
    if (value === "InstructorObservation") {
      option.selected = true;
    }
    dom.sourceTypeInput.append(option);
  });
}

function bindEvents() {
  dom.connectionForm.addEventListener("submit", (event) => {
    event.preventDefault();
    syncSettings();
    refreshDashboard();
  });
  dom.refreshButton.addEventListener("click", () => {
    syncSettings();
    refreshDashboard();
  });
  dom.evidenceForm.addEventListener("submit", (event) => {
    event.preventDefault();
    ingestEvidence();
  });
  dom.captureCalibrationButton.addEventListener("click", () => {
    syncSettings();
    captureTeamCalibration();
  });
  dom.generateCoaButton.addEventListener("click", () => {
    syncSettings();
    generateCoas();
  });
  dom.agenticAdaptButton.addEventListener("click", () => {
    syncSettings();
    runAgenticAdaptation();
  });
  dom.eventsButton.addEventListener("click", () => {
    syncSettings();
    refreshEvents();
  });
}

function syncSettings() {
  appState.apiKey = dom.apiKeyInput.value.trim();
  appState.missionId = dom.missionIdInput.value.trim() || "mission-compound-iron";
  appState.actor = dom.actorInput.value.trim() || "instructor.viper";
  localStorage.setItem("system3.apiKey", appState.apiKey);
  localStorage.setItem("system3.missionId", appState.missionId);
  localStorage.setItem("system3.actor", appState.actor);
}

async function refreshDashboard() {
  if (!appState.apiKey) {
    setStatus("API key required", "Enter a service key first.");
    return;
  }
  try {
    setStatus("Loading", "Mission state loading.");
    await loadMissions({ quiet: true });
    appState.dashboard = await api(`/v1/missions/${encodeURIComponent(appState.missionId)}/dashboard`);
    renderDashboard();
    await refreshEvents({ quiet: true });
    setStatus("Loaded", "Mission dashboard ready.");
  } catch (error) {
    setStatus("Error", error.message);
    showToast(error.message, true);
  }
}

async function loadMissions(options = {}) {
  const missions = await api("/v1/missions");
  appState.missions = missions;
  if (missions.length && !missions.some((mission) => mission.missionId === appState.missionId)) {
    appState.missionId = missions[0].missionId;
    localStorage.setItem("system3.missionId", appState.missionId);
  }
  renderMissionOptions();
  if (!options.quiet) {
    showToast(`${missions.length} mission${missions.length === 1 ? "" : "s"} loaded.`);
  }
}

async function refreshEvents(options = {}) {
  if (!appState.apiKey) {
    return;
  }
  try {
    appState.events = await api("/v1/update-events?limit=50");
    renderEvents();
    if (!options.quiet) {
      showToast("Update ledger refreshed.");
    }
  } catch (error) {
    renderEvents();
    if (!options.quiet) {
      showToast(error.message, true);
    }
  }
}

async function ingestEvidence() {
  syncSettings();
  const evidenceText = dom.evidenceTextInput.value.trim();
  if (!evidenceText) {
    showToast("Evidence text is required.", true);
    return;
  }
  try {
    await api("/v1/evidence/ingest", {
      method: "POST",
      body: JSON.stringify({
        missionId: appState.missionId,
        reportedBy: appState.actor,
        sourceType: dom.sourceTypeInput.value,
        evidenceText,
        sourceRefs: [],
        classificationMarking: dom.classificationInput.value,
      }),
    });
    dom.evidenceTextInput.value = "";
    await refreshDashboard();
    showToast("Evidence ingested and recommendations updated.");
  } catch (error) {
    showToast(error.message, true);
  }
}

async function reviewRecommendation(recommendation, decision) {
  const textarea = document.getElementById(`rec-note-${recommendation.recommendationId}`);
  const justification = textarea?.value.trim() || `${decision} by ${appState.actor}.`;
  try {
    await api(`/v1/scenario-injects/${recommendation.recommendationId}/approval`, {
      method: "POST",
      body: JSON.stringify({
        recommendationId: recommendation.recommendationId,
        reviewedBy: appState.actor,
        decision,
        justification,
      }),
    });
    await refreshDashboard();
    showToast(`Scenario recommendation ${decisionPastTense(decision)}.`);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function captureLesson(injectRecord) {
  const textarea = document.getElementById(`lesson-note-${injectRecord.injectId}`);
  const aarNote = textarea?.value.trim();
  if (!aarNote) {
    showToast("AAR note is required.", true);
    return;
  }
  try {
    await api("/v1/lessons-learned/capture", {
      method: "POST",
      body: JSON.stringify({
        missionId: appState.missionId,
        approvedInjectId: injectRecord.injectId,
        recordedBy: appState.actor,
        aarNote,
        classificationMarking: dom.classificationInput.value,
      }),
    });
    await refreshDashboard();
    showToast("Lesson captured.");
  } catch (error) {
    showToast(error.message, true);
  }
}

async function captureTeamCalibration() {
  if (!appState.apiKey) {
    showToast("API key is required.", true);
    return;
  }
  const observationSummary = dom.calibrationTextInput.value.trim();
  if (!observationSummary) {
    showToast("Calibration observation is required.", true);
    return;
  }
  const teamId = appState.dashboard?.missionContext?.unit?.unitId || "team-viper-31";
  try {
    await api("/v1/team-calibration/capture", {
      method: "POST",
      body: JSON.stringify({
        missionId: appState.missionId,
        teamId,
        recordedBy: appState.actor,
        observationSummary,
        sourceRefs: [],
        classificationMarking: dom.classificationInput.value,
      }),
    });
    await refreshDashboard();
    showToast("Team calibration captured.");
  } catch (error) {
    showToast(error.message, true);
  }
}

async function generateCoas() {
  if (!appState.apiKey) {
    showToast("API key is required.", true);
    return;
  }
  try {
    appState.coaProposal = await api("/v1/coa/propose", {
      method: "POST",
      body: JSON.stringify({
        missionId: appState.missionId,
        requestedBy: appState.actor,
        includeRehearsalScenarios: true,
        sourceRefs: [],
      }),
    });
    renderCoas();
    await refreshEvents({ quiet: true });
    showToast("COAs generated.");
  } catch (error) {
    showToast(error.message, true);
  }
}

async function reviewCoa(coa, decision) {
  const textarea = document.getElementById(`coa-note-${coa.coaId}`);
  const justification = textarea?.value.trim() || `${decision} by ${appState.actor}.`;
  try {
    await api(`/v1/coa/proposals/${appState.coaProposal.runId}/approval`, {
      method: "POST",
      body: JSON.stringify({
        coaId: coa.coaId,
        reviewedBy: appState.actor,
        decision,
        justification,
      }),
    });
    appState.coaProposal = await api(`/v1/coa/proposals/${appState.coaProposal.runId}`);
    renderCoas();
    await refreshEvents({ quiet: true });
    showToast(`COA ${decision.toLowerCase()}d.`);
  } catch (error) {
    showToast(error.message, true);
  }
}

async function runAgenticAdaptation() {
  if (!appState.apiKey) {
    showToast("API key is required.", true);
    return;
  }
  const evidenceText =
    dom.evidenceTextInput.value.trim() ||
    "Radio acknowledgement was garbled and delayed decision handoff slowed movement.";
  try {
    appState.agenticAdaptation = await api("/v1/agentic/adapt", {
      method: "POST",
      body: JSON.stringify({
        missionId: appState.missionId,
        requestedBy: appState.actor,
        studentId: "team-viper-31",
        voiceTranscript: evidenceText,
        ocrText: "Synthetic OR page: NOGO on leader recon sequencing; GO on security posture; evaluator note says second-order route effects were missed.",
        instructorNotes: "Generate instructor decision support only. Keep human approval required.",
        missionMetadata: {
          uiSource: "operator_console",
          trainingMode: true,
        },
        sourceRefs: [],
      }),
    });
    renderAgenticAdaptation();
    await refreshEvents({ quiet: true });
    showToast("Agentic adaptation generated.");
  } catch (error) {
    showToast(error.message, true);
  }
}

function renderDashboard() {
  const dashboard = appState.dashboard;
  const mission = dashboard?.missionContext?.mission;
  const pending = dashboard?.recommendations?.filter((item) => item.state === "Proposed").length || 0;
  const approved = dashboard?.approvedInjects?.length || 0;

  setText(dom.missionTitle, mission?.name || appState.missionId);
  setText(dom.missionObjective, mission?.objective || "No mission objective loaded.");
  setText(dom.missionMarking, mission?.classificationCeiling || "UNCLASSIFIED");
  setText(dom.stateStatus, dashboard?.latestState ? "Estimated" : "No state");
  setText(dom.pendingCount, String(pending));
  setText(dom.injectCount, String(approved));
  setText(
    dom.stateTime,
    dashboard?.latestState?.producedAt ? `Produced ${formatTime(dashboard.latestState.producedAt)}` : "No estimate",
  );

  renderTeam(dashboard?.missionContext?.assignedSoldiers || []);
  renderPhases(mission?.phases || []);
  renderMetrics(dashboard?.latestState?.metrics || []);
  renderTeamCalibration(dashboard?.latestTeamCalibration || null);
  renderObservations(dashboard?.observations || []);
  renderRecommendations(dashboard?.recommendations || []);
  renderApprovedInjects(dashboard?.approvedInjects || []);
  renderLessons(dashboard?.lessons || []);
}

function renderEmpty() {
  renderMissionOptions();
  renderTeam([]);
  renderPhases([]);
  renderMetrics([]);
  renderTeamCalibration(null);
  renderObservations([]);
  renderRecommendations([]);
  renderApprovedInjects([]);
  renderLessons([]);
  renderCoas();
  renderAgenticAdaptation();
  renderEvents();
}

function renderMissionOptions() {
  clear(dom.missionIdInput);
  const missions = appState.missions.length
    ? appState.missions
    : [{ missionId: appState.missionId, name: appState.missionId, classificationCeiling: "UNCLASSIFIED" }];
  missions.forEach((mission) => {
    const option = elem("option", {
      value: mission.missionId,
      text: `${mission.name || mission.missionId} (${mission.missionId})`,
    });
    if (mission.missionId === appState.missionId) {
      option.selected = true;
    }
    dom.missionIdInput.append(option);
  });
}

function renderTeam(soldiers) {
  clear(dom.teamList);
  if (!soldiers.length) {
    dom.teamList.append(empty("No assigned soldiers."));
    return;
  }
  soldiers.forEach((soldier) => {
    dom.teamList.append(
      elem("div", { className: "team-row" }, [
        elem("strong", { text: soldier.rank || "Rank" }),
        elem("div", {}, [
          elem("div", { text: soldier.displayName || soldier.soldierId }),
          elem("div", { className: "meta", text: `${soldier.role || "Role"} | ${soldier.soldierId}` }),
        ]),
      ]),
    );
  });
}

function renderPhases(phases) {
  clear(dom.phaseLine);
  if (!phases.length) {
    dom.phaseLine.append(empty("No mission phases."));
    return;
  }
  phases.forEach((phase) => {
    dom.phaseLine.append(
      elem("div", { className: "phase-row" }, [
        elem("div", { className: "phase-index", text: String(phase.sequence) }),
        elem("div", {}, [
          elem("strong", { text: phase.name }),
          elem("div", { className: "meta", text: `${phase.durationMinutes} min | ${phase.objective}` }),
        ]),
      ]),
    );
  });
}

function renderMetrics(metrics) {
  clear(dom.metricsGrid);
  if (!metrics.length) {
    dom.metricsGrid.append(empty("Ingest evidence to produce a state estimate."));
    return;
  }
  metrics.forEach((metric) => {
    const score = Number(metric.score || 0);
    const barClass = score >= 0.7 ? "danger" : score >= 0.45 ? "warn" : "";
    const bar = elem("div", { className: `bar ${barClass}` }, [elem("span")]);
    bar.firstChild.style.setProperty("--value", `${Math.round(score * 100)}%`);
    dom.metricsGrid.append(
      elem("div", { className: "metric" }, [
        elem("div", { className: "metric-top" }, [
          elem("strong", { text: formatEnum(metric.dimension) }),
          elem("span", { className: "metric-score", text: score.toFixed(2) }),
        ]),
        bar,
        elem("p", { className: "meta", text: metric.rationale }),
        elem("p", { className: "meta", text: `Confidence ${Number(metric.confidence || 0).toFixed(2)}` }),
      ]),
    );
  });
}

function renderTeamCalibration(snapshot) {
  clear(dom.calibrationList);
  if (!snapshot) {
    dom.calibrationList.append(empty("No team calibration captured."));
    return;
  }
  dom.calibrationList.append(
    elem("article", { className: "rec-card" }, [
      elem("div", { className: "card-title" }, [
        elem("h3", { text: formatEnum(snapshot.pressureGuidance) }),
        elem("span", { className: "pill proposed", text: snapshot.teamId }),
      ]),
      elem("p", { text: snapshot.recommendedNextObservation }),
      elem(
        "div",
        { className: "calibration-metrics" },
        (snapshot.metrics || []).map((metric) =>
          elem("div", { className: "calibration-metric" }, [
            elem("strong", { text: formatEnum(metric.dimension) }),
            elem("span", { text: Number(metric.score || 0).toFixed(2) }),
            elem("small", { text: formatEnum(metric.trend) }),
          ]),
        ),
      ),
    ]),
  );
}

function renderObservations(observations) {
  clear(dom.observationsList);
  if (!observations.length) {
    dom.observationsList.append(empty("No observations captured."));
    return;
  }
  observations.slice().reverse().forEach((observation) => {
    dom.observationsList.append(
      elem("div", { className: "observation-row" }, [
        elem("div", { className: "card-title" }, [
          elem("strong", { text: formatEnum(observation.observationType) }),
          elem("span", { className: "pill", text: Number(observation.confidence || 0).toFixed(2) }),
        ]),
        elem("p", { text: observation.summary }),
        elem("p", { className: "meta", text: observation.observationId }),
      ]),
    );
  });
}

function renderRecommendations(recommendations) {
  clear(dom.recommendationsList);
  if (!recommendations.length) {
    dom.recommendationsList.append(empty("No scenario options available."));
    return;
  }
  recommendations.slice().reverse().forEach((recommendation) => {
    const failed = recommendation.evidenceBundle?.policyChecks?.filter((check) => !check.passed) || [];
    const card = elem("article", { className: "rec-card" }, [
      elem("div", { className: "card-title" }, [
        elem("h3", { text: recommendation.title }),
        pill(recommendation.state),
      ]),
      elem("p", { text: recommendation.summary }),
      facts([
        ["Kind", formatEnum(recommendation.recommendationKind)],
        ["Family", formatEnum(recommendation.scenarioFamily)],
        ["Risk", Number(recommendation.safetyRisk || 0).toFixed(2)],
      ]),
      elem("p", { className: "meta", text: recommendation.trainingObjective }),
      renderPolicyChecks(recommendation.evidenceBundle?.policyChecks || []),
    ]);

    if (recommendation.state === "Proposed") {
      const controls = elem("div", { className: "approval-controls" }, [
        elem("textarea", {
          id: `rec-note-${recommendation.recommendationId}`,
          rows: 2,
          placeholder: "Review justification",
        }),
        elem("div", { className: "button-row" }, [
          actionButton("Reject", "secondary", () => reviewRecommendation(recommendation, "Reject")),
          actionButton("Defer", "secondary", () => reviewRecommendation(recommendation, "Defer")),
          actionButton("Approve", "", () => reviewRecommendation(recommendation, "Approve"), failed.length > 0),
        ]),
      ]);
      card.append(controls);
    }
    dom.recommendationsList.append(card);
  });
}

function renderApprovedInjects(injects) {
  clear(dom.approvedInjectsList);
  if (!injects.length) {
    dom.approvedInjectsList.append(empty("No approved injects."));
    return;
  }
  injects.slice().reverse().forEach((injectRecord) => {
    const recommendation = injectRecord.recommendation;
    dom.approvedInjectsList.append(
      elem("article", { className: "inject-card" }, [
        elem("div", { className: "card-title" }, [
          elem("h3", { text: recommendation.title }),
          elem("span", { className: "pill approved", text: "Approved" }),
        ]),
        elem("p", { text: recommendation.summary }),
        elem("p", { className: "meta", text: injectRecord.injectId }),
        elem("div", { className: "lesson-controls" }, [
          elem("textarea", {
            id: `lesson-note-${injectRecord.injectId}`,
            rows: 2,
            placeholder: "AAR note",
          }),
          elem("div", { className: "button-row" }, [
            actionButton("Record Lesson", "", () => captureLesson(injectRecord)),
          ]),
        ]),
      ]),
    );
  });
}

function renderLessons(lessons) {
  clear(dom.lessonsList);
  if (!lessons.length) {
    return;
  }
  lessons.slice().reverse().forEach((entry) => {
    dom.lessonsList.append(
      elem("div", { className: "lesson-row" }, [
        elem("div", { className: "card-title" }, [
          elem("strong", { text: formatEnum(entry.lesson.category) }),
          elem("span", { className: "pill", text: entry.lesson.severity }),
        ]),
        elem("p", { text: entry.lesson.observation }),
        elem("p", { className: "meta", text: entry.lesson.recommendation }),
      ]),
    );
  });
}

function renderCoas() {
  clear(dom.coaList);
  const coas = appState.coaProposal?.coas || [];
  if (!coas.length) {
    dom.coaList.append(empty("Generate COAs for planning review."));
    return;
  }
  coas.forEach((coa) => {
    const blocked = coa.roeStatus === "Violation";
    dom.coaList.append(
      elem("article", { className: "coa-card" }, [
        elem("div", { className: "card-title" }, [
          elem("h3", { text: coa.title }),
          pill(coa.state),
        ]),
        elem("p", { text: coa.summary }),
        facts([
          ["Insertion", formatEnum(coa.insertionOption)],
          ["ROE", formatEnum(coa.roeStatus)],
          ["Risk", Number(coa.riskScore || 0).toFixed(2)],
        ]),
        elem("div", { className: "coa-controls" }, [
          elem("textarea", {
            id: `coa-note-${coa.coaId}`,
            rows: 2,
            placeholder: "COA review justification",
          }),
          elem("div", { className: "button-row" }, [
            actionButton("Reject", "secondary", () => reviewCoa(coa, "Reject")),
            actionButton("Approve", "", () => reviewCoa(coa, "Approve"), blocked),
          ]),
        ]),
      ]),
    );
  });
}

function renderAgenticAdaptation() {
  clear(dom.agenticList);
  const adaptation = appState.agenticAdaptation;
  if (!adaptation) {
    dom.agenticList.append(empty("Run AI adaptation with current evidence text."));
    return;
  }

  const state = adaptation.stateSnapshot || {};
  dom.agenticList.append(
    elem("article", { className: "rec-card" }, [
      elem("div", { className: "card-title" }, [
        elem("h3", { text: "Latent State" }),
        elem("span", { className: "pill proposed", text: adaptation.model || "AI" }),
      ]),
      facts([
        ["Task mastery", Number(state.taskMastery || 0).toFixed(2)],
        ["Sensemaking", Number(state.sensemaking || 0).toFixed(2)],
        ["Systems thinking", Number(state.systemsThinking || 0).toFixed(2)],
        ["Fatigue", Number(state.fatigueLoad || 0).toFixed(2)],
      ]),
      elem("p", { className: "meta", text: state.rationale || "No rationale returned." }),
    ]),
  );

  (adaptation.candidateActions || []).forEach((candidate) => {
    const audit = candidate.safetyAudit || {};
    const decision = audit.decision || "WARN";
    const blocked = decision === "BLOCK";
    dom.agenticList.append(
      elem("article", { className: "rec-card" }, [
        elem("div", { className: "card-title" }, [
          elem("h3", { text: candidate.action }),
          elem("span", { className: `pill ${blocked ? "blocked" : decision === "PASS" ? "approved" : "deferred"}`, text: decision }),
        ]),
        facts([
          ["Target", candidate.targetDimension],
          ["Score", Number(candidate.objectiveTerms?.objectiveScore || 0).toFixed(2)],
          ["Safety", Number(candidate.objectiveTerms?.safetyRisk || 0).toFixed(2)],
        ]),
        elem("p", { text: (candidate.rationale || []).join(" ") }),
        elem("p", { className: "meta", text: audit.explanation || "No audit explanation returned." }),
      ]),
    );
  });

  if (adaptation.aarCard) {
    dom.agenticList.append(
      elem("article", { className: "lesson-row" }, [
        elem("div", { className: "card-title" }, [
          elem("strong", { text: "AAR Preview" }),
          elem("span", { className: "pill", text: "Draft" }),
        ]),
        elem("p", { text: (adaptation.aarCard.nextTrainingObjectives || []).join(" ") }),
        elem("p", { className: "meta", text: "Human approval required before any scenario action." }),
      ]),
    );
  }
}

function renderEvents() {
  clear(dom.eventsList);
  if (!appState.events.length) {
    dom.eventsList.append(empty("No update events."));
    return;
  }
  appState.events.slice().reverse().forEach((event) => {
    dom.eventsList.append(
      elem("div", { className: "event-row" }, [
        elem("strong", { text: `${event.operation} | ${event.objectType}` }),
        elem("span", { text: event.objectId }),
        elem("span", { className: "meta", text: `${event.actorId} | ${formatTime(event.occurredAt)}` }),
      ]),
    );
  });
}

function renderPolicyChecks(checks) {
  const list = elem("div", { className: "policy-list" });
  checks.forEach((check) => {
    list.append(
      elem("div", { className: "policy-item" }, [
        elem("span", { className: `policy-dot ${check.passed ? "" : "failed"}` }),
        elem("span", { text: `${check.name}: ${check.detail}` }),
      ]),
    );
  });
  return list;
}

function facts(items) {
  return elem(
    "div",
    { className: "facts" },
    items.map(([label, value]) =>
      elem("div", { className: "fact" }, [elem("span", { text: label }), elem("strong", { text: value })]),
    ),
  );
}

function pill(value) {
  const normalized = String(value || "Proposed").toLowerCase();
  const className =
    normalized === "approved"
      ? "approved"
      : normalized === "rejected"
        ? "rejected"
        : normalized === "deferred"
          ? "deferred"
          : "proposed";
  return elem("span", { className: `pill ${className}`, text: formatEnum(value) });
}

function actionButton(label, className, handler, disabled = false) {
  const button = elem("button", { type: "button", className, text: label });
  button.disabled = disabled;
  button.addEventListener("click", handler);
  return button;
}

async function api(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    "X-API-Key": appState.apiKey,
    ...(options.headers || {}),
  };
  const response = await fetch(path, { ...options, headers });
  const contentType = response.headers.get("content-type") || "";
  const body = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    throw new Error(formatError(body, response.status));
  }
  return body;
}

function formatError(body, status) {
  if (body && typeof body === "object" && "detail" in body) {
    return Array.isArray(body.detail) ? JSON.stringify(body.detail) : body.detail;
  }
  return `System 3 request failed: ${status}`;
}

function setStatus(status, message) {
  setText(dom.connectionStatus, status);
  if (message) {
    showToast(message, status === "Error");
  }
}

let toastTimer = null;
function showToast(message, isError = false) {
  if (!message) {
    return;
  }
  dom.toast.textContent = message;
  dom.toast.classList.toggle("error", isError);
  dom.toast.classList.add("visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    dom.toast.classList.remove("visible");
  }, 3200);
}

function elem(tag, options = {}, children = []) {
  const node = document.createElement(tag);
  Object.entries(options).forEach(([key, value]) => {
    if (value === undefined || value === null) {
      return;
    }
    if (key === "text") {
      node.textContent = value;
    } else if (key === "className") {
      node.className = value;
    } else {
      node.setAttribute(key, value);
    }
  });
  children.forEach((child) => {
    node.append(typeof child === "string" ? document.createTextNode(child) : child);
  });
  return node;
}

function empty(message) {
  return elem("div", { className: "empty", text: message });
}

function clear(node) {
  node.replaceChildren();
}

function setText(node, value) {
  node.textContent = value;
}

function decisionPastTense(decision) {
  if (decision === "Approve") {
    return "approved";
  }
  if (decision === "Reject") {
    return "rejected";
  }
  if (decision === "Defer") {
    return "deferred";
  }
  return String(decision || "updated").toLowerCase();
}

function formatEnum(value) {
  return String(value || "")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/_/g, " ");
}

function formatTime(value) {
  if (!value) {
    return "unknown time";
  }
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}
