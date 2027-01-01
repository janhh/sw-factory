"use strict";

const statusLabels = {
  planning: "Planlegges",
  awaiting_plan_approval: "Plan venter på godkjenning",
  implementing: "Implementeres",
  verifying: "Verifiseres",
  awaiting_verification_trust: "Verifisering venter på tillit",
  reviewing: "Kvalitetssikres",
  awaiting_final_approval: "Resultat venter på godkjenning",
  done: "Ferdig",
  blocked: "Blokkert",
};

const roleLabels = {
  factory: "Orkestrator",
  planner: "Planner",
  builder: "Builder",
  reviewer: "Reviewer",
};

const groups = {
  needs: ["awaiting_plan_approval", "awaiting_verification_trust", "awaiting_final_approval"],
  running: ["planning", "implementing", "verifying", "reviewing"],
  blocked: ["blocked"],
  done: ["done"],
};

const targetMeta = {
  opencode: {
    label: "OpenCode",
    emptyHint: "Start i OpenCode med:",
    emptyCommand: "/factory new Beskriv den første featuren",
    detailHeading: "Neste steg i OpenCode",
    approve: (id) => `/factory approve ${id}`,
    revise: (id) => `/factory revise ${id} <tilbakemelding>`,
    trust: (id) => `/factory verification ${id} trust`,
    guarded: (id) => `/factory verification ${id} guarded`,
  },
  antigravity: {
    label: "Antigravity",
    emptyHint: "Start i Antigravity (agy --agent factory) med:",
    emptyCommand: "/factory-new Beskriv den første featuren",
    detailHeading: "Neste steg i Antigravity",
    approve: (id) => `/factory-approve ${id}`,
    revise: (id) => `/factory-revise ${id} <tilbakemelding>`,
    trust: (id) => `/factory-verification ${id} trust`,
    guarded: (id) => `/factory-verification ${id} guarded`,
  },
};

let activeTarget = "opencode";
let features = [];
let selectedId = null;
let artifactRequest = 0;
let eventSource = null;
let pollingTimer = null;
let reconnectTimer = null;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value || "Ukjent";
  return new Intl.DateTimeFormat("nb-NO", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function groupFor(feature) {
  return Object.keys(groups).find((name) => groups[name].includes(feature.status)) || "blocked";
}

function setConnection(kind, text) {
  const connection = document.getElementById("connection");
  connection.className = `connection ${kind}`;
  connection.replaceChildren();
  connection.append(element("span", "connection-dot"), document.createTextNode(text));
}

function render() {
  const counts = {};
  for (const name of Object.keys(groups)) {
    const matching = features.filter((feature) => groupFor(feature) === name);
    counts[name] = matching.length;
    document.getElementById(`count-${name}`).textContent = matching.length;
    document.getElementById(`label-${name}`).textContent = matching.length;
    document.getElementById(`group-${name}`).hidden = matching.length === 0;
    const container = document.getElementById(`cards-${name}`);
    container.replaceChildren(...matching.map(cardFor));
  }
  document.getElementById("empty").hidden = features.length !== 0;
}

function cardFor(feature) {
  const card = element("button", `feature-card ${groupFor(feature)}`);
  card.type = "button";
  card.setAttribute("aria-label", `${feature.id}: ${feature.title}`);
  if (feature.id === selectedId) card.classList.add("selected");
  card.addEventListener("click", () => selectFeature(feature.id));

  const heading = element("div", "card-heading");
  heading.append(
    element("span", "feature-id", feature.id),
    element("span", `status-dot status-${feature.status}`, statusLabels[feature.status] || feature.status),
  );
  card.append(heading, element("h3", "", feature.title));
  card.append(element("p", "card-summary", feature.summary || "Ingen oppsummering."));
  const footer = element("div", "card-footer");
  footer.append(
    element("span", "", feature.current_role ? roleLabels[feature.current_role] || feature.current_role : "Venter på menneske"),
    element("time", "", formatDate(feature.updated_at)),
  );
  card.append(footer);
  return card;
}

async function fetchSnapshot() {
  try {
    const response = await fetch("/api/features", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    applySnapshot(await response.json());
  } catch (error) {
    setConnection("offline", "Kan ikke lese status");
  }
}

function currentTargetMeta() {
  return targetMeta[activeTarget] || targetMeta.opencode;
}

function updateTargetHints() {
  const meta = currentTargetMeta();
  const emptyHint = document.getElementById("empty-hint");
  const emptyCommand = document.getElementById("empty-command");
  const approvalHeading = document.getElementById("approval-heading");
  if (emptyHint) emptyHint.textContent = meta.emptyHint;
  if (emptyCommand) emptyCommand.textContent = meta.emptyCommand;
  if (approvalHeading) approvalHeading.textContent = meta.detailHeading;
}

function applySnapshot(snapshot) {
  if (snapshot.target && Object.prototype.hasOwnProperty.call(targetMeta, snapshot.target)) {
    activeTarget = snapshot.target;
  }
  updateTargetHints();
  features = Array.isArray(snapshot.features) ? snapshot.features : [];
  render();
  const errors = document.getElementById("errors");
  errors.replaceChildren();
  if (Array.isArray(snapshot.errors) && snapshot.errors.length) {
    errors.hidden = false;
    for (const item of snapshot.errors) {
      errors.append(element("p", "", `${item.path}: ${item.error}`));
    }
  } else {
    errors.hidden = true;
  }
  if (selectedId) {
    if (features.some((feature) => feature.id === selectedId)) {
      showDetail(selectedId);
      loadArtifacts(selectedId);
    } else {
      closeDetail();
    }
  }
}

async function selectFeature(featureId) {
  selectedId = featureId;
  render();
  showDetail(featureId);
  await loadArtifacts(featureId);
}

function showDetail(featureId) {
  const feature = features.find((item) => item.id === featureId);
  if (!feature) return;
  document.getElementById("detail").hidden = false;
  document.getElementById("detail-id").textContent = feature.id;
  document.getElementById("detail-title").textContent = feature.title;
  const status = document.getElementById("detail-status");
  status.className = `status-badge status-${feature.status}`;
  status.textContent = statusLabels[feature.status] || feature.status;
  document.getElementById("detail-summary").textContent = feature.summary || "Ingen oppsummering.";
  document.getElementById("detail-role").textContent = feature.current_role
    ? roleLabels[feature.current_role] || feature.current_role
    : "Ingen aktiv agent";
  document.getElementById("detail-updated").textContent = formatDate(feature.updated_at);
  document.getElementById("detail-tests").textContent = feature.test_summary || "Ikke registrert.";
  document.getElementById("detail-review").textContent = feature.review_summary || "Ikke registrert.";
  const pendingVerification = feature.pending_verification;
  const verificationRow = document.getElementById("detail-verification-profile-row");
  const verificationContextRow = document.getElementById("detail-verification-context-row");
  verificationRow.hidden = !pendingVerification;
  verificationContextRow.hidden = !pendingVerification;
  if (pendingVerification) {
    const description = pendingVerification.description ? ` — ${pendingVerification.description}` : "";
    const files = Array.isArray(pendingVerification.files) ? pendingVerification.files : [];
    const command = Array.isArray(pendingVerification.command) ? pendingVerification.command : [];
    document.getElementById("detail-verification-profile").textContent =
      `${pendingVerification.profile}${description}`;
    document.getElementById("detail-verification-context").textContent = [
      `Profilfil: ${pendingVerification.profile_path || "verification/profiles.json"}`,
      "Hashede script- og helper-filer:",
      ...files.map((file) => `- ${file}`),
      `Kommando: ${command.join(" ")}`,
      `Årsak: ${pendingVerification.reason}`,
      `SHA-256: ${pendingVerification.sha256}`,
    ].join("\n");
  }
  const blocker = document.getElementById("detail-blocker");
  blocker.hidden = !feature.blocker;
  blocker.textContent = feature.blocker || "";

  const needsApproval = groups.needs.includes(feature.status);
  document.getElementById("approval-help").hidden = !needsApproval;
  if (needsApproval) {
    const meta = currentTargetMeta();
    const verificationTrust = feature.status === "awaiting_verification_trust";
    document.getElementById("approval-command").textContent = verificationTrust
      ? meta.trust(feature.id)
      : meta.approve(feature.id);
    document.getElementById("alternative-label").textContent = verificationTrust
      ? "Fortsett med enkeltgodkjenninger:"
      : "For endringer:";
    document.getElementById("revision-command").textContent = verificationTrust
      ? meta.guarded(feature.id)
      : meta.revise(feature.id);
  }
}

async function loadArtifacts(featureId) {
  const request = ++artifactRequest;
  try {
    const response = await fetch(`/api/features/${encodeURIComponent(featureId)}/artifacts`, { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const artifacts = await response.json();
    if (request !== artifactRequest || selectedId !== featureId) return;
    document.getElementById("feature-artifact").textContent = artifacts.feature;
    document.getElementById("report-artifact").textContent = artifacts.report;
  } catch (error) {
    if (request !== artifactRequest) return;
    document.getElementById("feature-artifact").textContent = "Kunne ikke laste feature-artefaktet.";
    document.getElementById("report-artifact").textContent = "Kunne ikke laste leveranserapporten.";
  }
}

function closeDetail() {
  selectedId = null;
  artifactRequest += 1;
  document.getElementById("detail").hidden = true;
  render();
}

function stopPolling() {
  if (pollingTimer) window.clearInterval(pollingTimer);
  pollingTimer = null;
}

function startPolling() {
  if (pollingTimer) return;
  setConnection("pending", "Poller hvert 5. sekund");
  fetchSnapshot();
  pollingTimer = window.setInterval(fetchSnapshot, 5000);
}

function connectEvents() {
  if (reconnectTimer) window.clearTimeout(reconnectTimer);
  reconnectTimer = null;
  if (eventSource) eventSource.close();
  eventSource = new EventSource("/api/events");
  eventSource.addEventListener("open", () => {
    stopPolling();
    setConnection("live", "Sanntid tilkoblet");
  });
  eventSource.addEventListener("features", (event) => {
    try {
      applySnapshot(JSON.parse(event.data));
      setConnection("live", "Sanntid tilkoblet");
    } catch (error) {
      setConnection("offline", "Ugyldig statusdata");
    }
  });
  eventSource.addEventListener("error", () => {
    if (eventSource) eventSource.close();
    eventSource = null;
    startPolling();
    if (!reconnectTimer) reconnectTimer = window.setTimeout(connectEvents, 10000);
  });
}

document.getElementById("refresh").addEventListener("click", fetchSnapshot);
document.getElementById("close-detail").addEventListener("click", closeDetail);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && selectedId) closeDetail();
});

fetchSnapshot();
connectEvents();
