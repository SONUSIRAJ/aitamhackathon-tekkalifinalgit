import { escapeHtml, icon, renderSkeletonCards } from '../utils/dom.js';
import { getUiCopy } from '../utils/i18n.js';
import { apiClient } from '../services/apiClient.js';

function pillClassForTrend(status) {
  if (status === 'improving') return 'htc-pill--good';
  if (status === 'worsening') return 'htc-pill--high';
  if (status === 'stable') return 'htc-pill--good';
  if (status === 'mixed_context') return 'htc-pill--info';
  return 'htc-pill--neutral';
}

function trendLabel(status, t) {
  if (status === 'improving') return t.trendImproving;
  if (status === 'worsening') return t.trendWorsening;
  if (status === 'stable') return t.trendStable;
  if (status === 'mixed_context') return t.trendMixed;
  return t.trendInsufficient;
}

function formatPointContext(label) {
  const raw = String(label || '').trim();
  if (!raw) return '';
  const low = raw.toLowerCase();
  if (low === 'fasting') return 'Fasting';
  if (low === 'after_lunch') return 'After Lunch';
  if (low === 'after_breakfast') return 'After Breakfast';
  if (low === 'after_dinner') return 'After Dinner';
  if (low === 'before_lunch') return 'Before Lunch';
  if (low === 'before_dinner') return 'Before Dinner';
  return raw;
}

function deduplicateChartPoints(points) {
  const seen = new Set();
  const out = [];
  for (const p of points || []) {
    const key = `${p.date}|${p.value}|${p.label || ''}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(p);
    }
  }
  return out;
}

function buildInteractiveChartSvg(metric, t) {
  const points = deduplicateChartPoints(metric?.points || []);
  if (!points.length) {
    return `
      <div class="empty-state" style="padding:18px;text-align:center;">
        <p style="margin:0;font-weight:600;color:var(--color-navy-900);">No ${escapeHtml(metric?.title || 'metric')} readings in this window</p>
        <p class="card-subtitle" style="margin:4px 0 0;">Record a measurement or choose another date range.</p>
      </div>
    `;
  }

  const width = 620;
  const height = 185;
  const padX = 56;
  const padY = 26;
  const vals = points.map((p) => Number(p.value));
  const minVal = Math.min(...vals);
  const maxVal = Math.max(...vals);
  const span = maxVal - minVal || 1;

  const coords = points.map((p, idx) => {
    const x = points.length === 1 ? width / 2 : padX + (idx / (points.length - 1)) * (width - padX * 2);
    const y =
      points.length === 1
        ? height / 2
        : height - padY - ((Number(p.value) - minVal) / span) * (height - padY * 2);
    return { x: Number(x.toFixed(1)), y: Number(y.toFixed(1)), p };
  });

  const tickStep = Math.max(1, Math.ceil(coords.length / 5));
  const polyline = coords.map((c) => `${c.x},${c.y}`).join(' ');
  const isGlucose = metric?.id === 'blood_glucose';
  const seriesColor =
    metric?.id === 'blood_pressure'
      ? '#E11D48'
      : metric?.id === 'weight_bmi'
        ? '#059669'
        : '#0071E3';

  return `
    <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(metric.title)} trend chart" style="width:100%;height:auto;display:block;">
      <line x1="${padX}" y1="${padY}" x2="${width - padX}" y2="${padY}" stroke="rgba(15, 23, 42, 0.12)" stroke-dasharray="3 3" />
      <line x1="${padX}" y1="${height - padY}" x2="${width - padX}" y2="${height - padY}" stroke="rgba(15, 23, 42, 0.16)" />
      <text x="6" y="${padY + 4}" font-size="11" fill="#475569">${escapeHtml(String(maxVal))}</text>
      <text x="6" y="${height - padY}" font-size="11" fill="#475569">${escapeHtml(String(minVal))}</text>
      ${coords.length > 1 ? `<polyline fill="none" stroke="${seriesColor}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="${polyline}" />` : ''}
      ${coords
        .map((c, i) => {
          const showLabel = i === 0 || i === coords.length - 1 || i % tickStep === 0;
          const dateShort = String(c.p.date || '').slice(5);
          const ctx = isGlucose ? formatPointContext(c.p.label) : '';
          const bottomTxt = ctx ? `${dateShort} (${ctx})` : dateShort;
          return `
        <g class="htc-chart-point" tabindex="0" role="button"
           data-point-idx="${i}"
           aria-label="${escapeHtml(c.p.date)}: ${escapeHtml(String(c.p.value))} ${escapeHtml(c.p.unit || '')} ${escapeHtml(ctx)}">
          <circle cx="${c.x}" cy="${c.y}" r="5.5" fill="#FFFFFF" stroke="${seriesColor}" stroke-width="2.5" style="cursor:pointer;" />
          <text x="${c.x}" y="${(c.y - 11).toFixed(1)}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#0F172A">${escapeHtml(String(c.p.value))}</text>
          ${showLabel ? `<text x="${c.x}" y="${height - 6}" text-anchor="middle" font-size="10" fill="#475569">${escapeHtml(bottomTxt)}</text>` : ''}
        </g>`;
        })
        .join('')}
    </svg>
    <div id="htc-chart-tooltip" class="htc-chart-tooltip">
      ${metric?.trend?.context_note ? `${escapeHtml(metric.trend.context_note)} &middot; ` : ''}${escapeHtml(t.trendTooltipHint)}
    </div>
  `;
}

function buildOfflineMetrics(state) {
  const glucosePts = (state.glucoseReadings || []).map((g) => ({
    date: String(g.measured_at || '').slice(0, 10),
    value: Number(g.value_mg_dl ?? g.display_value ?? 0),
    unit: 'mg/dL',
    source: g.source || 'demo',
    label: formatPointContext(g.context)
  })).filter((p) => p.date && Number.isFinite(p.value));

  const vitals = state.fullProfile?.vitals || state.fullProfile?.vital_measurements || [];
  const bpPts = vitals
    .filter((v) => v.bp_systolic && v.bp_diastolic)
    .map((v) => ({
      date: String(v.measured_at || '').slice(0, 10),
      value: Number(v.bp_systolic),
      diastolic: Number(v.bp_diastolic),
      unit: 'mmHg',
      source: v.device_source || 'vitals',
      label: `${v.bp_systolic}/${v.bp_diastolic} mmHg`
    }));

  const weightPts = vitals
    .filter((v) => v.weight_kg)
    .map((v) => ({
      date: String(v.measured_at || '').slice(0, 10),
      value: Number(v.weight_kg),
      unit: 'kg',
      source: v.device_source || 'vitals',
      label: `${v.weight_kg} kg`
    }));

  const latestVal = (pts) => (pts.length ? pts[pts.length - 1].value : null);
  return {
    blood_glucose: { id: 'blood_glucose', title: 'Blood Glucose', unit: 'mg/dL', points: glucosePts, trend: { status: 'insufficient_data', latest_value: latestVal(glucosePts) } },
    blood_pressure: { id: 'blood_pressure', title: 'Blood Pressure (Systolic / Diastolic)', unit: 'mmHg', points: bpPts, trend: { status: 'insufficient_data', latest_value: latestVal(bpPts) } },
    weight_bmi: { id: 'weight_bmi', title: 'Weight & BMI', unit: 'kg', points: weightPts, trend: { status: 'insufficient_data', latest_value: latestVal(weightPts) } },
    cholesterol: { id: 'cholesterol', title: 'Cholesterol (LDL / Total)', unit: 'mg/dL', points: [], trend: { status: 'insufficient_data', latest_value: null } },
    hba1c: { id: 'hba1c', title: 'HbA1c', unit: '%', points: [], trend: { status: 'insufficient_data', latest_value: null } }
  };
}

export function renderHealthTrendsCardShell(state) {
  const t = getUiCopy(state?.preferredLanguage);
  return `
    <section class="surface-card" id="ov-health-trends" aria-labelledby="ov-trends-heading">
      <div class="ov-card-head" style="margin-block-end:var(--space-3);">
        <span class="ov-head-ico" aria-hidden="true">${icon('trendingUp', 'ui-ico', 18)}</span>
        <div>
          <h2 id="ov-trends-heading" class="card-title">${escapeHtml(t.trendsHeading)}</h2>
          <p class="card-subtitle">${escapeHtml(t.trendsSubtitle)}</p>
        </div>
      </div>
      <div id="htc-trends-body">
        ${renderSkeletonCards(1, 'Loading health trends')}
      </div>
    </section>
  `;
}

export async function bindHealthTrendsCard(root, store) {
  const host = root.querySelector('#htc-trends-body');
  if (!host) return;

  const state = store.getState();
  const patientId = state.patientId || state.patient?.id || '';
  const t = getUiCopy(state.preferredLanguage);

  let currentRange = '3M';
  let activeMetricKey = 'blood_glucose';

  function renderMetrics(metrics) {
    const activeMetric = metrics[activeMetricKey] || metrics.blood_glucose || { title: 'Metric', points: [], trend: {} };
    const cleanPoints = deduplicateChartPoints(activeMetric.points || []);

    host.innerHTML = `
      <div class="htc-controls">
        <div class="htc-filter-row" role="tablist" aria-label="Select health metric">
          ${Object.values(metrics)
            .map(
              (m) => `
            <button type="button" role="tab" aria-selected="${m.id === activeMetric.id}" class="htc-filter-btn ${m.id === activeMetric.id ? 'is-active' : ''}" data-metric-tab="${escapeHtml(m.id)}">
              ${escapeHtml(m.title)}
            </button>`
            )
            .join('')}
        </div>

        <div class="htc-filter-row" role="group" aria-label="Date range filter">
          ${['1M', '3M', '1Y', 'ALL']
            .map((rk) => `<button type="button" class="htc-filter-btn ${currentRange === rk ? 'is-active' : ''}" data-range-key="${rk}">${rk === 'ALL' ? 'All' : rk}</button>`)
            .join('')}
        </div>
      </div>

      <div class="htc-chart-box">
        <div class="htc-chart-head">
          <div class="card-subtitle num-tabular" style="margin:0;font-size:0.875rem;">
            <strong>${escapeHtml(activeMetric.title)}</strong> &middot;
            ${escapeHtml(t.trendLatest)}: <strong>${activeMetric.trend?.latest_value !== null && activeMetric.trend?.latest_value !== undefined ? `${escapeHtml(String(activeMetric.trend.latest_value))} ${escapeHtml(activeMetric.unit || '')}` : escapeHtml(t.trendNoReading)}</strong>
            ${activeMetric.trend?.delta !== null && activeMetric.trend?.delta !== undefined ? ` (${activeMetric.trend.delta > 0 ? '+' : ''}${escapeHtml(String(activeMetric.trend.delta))})` : ''}
            &middot; ${cleanPoints.length} reading${cleanPoints.length === 1 ? '' : 's'}
          </div>
          <span class="htc-pill ${pillClassForTrend(activeMetric.trend?.status)}">${escapeHtml(trendLabel(activeMetric.trend?.status, t))}</span>
        </div>
        <div id="htc-chart-svg-wrap">
          ${buildInteractiveChartSvg(activeMetric, t)}
        </div>
      </div>
    `;

    host.querySelectorAll('[data-range-key]').forEach((btn) => {
      btn.addEventListener('click', () => {
        currentRange = btn.dataset.rangeKey;
        loadMetrics();
      });
    });

    host.querySelectorAll('[data-metric-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeMetricKey = btn.dataset.metricTab;
        renderMetrics(metrics);
      });
    });

    const tooltipEl = host.querySelector('#htc-chart-tooltip');
    host.querySelectorAll('.htc-chart-point').forEach((pt) => {
      const showTip = () => {
        const idx = Number(pt.dataset.pointIdx);
        const item = cleanPoints[idx];
        if (item && tooltipEl) {
          const ctx = formatPointContext(item.label);
          tooltipEl.innerHTML = `<strong>${escapeHtml(item.date)}</strong> &middot; <span class="num-tabular">${escapeHtml(String(item.value))} ${escapeHtml(item.unit || '')}</span>${ctx ? ` (${escapeHtml(ctx)})` : ''} &middot; ${escapeHtml(item.source || 'record')}`;
        }
      };
      pt.addEventListener('click', showTip);
      pt.addEventListener('mouseenter', showTip);
      pt.addEventListener('focus', showTip);
    });
  }

  async function loadMetrics() {
    if (!store.getState().backendOnline) {
      renderMetrics(buildOfflineMetrics(store.getState()));
      return;
    }
    try {
      const summary = await apiClient.getRiskProgressSummary(patientId, currentRange, '', '');
      renderMetrics(summary.metrics || buildOfflineMetrics(store.getState()));
    } catch {
      renderMetrics(buildOfflineMetrics(store.getState()));
    }
  }

  await loadMetrics();
}
