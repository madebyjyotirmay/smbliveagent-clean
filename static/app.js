const state = {
  analysis: null,
  campaigns: [],
  editingId: null,
  busyId: null,
  runBusy: false,
  planBusy: false,
  plan: null,
  planSnapshotId: null,
  errors: new Map(),
};
const $ = (id) => document.getElementById(id);
const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8787" : "";

function apiUrl(path) {
  return `${API_BASE}${path}`;
}

function requestError(error) {
  if (error instanceof TypeError && /fetch/i.test(error.message)) {
    return "Cannot reach the local agent server. Start it with python3 server.py, then open http://127.0.0.1:8787/.";
  }
  return error.message || "The request could not be completed.";
}

function money(value) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency", currency: "INR", maximumFractionDigits: 0,
  }).format(value || 0);
}

function escapeHtml(value) {
  const node = document.createElement("span");
  node.textContent = value ?? "";
  return node.innerHTML;
}

function statusLabel(status) {
  return {
    suggested: "Suggested",
    awaiting_approval: "Awaiting send permission",
    approved: "Approved",
    rejected: "Rejected",
    stale: "Needs recalculation",
  }[status] || status;
}

function sourceLabel(source) {
  return source?.startsWith("Vertex AI Gemini") ? source : "Deterministic fallback";
}

function eligibilitySummary(campaign) {
  const cohort = campaign.cohort || "selected";
  const service = campaign.service_family || "relevant services";
  if (/one-time|new/i.test(cohort)) {
    return `Recent first-time ${service} customers who have not yet returned and are suitable for a second-visit prompt.`;
  }
  if (/at risk|lapsed|win.back/i.test(`${cohort} ${campaign.objective || ""}`)) {
    return `${service} customers whose time since last visit has passed their expected service cycle.`;
  }
  if (/festival|new year|diwali|season/i.test(`${campaign.objective || ""} ${campaign.offer || ""}`)) {
    return `${service} customers whose service history and timing fit the upcoming seasonal window.`;
  }
  return `${cohort} customers whose expected ${service} service date is approaching or has passed.`;
}

function shortTime(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

function planStatusLabel(status) {
  return {
    awaiting_owner: "Owner input needed",
    materialized: "Initiatives prepared",
    monitoring: "Monitoring",
    blocked: "Policy blocked",
    failed: "Run failed safely",
    running: "Investigating",
  }[status] || status || "Not run";
}

function decisionLabel(decision) {
  return {
    act: "Act",
    monitor: "Monitor",
    ask_owner: "Ask owner",
    no_action: "No action",
  }[decision] || "No terminal decision";
}

function toolLabel(name) {
  return {
    get_business_snapshot: "Business snapshot",
    compare_business_periods: "Period comparison",
    list_growth_opportunities: "Opportunity scan",
    inspect_opportunity: "Opportunity inspection",
    get_campaign_history: "Campaign history",
    sample_customer_behavior_profiles: "Behavior profile sample",
  }[name] || name;
}

function toolSummary(call) {
  const result = call.result || {};
  if (call.tool_name === "get_business_snapshot") {
    return `${result.visits?.customer_count ?? 0} customer profiles · ${result.visits?.completed ?? 0} completed visits`;
  }
  if (call.tool_name === "compare_business_periods") {
    return result.baseline_available ? "Compared the latest two complete snapshots" : "No earlier complete baseline available";
  }
  if (call.tool_name === "list_growth_opportunities") {
    return `${result.opportunities?.length ?? 0} policy-eligible opportunities returned`;
  }
  if (call.tool_name === "inspect_opportunity") {
    return result.suppressed ? "Details privacy-suppressed" : `${result.audience_count ?? 0} profiles · ${result.confidence || "unknown"} confidence`;
  }
  if (call.tool_name === "get_campaign_history") {
    return `${result.campaigns?.length ?? 0} relevant prior campaigns found`;
  }
  if (call.tool_name === "sample_customer_behavior_profiles") {
    return result.suppressed ? "Sample privacy-suppressed" : `${result.sampled_count ?? 0} pseudonymous behavior profiles sampled`;
  }
  return "Sanitized result recorded";
}

function renderAgentPlan(plan) {
  state.plan = plan && plan.id ? plan : null;
  $("planLoading").hidden = state.plan?.status !== "running";
  $("planEmpty").hidden = Boolean(state.plan);
  $("planContent").hidden = !state.plan;
  if (!state.plan) {
    $("planContent").innerHTML = "";
    return;
  }
  const draft = plan.plan || {};
  const critique = plan.critique || {};
  const validation = plan.validation || {};
  const observations = draft.observations || [];
  const hypotheses = draft.hypotheses || [];
  const toolCalls = plan.tool_calls || [];
  const maxRound = Math.max(0, ...toolCalls.map((call) => call.round_number || 0));
  const validationReached = Boolean(plan.validation);
  const validationText = !validationReached
    ? "Validation not reached"
    : validation.valid
      ? "Passed deterministic validation"
      : `${validation.violations?.length || 0} guardrail issues found`;
  const evidenceHtml = toolCalls.length ? toolCalls.map((call) => `
    <details class="evidence-item">
      <summary>
        <span class="evidence-round">${String(call.round_number).padStart(2, "0")}</span>
        <span><strong>${escapeHtml(toolLabel(call.tool_name))}</strong><small>${escapeHtml(toolSummary(call))}</small></span>
        <code>${escapeHtml(call.result_id)}</code>
      </summary>
      <div class="evidence-body">
        <p><strong>Gemini requested</strong> ${escapeHtml(JSON.stringify(call.arguments))}</p>
        ${(call.warnings || []).map((warning) => `<p class="evidence-warning">${escapeHtml(warning)}</p>`).join("")}
        <pre>${escapeHtml(JSON.stringify(call.result, null, 2))}</pre>
      </div>
    </details>`).join("") : '<p class="empty-copy">No tool evidence was recorded before this run ended.</p>';
  const observationsHtml = observations.length ? observations.map((item) => `
    <li><span class="confidence ${escapeHtml(item.confidence)}">${escapeHtml(item.confidence)}</span><div><p>${escapeHtml(item.claim)}</p><small>${escapeHtml((item.evidence_refs || []).join(" · "))}</small></div></li>`).join("") : '<li class="empty-copy">No evidence-backed observations were returned.</li>';
  const hypothesesHtml = hypotheses.length ? hypotheses.map((item) => `
    <article><span>${escapeHtml(item.id)}</span><div><strong>${escapeHtml(item.statement)}</strong><p>${escapeHtml(item.test)}</p></div></article>`).join("") : '<p class="empty-copy">No ideas to try were recorded.</p>';
  const questionsHtml = (plan.owner_questions || []).length ? `
    <div class="owner-questions"><p class="eyebrow">Questions blocking a better plan</p>${plan.owner_questions.map((item) => `
      <article><strong>${escapeHtml(item.question)}</strong><small>Required input: ${escapeHtml(item.required_field)}</small></article>`).join("")}</div>` : "";
  const initiativesHtml = (plan.initiatives || []).length ? `
    <div class="plan-initiatives"><p class="eyebrow">Validated initiatives</p>${plan.initiatives.map((item) => `
      <article><span>0${item.rank}</span><div><strong>${escapeHtml(item.objective)}</strong><p>${escapeHtml(item.rationale)}</p><small>${escapeHtml(item.success_metric)} · ${item.observation_days} day window · offer ${escapeHtml(item.offer_id)}</small></div></article>`).join("")}</div>` : "";
  const criticIssues = critique.issues || [];
  const guardrailHtml = `
    <div class="guardrail-card ${validation.valid ? "valid" : "invalid"}">
      <div><span aria-hidden="true">${validation.valid ? "✓" : "!"}</span><div><strong>${escapeHtml(validationText)}</strong><p>Policy ${escapeHtml(plan.policy_version)} · ${criticIssues.length} critic issue${criticIssues.length === 1 ? "" : "s"}</p></div></div>
      ${(validation.violations || []).length ? `<ul>${validation.violations.map((item) => `<li><strong>${escapeHtml(item.code)}</strong> ${escapeHtml(item.message)}</li>`).join("")}</ul>` : ""}
      ${plan.error ? `<p class="plan-failure">${escapeHtml(plan.error)}</p>` : ""}
    </div>`;

  $("planContent").innerHTML = `
    <div class="plan-outcome">
      <div><span class="plan-status ${escapeHtml(plan.status)}">${escapeHtml(planStatusLabel(plan.status))}</span><h3>${escapeHtml(plan.executive_summary || (plan.status === "running" ? "Gemini is still investigating this snapshot." : "The planning run ended before a strategy was produced."))}</h3></div>
      <div class="decision-stamp"><span>Decision</span><strong>${escapeHtml(decisionLabel(plan.decision))}</strong></div>
    </div>
    <div class="plan-provenance"><span>Plan #${plan.id}</span><span>${escapeHtml(plan.model_version)}</span><span>${escapeHtml(plan.prompt_version)}</span><span>${escapeHtml(shortTime(plan.completed_at || plan.started_at))}</span></div>
    <ol class="planning-trace" aria-label="Planning trace">
      <li><span>01</span><div><strong>Triggered</strong><p>${escapeHtml(plan.trigger_type)} on analytical snapshot #${plan.snapshot_run_id}</p></div></li>
      <li><span>02</span><div><strong>Investigated</strong><p>${toolCalls.length} tool calls across ${maxRound} rounds</p></div></li>
      <li><span>03</span><div><strong>Proposed</strong><p>${escapeHtml(decisionLabel(plan.decision))}</p></div></li>
      <li><span>04</span><div><strong>Guarded</strong><p>${escapeHtml(validationText)}</p></div></li>
    </ol>
    <div class="plan-grid">
      <section class="investigation-ledger" aria-labelledby="investigation-title"><div class="plan-subhead"><p class="eyebrow">Investigation ledger</p><h3 id="investigation-title">What Gemini chose to inspect</h3><span>Sanitized evidence, not hidden reasoning</span></div>${evidenceHtml}</section>
      <aside class="plan-judgment">
        <div><p class="eyebrow">What we noticed</p><ul class="observation-list">${observationsHtml}</ul></div>
        <div><p class="eyebrow">Ideas to try</p><div class="hypothesis-list">${hypothesesHtml}</div></div>
        ${guardrailHtml}
      </aside>
    </div>
    ${questionsHtml}${initiativesHtml}`;
}

async function loadLatestPlan(snapshotId) {
  state.planSnapshotId = snapshotId;
  try {
    const response = await fetch(apiUrl(`/api/plans/latest?snapshot_id=${encodeURIComponent(snapshotId)}`));
    const plan = await responseJson(response);
    if (state.planSnapshotId === snapshotId) renderAgentPlan(plan);
  } catch (error) {
    $("planError").textContent = requestError(error);
  }
}

async function runGeminiPlan() {
  if (state.planBusy || !state.analysis?.run_id) return;
  state.planBusy = true;
  $("planError").textContent = "";
  $("runPlanButton").disabled = true;
  $("runPlanButton").textContent = "Reviewing your salon data…";
  $("planEmpty").hidden = true;
  $("planContent").hidden = true;
  $("planLoading").hidden = false;
  try {
    const response = await fetch(apiUrl("/api/planning-runs"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        trigger_type: "monday_review", snapshot_id: state.analysis.run_id, force_review: true,
      }),
    });
    let result = await responseJson(response);
    if (result.job_id) {
      while (result.status === "running") {
        await new Promise(resolve => setTimeout(resolve, 1000));
        result = await responseJson(await fetch(apiUrl(`/api/jobs/${result.job_id}`)));
      }
      if (result.status === "failed") throw new Error(result.error);
      result = result.result;
    }
    const [planResponse, campaignsResponse] = await Promise.all([
      fetch(apiUrl(`/api/plans/${result.plan_id}`)),
      fetch(apiUrl("/api/campaigns")),
    ]);
    const [plan, campaignQueue] = await Promise.all([
      responseJson(planResponse), responseJson(campaignsResponse),
    ]);
    renderAgentPlan(plan);
    state.campaigns = campaignQueue.campaigns || [];
    state.editingId = null;
    state.busyId = null;
    state.errors.clear();
    renderCampaignReviewState();
    if (plan.status !== 'failed') requestNavigation({section:'campaigns',run_id:state.analysis.run_id});
  } catch (error) {
    $("planLoading").hidden = true;
    $("planEmpty").hidden = !state.plan;
    $("planContent").hidden = !state.plan;
    $("planError").textContent = requestError(error);
  } finally {
    state.planBusy = false;
    $("runPlanButton").disabled = false;
    $("runPlanButton").textContent = "Review campaign ideas";
  }
}

async function readFile(file) { return file ? file.text() : ""; }

async function responseJson(response) {
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The request could not be completed.");
  return data;
}

function renderMetrics(analysis) {
  const s = analysis.summary;
  const pending = state.campaigns.filter((campaign) => ["suggested", "awaiting_approval"].includes(campaign.status)).length;
  const atRisk = (analysis.cohorts || []).find((item) => item.name === "At risk")?.count || 0;
  $("metrics").innerHTML = [
    ["Customers watched", s.customers, "Complete CRM profiles"],
    ["Customers at risk", atRisk, "Needs retention attention"],
    ["Revenue observed", money(s.revenue), "Across the current snapshot"],
    ["Decisions waiting", pending, pending ? "Owner review required" : "Nothing needs you now"],
  ].map(([label, value, context]) => `<article><p>${label}</p><strong>${value}</strong><small>${context}</small></article>`).join("");
  $("navCampaignCount").textContent = pending;
}

function renderCampaignReviewState() {
  const pending = state.campaigns.filter(
    (campaign) => ["suggested", "awaiting_approval"].includes(campaign.status)
  ).length;
  $("agentState").textContent = pending ? "Waiting for owner" : "Monitoring";
  $("brief-title").textContent = pending
    ? `${pending} campaign${pending === 1 ? "" : "s"} waiting for your decision`
    : "The agent is monitoring the next change";
  renderMetrics(state.analysis);
  renderCampaigns();
}

function renderPulse(events) {
  if (!events?.length) {
    $("growthPulse").innerHTML = '<li class="empty-copy">Run a new cycle to create the campaign analysis bulletin.</li>';
    return;
  }
  const stageLabels = {
    baseline_observed: "Audience model",
    cohort_movement: "Audience model",
    cohort_stable: "Audience model",
    portfolio_ranked: "Opportunity ranking",
    campaign_prepared: "Campaign creation",
    run_completed: "Analysis complete",
  };
  $("growthPulse").innerHTML = events.map((event, index) => `
    <li class="pulse-item ${escapeHtml(event.severity)}">
      <span class="pulse-step">${String(index + 1).padStart(2, "0")}</span>
      <div><small>${escapeHtml(stageLabels[event.event_type] || "Campaign analysis")}</small><strong>${escapeHtml(event.title)}</strong><p>${escapeHtml(event.detail)}</p><time>${escapeHtml(shortTime(event.created_at))}</time></div>
    </li>`).join("");
}

function renderInbox(items) {
  if (!items?.length) {
    $("agentInbox").innerHTML = '<div class="empty-copy"><p>Nothing requires attention.</p><span>The agent will check the next complete snapshot.</span></div>';
    return;
  }
  $("agentInbox").innerHTML = items.map((item) => `
    <article class="inbox-item ${escapeHtml(item.severity)}">
      <span>${escapeHtml(item.kind)}</span>
      <strong>${escapeHtml(item.title)}</strong>
      <p>${escapeHtml(item.detail)}</p>
      <small>${escapeHtml(item.action)}</small>
    </article>`).join("");
}

function renderOpportunities(opportunities) {
  if (!opportunities?.length) {
    $("opportunities").innerHTML = '<p class="empty-copy">No persisted opportunity ranking exists for this older run. Select Analyse change to create one.</p>';
    return;
  }
  $("opportunities").innerHTML = opportunities.map((item) => `
    <article class="opportunity ${item.selected ? "selected" : ""}">
      <div class="opportunity-rank">${item.selected ? `0${item.rank}` : "—"}</div>
      <div class="opportunity-main">
        <div><span class="cohort-label">${escapeHtml(item.cohort)}</span><h3>${escapeHtml(item.service_family)}</h3></div>
        <p>${escapeHtml(item.rationale)}</p>
      </div>
      <dl>
        <div><dt>Audience</dt><dd>${item.audience_count}</dd></div>
        <div><dt>Planning value</dt><dd>${money(item.expected_value)}</dd></div>
        <div><dt>Confidence</dt><dd>${escapeHtml(item.confidence)}</dd></div>
      </dl>
      <span class="selection-label">${item.selected ? "Selected" : "Observed"}</span>
    </article>`).join("");
}

function renderCampaignCard(campaign) {
  const isSuggested = campaign.status === "suggested";
  const isPending = campaign.status === "awaiting_approval";
  const editing = state.editingId === campaign.id;
  const busy = state.busyId === campaign.id;
  const readiness = campaign.suppression_summary || {};
  const error = state.errors.get(campaign.id) || "";
  const editor = editing && isPending ? `
    <div class="campaign-editor">
      <label for="campaignMessage-${campaign.id}">Edit WhatsApp message</label>
      <textarea id="campaignMessage-${campaign.id}" maxlength="280" aria-describedby="editorHelp-${campaign.id}">${escapeHtml(campaign.message)}</textarea>
      <div class="editor-meta"><span id="editorHelp-${campaign.id}">Use {{first_name}} exactly once.</span><span data-count-for="${campaign.id}">${campaign.message.length}/280</span></div>
      <div class="campaign-actions">
        <button type="button" data-action="save-edit" data-id="${campaign.id}" ${busy ? "disabled" : ""}>${busy ? "Saving…" : "Save edit"}</button>
        <button type="button" class="secondary" data-action="cancel-edit" data-id="${campaign.id}" ${busy ? "disabled" : ""}>Cancel</button>
      </div>
    </div>` : "";
  const suggestionActions = isSuggested ? `
    <div class="campaign-actions" aria-label="Campaign proposal decision">
      <button type="button" data-action="create" data-id="${campaign.id}" ${busy ? "disabled" : ""}>${busy ? "Creating…" : "Create draft"}</button>
      <button type="button" class="danger" data-action="reject" data-id="${campaign.id}" ${busy ? "disabled" : ""}>Reject suggestion</button>
    </div>` : "";
  const actions = isPending && !editing ? `
    <div class="campaign-actions" aria-label="Campaign decision">
      <button type="button" data-action="approve" data-id="${campaign.id}" ${busy ? "disabled" : ""}>${busy ? "Saving…" : "Approve for sending"}</button>
      <button type="button" class="secondary" data-action="edit" data-id="${campaign.id}" ${busy ? "disabled" : ""}>Edit</button>
      <button type="button" class="secondary" data-action="refine" data-id="${campaign.id}" ${busy ? "disabled" : ""}>${busy ? "Working…" : "Refine with Gemini"}</button>
      <button type="button" class="danger" data-action="reject" data-id="${campaign.id}" ${busy ? "disabled" : ""}>Reject</button>
    </div>` : "";
  return `
    <article class="campaign-card" data-campaign-id="${campaign.id}">
      <div class="campaign-topline"><span>Priority ${campaign.priority_score ? Math.round(campaign.priority_score).toLocaleString("en-IN") : "—"}</span><span class="campaign-status ${escapeHtml(campaign.status)}">${escapeHtml(statusLabel(campaign.status))}</span></div>
      <p class="campaign-tag">${escapeHtml(campaign.cohort)} · ${escapeHtml(campaign.service_family || "Service")}</p>
      <h3>${escapeHtml(campaign.objective)}</h3>
      <p class="offer">${escapeHtml(campaign.offer)}</p>
      <blockquote>${escapeHtml(campaign.message)}</blockquote>
      <dl class="campaign-facts">
        <div><dt>Audience</dt><dd>${campaign.audience_count ?? "—"}</dd></div>
        <div><dt>Planning value</dt><dd>${money(campaign.expected_value)}</dd></div>
        <div><dt>Success metric</dt><dd>${escapeHtml(campaign.success_metric || "Bookings")}</dd></div>
        <div><dt>Offer window</dt><dd>${campaign.expiry_days ? `${campaign.expiry_days} days` : "Policy-set"}</dd></div>
      </dl>
      <details>
        <summary>Why this audience is eligible</summary>
        <div class="eligibility-basis">
          <p><strong>Customer fit</strong> ${escapeHtml(eligibilitySummary(campaign))}</p>
          <p><strong>Campaign fit</strong> No upcoming booking or overlapping active campaign was found for this audience.</p>
          <p><strong>Decision basis</strong> Cohort, service cadence, relevance, and offer policy were evaluated from the latest complete snapshot.</p>
        </div>
      </details>
      <div class="readiness ${campaign.delivery_readiness === "ready" ? "ready" : "blocked"}">
        <strong>${campaign.delivery_readiness === "ready" ? "Delivery ready" : "Draft-only safety state"}</strong>
        <p>${escapeHtml(readiness.blocker || "External delivery remains disabled in the prototype.")}</p>
      </div>
      <p class="risk"><strong>Principal risk</strong> ${escapeHtml(campaign.principal_risk || "Relevance must be reviewed by the owner.")}</p>
      <p class="source">${escapeHtml(sourceLabel(campaign.source))}</p>
      ${editor}${suggestionActions}${actions}<p class="error" role="alert">${escapeHtml(error)}</p>
    </article>`;
}

function renderCampaigns() {
  if (!state.campaigns.length) {
    $("campaignQueue").innerHTML = '<div class="empty-copy"><p>No campaigns are ready.</p><span>Select Analyse change to rank the current portfolio.</span></div>';
    return;
  }
  $("campaignQueue").innerHTML = state.campaigns.map(renderCampaignCard).join("");
}

function renderBars(target, rows) {
  const highest = Math.max(...rows.map((row) => row.count), 1);
  $(target).innerHTML = rows.map((row) => `<div class="bar-row"><span>${escapeHtml(row.name)}</span><div><i style="width:${Math.max(8, row.count / highest * 100)}%"></i></div><b>${row.count}</b></div>`).join("");
}

function render(analysis) {
  state.analysis = analysis;
  const event = (analysis.seasonal_events || []).find(event => event.days_until_event >= 0);
  $("seasonal").hidden = !event;
  if (event) {
    const formatDate = value => new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(`${value}T12:00:00Z`));
    $("seasonal-days").textContent = event.days_until_event;
    $("seasonal-title").textContent = `${event.event_name} planning window ${event.planning_status === 'active' ? 'is open.' : event.planning_status === 'upcoming' ? 'opens next.' : 'is closing.'}`;
    $("seasonal-summary").textContent = `${event.event_name}: ${formatDate(event.event_date)} · Snapshot: ${formatDate(event.as_of_date)}. Audiences use service history and eligibility policy.`;
    $("seasonal-status").textContent = event.planning_status === 'active' ? 'Planning active' : 'Watching';
  }
  state.campaigns = analysis.campaigns || (analysis.recommended_campaign ? [analysis.recommended_campaign] : []);
  state.editingId = null;
  state.busyId = null;
  state.errors.clear();
  const status = analysis.agent_status || {};
  $("agentBriefText").textContent = analysis.idempotent_replay
    ? `Run #${analysis.run_id} was reused because the source and policy version are unchanged.`
    : `Run #${analysis.run_id} compared the latest complete snapshot, ranked opportunities, and recorded its actions.`;
  $("nextCheck").textContent = status.next_check || "Daily at 06:00 · Monday at 09:00";
  $("runMeta").textContent = `Policy ${status.policy_version || "legacy"} · ${status.trigger || "manual"}`;
  renderCampaignReviewState();
  renderPulse(analysis.growth_pulse || []);
  renderInbox(analysis.agent_inbox || []);
  renderOpportunities(analysis.opportunities || []);
  $("candidates").innerHTML = (analysis.candidates || []).map((item) => `<div class="candidate"><div class="rail ${item.cohort === "At risk" ? "risk" : ""}"></div><div><strong>${escapeHtml(item.name)}</strong><p>${escapeHtml(item.favourite)} · ${item.visits} visits · ${money(item.total)} lifetime</p></div><div class="timing"><b>${item.days_since}d</b><span>since visit</span></div><div class="action"><span>${escapeHtml(item.cohort)}</span><p>${escapeHtml(item.action)}</p></div></div>`).join("");
  renderBars("cohorts", analysis.cohorts || []);
  renderBars("services", analysis.service_mix || []);
  loadLatestPlan(analysis.run_id);
  $("emptyState").hidden = true;
  $("dashboard").hidden = false;
}

async function decideCampaign(id, action, extra = {}) {
  if (state.busyId) return;
  state.busyId = id;
  state.errors.delete(id);
  renderCampaigns();
  try {
    const response = await fetch(apiUrl(`/api/campaigns/${id}/decision`), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, expected_version: state.campaigns.find(c => c.id === id)?.version, ...extra }),
    });
    const updated = await responseJson(response);
    state.campaigns = state.campaigns.map((campaign) => campaign.id === id ? updated : campaign);
    state.editingId = null;
  } catch (error) {
    state.errors.set(id, requestError(error));
  } finally {
    state.busyId = null;
    renderCampaignReviewState();
  }
}

async function refineCampaign(id) {
  if (state.busyId) return;
  const campaign = state.campaigns.find((item) => item.id === id);
  if (!campaign) return;
  state.busyId = id;
  state.errors.delete(id);
  renderCampaigns();
  try {
    const response = await fetch(apiUrl("/api/gemini-draft"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ analysis: state.analysis, campaign, campaign_id: id }),
    });
    const updated = await responseJson(response);
    state.campaigns = state.campaigns.map((item) => item.id === id ? updated : item);
  } catch (error) {
    state.errors.set(id, requestError(error));
  } finally {
    state.busyId = null;
    renderCampaigns();
  }
}

async function runProactiveCheck() {
  if (state.runBusy) return;
  state.runBusy = true;
  $("runError").textContent = "";
  $("runNowButton").disabled = true;
  $("runNowButton").textContent = "Analysing changes…";
  try {
    const response = await fetch(apiUrl("/api/run-proactive"), { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    const result = await responseJson(response);
    render(result);
    requestNavigation({section:'campaigns',run_id:result.run_id});
  } catch (error) {
    $("runError").textContent = requestError(error);
  } finally {
    state.runBusy = false;
    $("runNowButton").disabled = false;
    $("runNowButton").textContent = "Analyse change";
  }
}

["customers", "appointments"].forEach((kind) => $(kind + "File").addEventListener("change", (event) => {
  $(kind + "Name").textContent = event.target.files[0]?.name || "Choose file";
}));

$("runNowButton").addEventListener("click", runProactiveCheck);
$("runPlanButton").addEventListener("click", runGeminiPlan);

$("analyseButton").addEventListener("click", async () => {
  const customers_csv = await readFile($("customersFile").files[0]);
  const appointments_csv = await readFile($("appointmentsFile").files[0]);
  $("error").textContent = "";
  $("analyseButton").disabled = true;
  $("analyseButton").textContent = "Reading snapshot…";
  try {
    const response = await fetch(apiUrl("/api/run-agent"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customers_csv, appointments_csv }),
    });
    const result = await responseJson(response);
    render(result);
    requestNavigation({section:'campaigns',run_id:result.run_id});
  } catch (error) {
    $("error").textContent = requestError(error);
  } finally {
    $("analyseButton").disabled = false;
    $("analyseButton").textContent = "Run uploaded snapshot";
  }
});

$("campaignQueue").addEventListener("input", (event) => {
  if (!event.target.matches("textarea[id^='campaignMessage-']")) return;
  const id = Number(event.target.id.split("-").pop());
  const counter = document.querySelector(`[data-count-for='${id}']`);
  if (counter) counter.textContent = `${event.target.value.length}/280`;
});

$("campaignQueue").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const id = Number(button.dataset.id);
  const action = button.dataset.action;
  if (action === "create") {
    decideCampaign(id, "create");
  } else if (action === "edit") {
    state.editingId = id;
    renderCampaigns();
    $(`campaignMessage-${id}`).focus();
  } else if (action === "cancel-edit") {
    state.editingId = null;
    renderCampaigns();
  } else if (action === "save-edit") {
    decideCampaign(id, "edit", { message: $(`campaignMessage-${id}`).value });
  } else if (action === "approve") {
    decideCampaign(id, "approve");
  } else if (action === "refine") {
    refineCampaign(id);
  } else if (action === "reject" && window.confirm("Reject this campaign? It will leave the approval queue.")) {
    decideCampaign(id, "reject");
  }
});

let refreshTask = null, pendingNavigation = null, viewGeneration = 0;
const dashboardBusy = () => state.editingId || state.busyId || state.runBusy || state.planBusy;
function deferDashboardRefresh() {
  clearTimeout(window.deferredDashboardRefresh);
  window.deferredDashboardRefresh = setTimeout(() => window.dispatchEvent(new Event('dashboard-committed')), 1000);
}
async function refreshDashboard() {
  if (dashboardBusy()) { deferDashboardRefresh(); return false; }
  if (refreshTask) return refreshTask;
  const generation = viewGeneration;
  const task = (async () => {
    const latest = await responseJson(await fetch(apiUrl('/api/latest')));
    if (generation !== viewGeneration) return false;
    if (dashboardBusy()) { deferDashboardRefresh(); return false; }
    if (latest.run_id) render(latest);
    return true;
  })();
  refreshTask = task;
  try { return await task; }
  finally { if (refreshTask === task) refreshTask = null; }
}
async function requestNavigation(request) {
  if (request.run_id && request.run_id !== state.analysis?.run_id) {
    pendingNavigation = request;
    if (!await refreshDashboard()) return;
    if (request !== pendingNavigation) return;
    if (request.run_id !== state.analysis?.run_id) { pendingNavigation = null; return; }
    pendingNavigation = null;
  }
  DashboardNavigation.focus(document, request);
}
function showPlanningProgress() {
  $('planEmpty').hidden = true; $('planContent').hidden = true;
  $('planError').textContent = ''; $('planLoading').hidden = false;
}
window.addEventListener('live-planning', showPlanningProgress);
window.addEventListener('dashboard-committed', async event => {
  if (event.detail?.type === 'planning.started' && !event.detail.replayed) { showPlanningProgress(); return; }
  if (DashboardNavigation.completed(event.detail)) pendingNavigation = {section:'campaigns',run_id:event.detail.run_id};
  try {
    if (!await refreshDashboard()) return;
    const request = pendingNavigation;
    pendingNavigation = null;
    if (request) await requestNavigation(request);
  } catch (error) { $('liveStatus').textContent = requestError(error); }
});
function showAgentSteps(event) {
  event?.preventDefault();
  requestNavigation({section:'steps'});
}
document.querySelectorAll('a[href="#agent-trace"]').forEach(link => link.addEventListener('click', showAgentSteps));
window.addEventListener('live-focus', event => {
  requestNavigation(event.detail).catch(error => { $('liveStatus').textContent = requestError(error); });
});
refreshDashboard().catch(error => { $('runError').textContent = requestError(error); });

function clearDemoView() {
  viewGeneration++; pendingNavigation = null; refreshTask = null;
  clearTimeout(window.deferredDashboardRefresh);
  state.editingId = null; state.busyId = null; state.plan = null;
  state.planSnapshotId = null; state.errors.clear();
  $('agent-trace').open = false; $('analysis-bulletin').open = false;
  sessionStorage.removeItem('pendingLiveAction');
}
window.addEventListener('demo-reset', clearDemoView);
$('resetDemoButton').addEventListener('click', () => {
  if (state.editingId || state.busyId || state.runBusy || state.planBusy) {
    $('runError').textContent = 'Finish or cancel the current edit and wait for running work before resetting.';
    return;
  }
  $('resetDemoDialog').showModal();
});
$('cancelResetDemo').addEventListener('click', () => $('resetDemoDialog').close());
$('confirmResetDemo').addEventListener('click', async () => {
  $('resetDemoDialog').close();
  $('runError').textContent = '';
  $('resetDemoButton').disabled = true;
  $('resetDemoButton').textContent = 'Resetting demo…';
  try {
    await responseJson(await fetch('/api/demo/reset', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({confirm:true}),
    }));
    clearDemoView();
    window.dispatchEvent(new Event('demo-reset'));
    render(await responseJson(await fetch('/api/latest')));
  } catch (error) { $('runError').textContent = requestError(error); }
  finally { $('resetDemoButton').disabled = false; $('resetDemoButton').textContent = 'Reset demo'; }
});
