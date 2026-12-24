import { escapeHtml, icon, renderSkeletonCards, runWithButtonLoading, showToast } from '../utils/dom.js';
import { formatHumanDate, formatIsoDatesInText } from '../utils/format.js';
import { getUiCopy } from '../utils/i18n.js';
import { apiClient } from '../services/apiClient.js';

function normalizeTopicKey(rec) {
  const rk = String(rec?.rule_key || '').trim().toLowerCase();
  if (rk) return rk;
  const txt = `${rec?.title || ''} ${rec?.explanation || ''}`.toLowerCase();
  if (txt.includes('hba1c')) return 'checkup:diabetes_hba1c_screening';
  if (txt.includes('ferritin') || txt.includes('cbc') || txt.includes('hemoglobin')) return 'consult:cbc_anemia_eval';
  if (txt.includes('blood pressure') || txt.includes('resting checks')) return 'checkup:hypertension_repeat_bp';
  if (txt.includes('allergy-safe') || txt.includes('nutrition')) return 'lifestyle:general_preventive';
  const cat = String(rec?.category || '').trim().toLowerCase();
  const title = String(rec?.title || '').replace(/\s+/g, ' ').trim().toLowerCase();
  return `${cat}::${title}`;
}

export function deduplicateRecommendations(items) {
  const seen = new Set();
  const out = [];
  for (const r of items || []) {
    const topicKey = normalizeTopicKey(r);
    const catTitle = `${String(r?.category || '').trim().toLowerCase()}::${String(r?.title || '').replace(/\s+/g, ' ').trim().toLowerCase()}`;
    if (seen.has(topicKey) || seen.has(catTitle)) continue;
    seen.add(topicKey);
    seen.add(catTitle);
    out.push(r);
  }
  return out;
}

function formatCategoryLabel(category, t) {
  const c = String(category || 'checkup').toLowerCase();
  if (c === 'consultation') return t.catConsultation;
  if (c === 'lifestyle') return t.catLifestyle;
  if (c === 'emergency') return t.catEmergency;
  return t.catCheckup;
}

function formatUrgencyMeta(urgency, t) {
  const u = String(urgency || 'routine').toLowerCase();
  if (u === 'urgent') return { label: t.urgUrgent, cls: 'rec-urg--urgent' };
  if (u === 'prompt') return { label: t.urgPrompt, cls: 'rec-urg--prompt' };
  return { label: t.urgRoutine, cls: 'rec-urg--routine' };
}

function formatHumanHeadline(rec, isClinician = false) {
  const rk = String(rec?.rule_key || '').toLowerCase();
  const rawTitle = String(rec?.title || '').trim();
  if (rk === 'checkup:diabetes_hba1c_screening') {
    return 'Schedule an HbA1c blood test';
  }
  if (rk === 'consult:cbc_anemia_eval') {
    const hbMatch = rawTitle.match(/([\d.]+\s*g\/dL)/i) || String(rec?.explanation || '').match(/([\d.]+\s*g\/dL)/i);
    const drMatch = String(rec?.explanation || '').match(/(Dr\.\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)/);
    const hbTxt = hbMatch ? ` (${hbMatch[1]})` : '';
    if (isClinician) {
      return `Review low hemoglobin${hbTxt} and anemia workup`;
    }
    const withWho = drMatch ? drMatch[1] : 'your doctor';
    return `Discuss low hemoglobin${hbTxt} with ${withWho}`;
  }
  if (rk === 'checkup:hypertension_repeat_bp') {
    return 'Confirm blood pressure with repeat resting checks';
  }
  if (rk === 'lifestyle:general_preventive') {
    return 'Maintain allergy-safe nutrition, iron timing & activity';
  }
  const base = rawTitle.replace(/\s*\([^)]*screening[^)]*\)/gi, '').trim();
  return isClinician ? base : base.replace(/\s+with your clinician$/i, ' with your doctor').trim();
}

function formatReasonSnippet(text, lang = 'en') {
  let s = String(text || '').replace(/\s+/g, ' ').trim();
  if (!s) return 'Based on your saved health records.';
  s = s
    .replace(/\(\s*(\d+\/\d+\s*mmHg)\s*\((\d{4}-\d{2}-\d{2})\)\s*\)/gi, 'of $1 on $2')
    .replace(/\(\s*(\d+\/\d+\s*mmHg\s+on\s+\d{4}-\d{2}-\d{2})\s*\)/gi, 'of $1')
    .replace(/(\d+\/\d+\s*mmHg)\s*\((\d{4}-\d{2}-\d{2})\)/gi, '$1 on $2');
  s = formatIsoDatesInText(s, lang);
  const sentences = s.split(/(?<=[.!?])\s+/).slice(0, 2).join(' ');
  return sentences.length > 260 ? `${sentences.slice(0, 257).trimEnd()}...` : sentences;
}

function formatTierMeta(tier, abstained, t) {
  if (abstained || !tier) return { label: t.tierNeedsData, tone: 'neutral' };
  const low = String(tier).toLowerCase();
  if (low.includes('high') || low.includes('crisis') || low.includes('stage 2')) {
    return { label: low.includes('stage 2') ? 'Stage 2' : t.tierHigh, tone: 'high' };
  }
  if (low.includes('moderate')) return { label: t.tierModerate, tone: 'warn' };
  if (low.includes('elevated') || low.includes('stage 1')) {
    return { label: low.includes('stage 1') ? 'Stage 1' : t.tierElevated, tone: 'warn' };
  }
  if (low.includes('normal')) return { label: t.tierNormal, tone: 'good' };
  if (low.includes('low')) return { label: t.tierLow, tone: 'good' };
  return { label: String(tier), tone: 'info' };
}

function buildMetricLine(kind, riskItem, summary, metrics, lang = 'en') {
  const res = riskItem?.result || {};
  const inputs = riskItem?.inputs || {};

  if (kind === 'diabetes') {
    const parts = [];
    if (res.score !== undefined && res.score !== null) {
      parts.push(`IDRS ${res.score}/100`);
    }
    const gluPts = metrics?.blood_glucose?.points || [];
    const fastingVals = gluPts
      .filter((p) => String(p.label || '').toLowerCase().includes('fasting'))
      .map((p) => Number(p.value))
      .filter((n) => Number.isFinite(n));
    if (fastingVals.length >= 2) {
      const lo = Math.min(...fastingVals);
      const hi = Math.max(...fastingVals);
      parts.push(lo === hi ? `Glucose ${lo} mg/dL` : `Glucose ${lo}–${hi} mg/dL`);
    } else if (gluPts.length) {
      const lastG = gluPts[gluPts.length - 1];
      parts.push(`Glucose ${lastG.value} ${lastG.unit || 'mg/dL'}`);
    } else if (Number(inputs.waist_cm) >= 40) {
      parts.push(`Waist ${inputs.waist_cm} cm`);
    }
    return parts.join(' · ') || 'Run screening to compute IDRS score';
  }

  if (kind === 'hypertension') {
    const bpPts = metrics?.blood_pressure?.points || [];
    const latestBp = bpPts.length ? bpPts[bpPts.length - 1] : null;
    const sys = inputs.systolic_bp ?? latestBp?.value;
    const dia = inputs.diastolic_bp ?? latestBp?.diastolic;
    const rawBpDate = latestBp?.date || String(riskItem?.created_at || '').slice(0, 10);
    const bpDate = rawBpDate ? formatHumanDate(rawBpDate, lang) : '';
    if (sys && dia) {
      return `Latest BP ${sys}/${dia} mmHg${bpDate ? ` · ${bpDate}` : ''}`;
    }
    return 'No resting BP reading recorded';
  }

  const cholPts = metrics?.cholesterol?.points || [];
  const chol = inputs.total_cholesterol_mg_dl ?? (cholPts.length ? cholPts[cholPts.length - 1].value : null);
  if (chol != null) {
    return `Total Cholesterol ${chol} mg/dL`;
  }
  const bpSys = inputs.systolic_bp ?? (metrics?.blood_pressure?.points || []).slice(-1)[0]?.value;
  if (bpSys) {
    return `Non-lab screen · BP ${bpSys} mmHg`;
  }
  return summary?.patient_overview?.age ? `Age ${summary.patient_overview.age}y · Non-lab screen` : 'Non-lab factor screen';
}

function buildOfflineRiskFallback(state) {
  const vitals = state.fullProfile?.vitals || state.fullProfile?.vital_measurements || [];
  const latestBp = vitals.find((v) => v.bp_systolic && v.bp_diastolic);
  const glu = state.glucoseReadings || [];
  return {
    patient_overview: {
      age: state.patient?.age || 44,
      last_analysis_date: state.patient?.lastUpdated || new Date().toISOString().slice(0, 10),
      completeness_pct: state.demoWaistCm ? 86 : 71
    },
    risk_analysis: [
      {
        condition: 'Type 2 Diabetes (IDRS Screening)',
        inputs: { waist_cm: state.demoWaistCm || null },
        result: { score: state.demoWaistCm ? 40 : 30, risk_tier: 'Moderate', abstained: false }
      },
      {
        condition: 'Hypertension Screening',
        inputs: { systolic_bp: latestBp?.bp_systolic || 122, diastolic_bp: latestBp?.bp_diastolic || 78 },
        created_at: latestBp?.measured_at || '2026-11-24',
        result: { risk_tier: 'Elevated', abstained: false }
      },
      {
        condition: 'Cardiovascular Risk Screening',
        inputs: { total_cholesterol_mg_dl: null, systolic_bp: latestBp?.bp_systolic || 122 },
        result: { risk_tier: 'Low', variant: 'non_laboratory', abstained: false }
      }
    ],
    missing_information: [
      ...(state.demoWaistCm ? [] : [{ field_key: 'waist_cm', target_route: 'follow-up' }]),
      { field_key: 'lab_reports', target_route: 'documents' }
    ],
    metrics: {
      blood_glucose: {
        points: glu.map((g) => ({
          date: String(g.measured_at || '').slice(0, 10),
          value: Number(g.value_mg_dl ?? g.display_value ?? 108),
          unit: 'mg/dL',
          label: g.context || 'fasting'
        }))
      },
      blood_pressure: {
        points: latestBp
          ? [{ date: String(latestBp.measured_at || '').slice(0, 10), value: latestBp.bp_systolic, diastolic: latestBp.bp_diastolic }]
          : [{ date: '2026-11-24', value: 122, diastolic: 78 }]
      },
      cholesterol: { points: [] }
    }
  };
}

function getOfflineRecommendationsFallback(store) {
  const s = store.getState();
  if (Array.isArray(s.demoRecommendations) && s.demoRecommendations.length) {
    return s.demoRecommendations;
  }
  const initial = [
    {
      recommendation_id: 'rec-demo-cbc',
      rule_key: 'consult:cbc_anemia_eval',
      category: 'consultation',
      title: 'Review CBC indices (Hemoglobin 11.4 g/dL), serum ferritin, and B12 with your clinician',
      explanation: 'November CBC report shows low Hemoglobin (11.4 g/dL) alongside 3-week fatigue and oral iron supplementation; discuss ferritin, MCV, and vitamin B12 testing with Dr. Kavita Rao.',
      supporting_patient_data: ['Hemoglobin: 11.4 g/dL (2026-11-21 CBC PDF)', 'Suspected Iron-Deficiency Anemia', 'Persistent fatigue (3 weeks)'],
      supporting_evidence: { guideline_name: 'Primary Care Anemia & CBC Evaluation Protocol' },
      evidence_limitations: 'Lab sheet findings support clinician discussion; confirm indices before altering iron dosage.',
      urgency: 'prompt',
      review_status: 'pending_review',
      status: 'pending'
    },
    {
      recommendation_id: 'rec-demo-hba1c',
      rule_key: 'checkup:diabetes_hba1c_screening',
      category: 'checkup',
      title: 'Schedule HbA1c (Glycated Hemoglobin) and follow-up fasting glucose screening',
      explanation: 'Type 2 Diabetes (IDRS) screening indicates Moderate risk alongside fasting glucose readings of 105–108 mg/dL, with no HbA1c result recorded yet.',
      supporting_patient_data: ['Type 2 Diabetes (IDRS Screening): Moderate', 'Fasting Glucose: 105–108 mg/dL', 'Family history: Father with Type 2 Diabetes'],
      supporting_evidence: { guideline_name: 'ICMR Guidelines for Management of Type 2 Diabetes / IDRS' },
      evidence_limitations: 'Screening score only; clinician confirms diagnostic test timing.',
      urgency: 'prompt',
      review_status: 'pending_review',
      status: 'pending'
    },
    {
      recommendation_id: 'rec-demo-bp',
      rule_key: 'checkup:hypertension_repeat_bp',
      category: 'checkup',
      title: 'Confirm Elevated blood pressure reading with repeat resting checks',
      explanation: 'Baseline clinic reading (122/78 mmHg on 2026-11-24) falls in the Elevated screening range; log resting BP checks on separate days and confirm lipid panel follow-up.',
      supporting_patient_data: ['Hypertension Screening: Elevated', 'Latest BP: 122/78 mmHg (2026-11-24)', 'Lipid Profile: Not recorded in structured labs'],
      supporting_evidence: { guideline_name: 'Indian Guidelines on Hypertension (IGH-IV) / ACC-AHA BP Screening' },
      evidence_limitations: 'Single reading only; home or clinic repeat readings required.',
      urgency: 'routine',
      review_status: 'pending_review',
      status: 'pending'
    },
    {
      recommendation_id: 'rec-demo-lifestyle',
      rule_key: 'lifestyle:general_preventive',
      category: 'lifestyle',
      title: 'Maintain allergy-safe nutrition, iron absorption timing, and moderate activity',
      explanation: 'Balanced meals with whole grains and iron-rich foods, 7–8 hours sleep, and 3x/week walking support energy recovery while avoiding Penicillin and separating tea/coffee from iron tablets.',
      supporting_patient_data: ['Allergies checked: Penicillin', 'Medication timing reviewed: Ferrous Ascorbate', 'Activity: Moderate (3x/week walking)'],
      supporting_evidence: { guideline_name: 'ICMR-NIN Dietary Guidelines for Indians / WHO Physical Activity Guidelines' },
      evidence_limitations: 'General wellness guidance only; does not alter prescribed medications.',
      urgency: 'routine',
      review_status: 'clinician_reviewed',
      status: 'completed'
    }
  ];
  store.state.demoRecommendations = initial;
  store.persist();
  return initial;
}

export function renderFollowUpPage(state) {
  const t = getUiCopy(state?.preferredLanguage);
  const isClinician = state?.role === 'clinician';
  const subtitle = isClinician ? (t.recPageSubtitleClinician || t.recPageSubtitle) : t.recPageSubtitle;
  return `
    <div class="rec-shell" data-patient-id="${escapeHtml(state.patientId || '')}">
      <header class="rec-header">
        <div class="rec-header__main">
          <h1 id="pers-rec-heading" class="rec-header__title">${escapeHtml(t.recPageTitle)}</h1>
          <p class="rec-header__subtitle">${escapeHtml(subtitle)}</p>
          <p id="rec-meta-line" class="rec-header__meta num-tabular">${escapeHtml(t.lastUpdated)}: —</p>
        </div>
        <div class="rec-header__actions">
          <button type="button" class="btn btn--primary btn--sm" id="rec-refresh-analysis-btn">
            ${icon('refresh', 'ui-ico', 15)}
            <span>${escapeHtml(t.refreshAnalysis)}</span>
          </button>
        </div>
      </header>

      <p class="rec-disclaimer" role="note">
        ${icon('shield', 'ui-ico', 14)}
        <span>${escapeHtml(t.clinicalDisclaimer)}</span>
      </p>

      <div id="rec-page-body" class="rec-sections">
        ${renderSkeletonCards(3, 'Loading health risk snapshot and recommendations')}
      </div>

      <dialog id="rec-waist-dialog" class="rec-dialog" aria-labelledby="rec-waist-dialog-title">
        <h2 id="rec-waist-dialog-title" class="card-title" style="margin-bottom:8px;">${escapeHtml(t.waistDialogTitle)}</h2>
        <p class="card-subtitle" style="margin:0 0 14px;">${escapeHtml(t.waistDialogDesc)}</p>
        <form id="rec-waist-form">
          <div class="field" style="margin-bottom:14px;">
            <label for="risk-waist-input" class="field__label">${escapeHtml(t.waistLabel)}</label>
            <input id="risk-waist-input" type="number" min="40" max="200" step="0.5" class="field__input num-tabular" placeholder="e.g., 92" required />
          </div>
          <div style="display:flex;justify-content:flex-end;gap:10px;">
            <button type="button" id="rec-waist-cancel-btn" class="btn btn--secondary btn--sm">${escapeHtml(t.cancel)}</button>
            <button type="submit" id="rec-waist-save-btn" class="btn btn--primary btn--sm">${escapeHtml(t.saveRescreen)}</button>
          </div>
        </form>
      </dialog>

      <dialog id="rec-lipid-dialog" class="rec-dialog" aria-labelledby="rec-lipid-dialog-title">
        <h2 id="rec-lipid-dialog-title" class="card-title" style="margin-bottom:8px;">${escapeHtml(t.lipidDialogTitle)}</h2>
        <p class="card-subtitle" style="margin:0 0 14px;">${escapeHtml(t.lipidDialogDesc)}</p>
        <form id="rec-lipid-form">
          <div class="field" style="margin-bottom:14px;">
            <label for="rec-lipid-file" class="field__label">Lab Report File (PDF, PNG, JPG, WEBP)</label>
            <input id="rec-lipid-file" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" class="field__input" required />
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
            <a href="#/documents" class="rec-missing-link" id="rec-open-records-link">${escapeHtml(t.openRecordsLink)} &rarr;</a>
            <div style="display:flex;gap:10px;">
              <button type="button" id="rec-lipid-cancel-btn" class="btn btn--secondary btn--sm">${escapeHtml(t.cancel)}</button>
              <button type="submit" id="rec-lipid-upload-btn" class="btn btn--primary btn--sm">${escapeHtml(t.lipidUploadBtn)}</button>
            </div>
          </div>
        </form>
      </dialog>
    </div>
  `;
}

export function bindFollowUpPage(root, store) {
  const bodyEl = root.querySelector('#rec-page-body');
  const metaLineEl = root.querySelector('#rec-meta-line');
  const refreshBtn = root.querySelector('#rec-refresh-analysis-btn');

  const waistDialog = root.querySelector('#rec-waist-dialog');
  const waistForm = root.querySelector('#rec-waist-form');
  const waistInput = root.querySelector('#risk-waist-input');
  const waistSaveBtn = root.querySelector('#rec-waist-save-btn');
  const waistCancelBtn = root.querySelector('#rec-waist-cancel-btn');

  const lipidDialog = root.querySelector('#rec-lipid-dialog');
  const lipidForm = root.querySelector('#rec-lipid-form');
  const lipidFileInput = root.querySelector('#rec-lipid-file');
  const lipidUploadBtn = root.querySelector('#rec-lipid-upload-btn');
  const lipidCancelBtn = root.querySelector('#rec-lipid-cancel-btn');

  const state = store.getState();
  const patientId = state.patientId || state.patient?.id || '';
  const isClinician = state.role === 'clinician';
  const t = getUiCopy(state.preferredLanguage);

  let activeFilter = 'pending';
  let expandedIds = new Set();
  let riskSummary = null;
  let allRecs = [];

  waistCancelBtn?.addEventListener('click', () => waistDialog?.close());
  lipidCancelBtn?.addEventListener('click', () => lipidDialog?.close());
  root.querySelector('#rec-open-records-link')?.addEventListener('click', () => lipidDialog?.close());

  function updateMetaLine() {
    if (!metaLineEl) return;
    const ov = riskSummary?.patient_overview || {};
    const latestRecDate = allRecs
      .map((r) => String(r.updated_at || r.created_at || '').slice(0, 10))
      .filter(Boolean)
      .sort()
      .pop();
    const rawDate = ov.last_analysis_date || latestRecDate;
    const lastDate = rawDate ? formatHumanDate(rawDate, state.preferredLanguage) : t.notYetRun;
    const pct = ov.completeness_pct ?? 0;
    metaLineEl.textContent = `${t.lastUpdated}: ${lastDate} · ${pct}% ${t.dataComplete}`;
  }

  function renderSnapshotHtml() {
    const risks = riskSummary?.risk_analysis || [];
    const missing = riskSummary?.missing_information || [];
    const metrics = riskSummary?.metrics || {};
    const waistMissing = missing.some((m) => m.field_key === 'waist_cm');
    const labsMissing = missing.some((m) => m.field_key === 'lab_reports');
    const bpMissing = missing.some((m) => m.field_key === 'blood_pressure');

    const slots = [
      {
        kind: 'diabetes',
        title: t.condDiabetes,
        item: risks.find((r) => /diabetes|idrs/i.test(String(r.condition || ''))),
        missingAction: (r) => (waistMissing || !(Number(r?.inputs?.waist_cm) >= 50)) ? { action: 'waist', label: t.addWaistLink } : null
      },
      {
        kind: 'hypertension',
        title: t.condHypertension,
        item: risks.find((r) => /hypertension/i.test(String(r.condition || ''))),
        missingAction: (r) => (bpMissing || r?.inputs?.systolic_bp == null) ? { action: 'bp', label: t.addBpLink } : null
      },
      {
        kind: 'cardiovascular',
        title: t.condCardiovascular,
        item: risks.find((r) => /cardiovascular|cvd/i.test(String(r.condition || ''))),
        missingAction: (r) => (labsMissing || r?.inputs?.total_cholesterol_mg_dl == null) ? { action: 'lipid', label: t.uploadLipidLink } : null
      }
    ];

    const snapshotTitle = isClinician
      ? (t.riskSnapshotHeadingClinician || t.riskSnapshotHeading)
      : t.riskSnapshotHeading;

    return `
      <section class="rec-section" aria-labelledby="rec-snapshot-heading">
        <h2 id="rec-snapshot-heading" class="rec-section__heading">${escapeHtml(snapshotTitle)}</h2>
        <div class="rec-risk-row">
          ${slots
            .map((slot) => {
              const r = slot.item || null;
              const res = r?.result || {};
              const tier = formatTierMeta(res.risk_tier, res.abstained, t);
              const metricLine = buildMetricLine(slot.kind, r, riskSummary, metrics, state.preferredLanguage);
              const missingPrompt = slot.missingAction(r);

              return `
                <article class="rec-risk-card">
                  <div class="rec-risk-card__top">
                    <strong class="rec-risk-card__name">${escapeHtml(slot.title)}</strong>
                    <span class="rec-status-indicator rec-status-indicator--${tier.tone}">
                      <span class="rec-dot" aria-hidden="true"></span>
                      <span>${escapeHtml(tier.label)}</span>
                    </span>
                  </div>
                  <p class="rec-risk-card__metric num-tabular">${escapeHtml(metricLine)}</p>
                  ${
                    missingPrompt
                      ? `<button type="button" class="rec-missing-link" data-missing-action="${escapeHtml(missingPrompt.action)}">${escapeHtml(missingPrompt.label)}</button>`
                      : `<span class="rec-inputs-complete">${icon('check', 'ui-ico', 13)}<span>${escapeHtml(t.inputsComplete)}</span></span>`
                  }
                </article>
              `;
            })
            .join('')}
        </div>
      </section>
    `;
  }

  function renderRecommendationsSectionHtml() {
    const pendingCount = allRecs.filter((r) => String(r.status || 'pending').toLowerCase() === 'pending').length;
    const completedCount = allRecs.filter((r) => String(r.status || '').toLowerCase() === 'completed').length;
    const dismissedCount = allRecs.filter((r) => String(r.status || '').toLowerCase() === 'dismissed').length;
    const allCount = allRecs.length;

    if (activeFilter === 'dismissed' && dismissedCount === 0) {
      activeFilter = 'pending';
    }

    const filtered = allRecs.filter((r) => {
      const s = String(r.status || 'pending').toLowerCase();
      return activeFilter === 'all' || s === activeFilter;
    });

    const tabs = [
      { key: 'pending', label: `${t.filterPending} (${pendingCount})` },
      { key: 'completed', label: `${t.filterCompleted} (${completedCount})` },
      { key: 'all', label: `${t.filterAll} (${allCount})` }
    ];
    if (dismissedCount > 0) {
      tabs.push({ key: 'dismissed', label: `${t.filterDismissed} (${dismissedCount})` });
    }

    return `
      <section class="rec-section" aria-labelledby="rec-list-heading">
        <div class="rec-list-head">
          <h2 id="rec-list-heading" class="rec-section__heading">${escapeHtml(t.recsListHeading)}</h2>
          <div class="rec-segmented" role="tablist" aria-label="Filter recommendations">
            ${tabs
              .map(
                (tab) => `
              <button type="button"
                      class="rec-seg-btn ${activeFilter === tab.key ? 'is-active' : ''}"
                      data-rec-filter="${tab.key}"
                      role="tab"
                      aria-selected="${activeFilter === tab.key ? 'true' : 'false'}">
                ${escapeHtml(tab.label)}
              </button>`
              )
              .join('')}
          </div>
        </div>

        <div class="rec-cards-list">
          ${
            filtered.length
              ? filtered
                  .map((r, idx) => {
                    const statusNorm = String(r.status || 'pending').toLowerCase();
                    const isCompleted = statusNorm === 'completed';
                    const isDismissed = statusNorm === 'dismissed';
                    const isPending = statusNorm === 'pending';
                    const urg = formatUrgencyMeta(r.urgency, t);
                    const cat = formatCategoryLabel(r.category, t);
                    const headline = formatHumanHeadline(r, isClinician);
                    const reason = formatReasonSnippet(r.explanation, state.preferredLanguage);
                    const recId = String(r.recommendation_id || `rec-${idx}`);
                    const detailsOpen = expandedIds.has(recId);
                    const patientData = Array.isArray(r.supporting_patient_data)
                      ? r.supporting_patient_data.filter(Boolean).map((d) => formatIsoDatesInText(d, state.preferredLanguage))
                      : [];
                    const guideline = r.supporting_evidence?.guideline_name || r.clinical_justification || 'Clinical guidance';
                    const scopeNote = String(r.evidence_limitations || 'Clinician review required').trim().replace(/\.+$/, '');
                    const reviewText = r.review_status === 'clinician_reviewed' ? t.clinicianReviewed : t.awaitingReview;

                    return `
                      <article class="rec-item-card ${isCompleted ? 'is-completed' : ''} ${isDismissed ? 'is-dismissed' : ''}">
                        <div class="rec-item-card__top">
                          <div class="rec-item-card__content">
                            <div class="rec-item-card__meta">
                              <span class="rec-cat-text">${escapeHtml(cat)}</span>
                              <span class="rec-urg ${urg.cls}">
                                <span class="rec-dot" aria-hidden="true"></span>
                                <span>${escapeHtml(urg.label)}</span>
                              </span>
                            </div>

                            <h3 class="rec-item-card__title">
                              ${isCompleted ? `<span class="rec-done-icon" aria-hidden="true">${icon('checkCircle', 'ui-ico', 16)}</span>` : ''}
                              <span>${escapeHtml(headline)}</span>
                            </h3>

                            <p class="rec-item-card__reason">${escapeHtml(reason)}</p>
                          </div>

                          <div class="rec-item-card__actions">
                            ${
                              isPending
                                ? `
                                  <button type="button" class="btn btn--sm rec-mark-done-btn" data-rec-status="completed" data-rec-id="${escapeHtml(recId)}">${icon('check', 'ui-ico', 14)}<span>${escapeHtml(t.markDone)}</span></button>
                                  <button type="button" class="rec-dismiss-link" data-rec-status="dismissed" data-rec-id="${escapeHtml(recId)}">${escapeHtml(t.dismiss)}</button>
                                `
                                : `<button type="button" class="btn btn--secondary btn--sm" data-rec-status="pending" data-rec-id="${escapeHtml(recId)}">${escapeHtml(t.reopen)}</button>`
                            }
                            ${
                              isClinician && r.review_status !== 'clinician_reviewed'
                                ? `<button type="button" class="btn btn--secondary btn--sm" data-rec-review="${escapeHtml(recId)}">${escapeHtml(t.clinicianSignOff)}</button>`
                                : ''
                            }
                          </div>
                        </div>

                        <div class="rec-item-card__footer">
                          <button type="button"
                                  class="rec-why-btn"
                                  data-why-toggle="${escapeHtml(recId)}"
                                  aria-expanded="${detailsOpen ? 'true' : 'false'}"
                                  aria-controls="rec-why-panel-${idx}">
                            <span>${escapeHtml(t.whyRecommended)}</span>
                            ${icon('chevronDown', 'rec-why-chevron', 14)}
                          </button>

                          <div id="rec-why-panel-${idx}" class="rec-why-panel" ${detailsOpen ? '' : 'hidden'}>
                            <dl class="rec-why-dl">
                              ${
                                patientData.length
                                  ? `<div><dt>${escapeHtml(t.basedOnLabel)}</dt><dd>${escapeHtml(patientData.join(' · '))}</dd></div>`
                                  : ''
                              }
                              <div><dt>${escapeHtml(t.guidelineLabel)}</dt><dd>${escapeHtml(guideline)}</dd></div>
                              <div><dt>${escapeHtml(t.scopeLabel)}</dt><dd>${escapeHtml(scopeNote)} &middot; ${escapeHtml(reviewText)}</dd></div>
                            </dl>
                          </div>
                        </div>
                      </article>
                    `;
                  })
                  .join('')
              : `
                <div class="rec-empty">
                  <p class="rec-empty__title">${escapeHtml(activeFilter === 'pending' ? t.noPendingTitle : t.noFilteredTitle)}</p>
                  <p class="card-subtitle">${escapeHtml(activeFilter === 'pending' ? t.noPendingSub : t.noFilteredSub)}</p>
                </div>
              `
          }
        </div>
      </section>
    `;
  }

  function renderPageBody() {
    if (!bodyEl) return;
    updateMetaLine();
    bodyEl.innerHTML = `${renderSnapshotHtml()}${renderRecommendationsSectionHtml()}`;
    bindBodyEvents();
  }

  function bindBodyEvents() {
    if (!bodyEl) return;

    bodyEl.querySelectorAll('[data-missing-action]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const action = btn.getAttribute('data-missing-action');
        if (action === 'waist') {
          if (waistInput) waistInput.value = '';
          waistDialog?.showModal();
          waistInput?.focus();
        } else if (action === 'lipid') {
          if (lipidFileInput) lipidFileInput.value = '';
          lipidDialog?.showModal();
        } else if (action === 'bp') {
          window.location.hash = '#/profile';
        }
      });
    });

    bodyEl.querySelectorAll('[data-rec-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeFilter = btn.getAttribute('data-rec-filter') || 'pending';
        renderPageBody();
      });
    });

    bodyEl.querySelectorAll('[data-why-toggle]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('data-why-toggle');
        if (expandedIds.has(id)) expandedIds.delete(id);
        else expandedIds.add(id);
        const panelId = btn.getAttribute('aria-controls');
        const panel = panelId ? bodyEl.querySelector(`#${panelId}`) : null;
        const isOpen = expandedIds.has(id);
        btn.setAttribute('aria-expanded', String(isOpen));
        if (panel) panel.hidden = !isOpen;
      });
    });

    bodyEl.querySelectorAll('[data-rec-status]').forEach((btn) => {
      btn.addEventListener('click', () =>
        runWithButtonLoading(btn, 'Saving...', async () => {
          const recId = btn.getAttribute('data-rec-id');
          const nextStatus = btn.getAttribute('data-rec-status');
          if (store.getState().backendOnline) {
            await apiClient.updateRecommendationStatus(recId, nextStatus, patientId);
            await loadAll({ regenerate: false });
          } else {
            const list = getOfflineRecommendationsFallback(store).map((item) =>
              item.recommendation_id === recId ? { ...item, status: nextStatus } : item
            );
            store.state.demoRecommendations = list;
            store.persist();
            allRecs = deduplicateRecommendations(list);
            renderPageBody();
          }
          showToast(
            nextStatus === 'completed'
              ? 'Recommendation marked done.'
              : nextStatus === 'dismissed'
                ? 'Recommendation dismissed.'
                : 'Recommendation reopened.'
          );
        })
      );
    });

    bodyEl.querySelectorAll('[data-rec-review]').forEach((btn) => {
      btn.addEventListener('click', () =>
        runWithButtonLoading(btn, 'Saving...', async () => {
          const recId = btn.getAttribute('data-rec-review');
          if (store.getState().backendOnline) {
            await apiClient.request(`/clinical/recommendations/${encodeURIComponent(recId)}`, {
              method: 'PATCH',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ patient_id: patientId, review_status: 'clinician_reviewed' })
            });
            await loadAll({ regenerate: false });
          } else {
            const list = getOfflineRecommendationsFallback(store).map((item) =>
              item.recommendation_id === recId ? { ...item, review_status: 'clinician_reviewed' } : item
            );
            store.state.demoRecommendations = list;
            store.persist();
            allRecs = deduplicateRecommendations(list);
            renderPageBody();
          }
          showToast('Recommendation marked clinician reviewed.');
        })
      );
    });
  }

  async function loadAll({ regenerate = false } = {}) {
    if (!store.getState().backendOnline) {
      riskSummary = buildOfflineRiskFallback(store.getState());
      allRecs = deduplicateRecommendations(getOfflineRecommendationsFallback(store));
      renderPageBody();
      return;
    }

    try {
      if (regenerate) {
        await apiClient.assessDiseaseRisk({ patient_id: patientId });
        await apiClient.generateRecommendations(patientId);
      }
      const [summaryRes, recsRes] = await Promise.all([
        apiClient.getRiskProgressSummary(patientId, '3M', '', ''),
        apiClient.listRecommendations(patientId)
      ]);
      riskSummary = summaryRes;
      allRecs = deduplicateRecommendations(recsRes?.recommendations || []);
      renderPageBody();
    } catch (err) {
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="error-state"><span>${escapeHtml(err.message || 'Unable to load recommendations.')}</span><button type="button" class="btn btn--secondary btn--sm" id="rec-retry-btn">Retry</button></div>`;
        bodyEl.querySelector('#rec-retry-btn')?.addEventListener('click', () => loadAll({ regenerate: false }));
      }
      showToast(err.message || 'Unable to load recommendations.');
    }
  }

  refreshBtn?.addEventListener('click', () =>
    runWithButtonLoading(refreshBtn, t.refreshing, async () => {
      await loadAll({ regenerate: true });
      showToast('Analysis and recommendations updated.');
    })
  );

  waistForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    const val = Number(waistInput?.value);
    if (!Number.isFinite(val) || val < 40 || val > 200) {
      showToast('Please enter a valid waist circumference between 40 and 200 cm.');
      return;
    }
    runWithButtonLoading(waistSaveBtn, t.refreshing, async () => {
      if (store.getState().backendOnline) {
        await apiClient.assessDiseaseRisk({ patient_id: patientId, waist_cm: val });
        await apiClient.generateRecommendations(patientId);
        waistDialog?.close();
        await loadAll({ regenerate: false });
      } else {
        store.state.demoWaistCm = val;
        store.persist();
        waistDialog?.close();
        await loadAll({ regenerate: false });
      }
      showToast('Waist circumference applied and risk snapshot updated.');
    });
  });

  lipidForm?.addEventListener('submit', (e) => {
    e.preventDefault();
    const file = lipidFileInput?.files?.[0];
    if (!file) return;
    runWithButtonLoading(lipidUploadBtn, t.refreshing, async () => {
      if (!store.getState().backendOnline) {
        lipidDialog?.close();
        showToast('Connect backend server to scan uploaded lab files.');
        return;
      }
      try {
        await apiClient.scanLabReport(file, { patientId });
      } catch {
        await apiClient.uploadDocument(file, 'Lab Report', patientId);
      }
      await apiClient.assessDiseaseRisk({ patient_id: patientId });
      await apiClient.generateRecommendations(patientId);
      lipidDialog?.close();
      await store.refreshFromBackend();
      await loadAll({ regenerate: false });
      showToast('Lab report uploaded and recommendations updated.');
    });
  });

  loadAll({ regenerate: false });
}
