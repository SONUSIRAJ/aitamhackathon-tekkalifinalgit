import { escapeHtml } from '../utils/dom.js';
import { renderProvenanceBadge } from '../components/ProvenanceBadge.js';

export function renderHealthRecordsPage(state) {
  const timelineItems = [
    ...(state.symptomsAndHistory || []).map((s) => ({
      date: String(s.date || '').slice(0, 10),
      category: 'Symptom / History',
      title: s.title,
      detail: `${s.duration || '—'} • Severity: ${s.severity || '—'}${s.notes ? `. ${s.notes}` : ''}`,
      provenance: s.provenance || 'patient_provided'
    })),
    ...(state.documents || []).map((d) => ({
      date: String(d.uploadedAt || '').slice(0, 10),
      category: d.category || 'Medical Document',
      title: d.name,
      detail: d.summary || 'Uploaded health document.',
      provenance: d.provenance || 'extracted'
    })),
    ...(state.wounds || []).map((w) => ({
      date: String(w.start_date || w.created_at || '').slice(0, 10),
      category: 'Wound Progress',
      title: w.title,
      detail: `${w.body_location || 'Location unspecified'} • ${(w.entries || []).length} ${(w.entries || []).length === 1 ? 'photo' : 'photos'}`,
      provenance: 'patient_provided'
    })),
    ...(state.reviewHistory || []).map((r) => ({
      date: String(r.timestamp || '').slice(0, 10),
      category: 'Clinician Review',
      title: r.actor,
      detail: r.action,
      provenance: r.provenance || 'clinician_confirmed'
    }))
  ].sort((a, b) => (b.date || '').localeCompare(a.date || ''));

  return `
    <section class="surface-card">
      <div class="card-header">
        <div>
          <h1 class="card-title" style="font-size:var(--text-xl);">Chronological Health Records Timeline</h1>
          <p class="card-subtitle">Unites patient history, uploaded documents, wound tracking, and clinician notes with source provenance.</p>
        </div>
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;" role="group" aria-label="Filter timeline">
          <button type="button" class="tab-btn is-active" data-rec-filter="all">All (${timelineItems.length})</button>
          <button type="button" class="tab-btn" data-rec-filter="Symptom">Symptoms</button>
          <button type="button" class="tab-btn" data-rec-filter="Report">Reports &amp; Rx</button>
          <button type="button" class="tab-btn" data-rec-filter="Clinician">Clinician</button>
        </div>
      </div>

      <div class="timeline" id="records-timeline">
        ${
          timelineItems.length
            ? timelineItems
                .map(
                  (item) => `
          <article class="timeline-item surface-card surface-card--subtle" data-rec-category="${escapeHtml(item.category)}" style="padding:var(--space-4);">
            <div style="display:flex;justify-content:space-between;gap:var(--space-2);flex-wrap:wrap;margin-block-end:6px;align-items:center;">
              <div style="display:flex;align-items:center;gap:var(--space-2);flex-wrap:wrap;">
                <time class="num-tabular" style="font-size:var(--text-xs);font-weight:600;color:var(--color-text-secondary);">${escapeHtml(item.date || 'Recent')}</time>
                <span style="font-size:var(--text-xs);color:var(--color-text-secondary);">• ${escapeHtml(item.category)}</span>
                ${renderProvenanceBadge(item.provenance)}
              </div>
            </div>
            <h2 class="card-title" style="font-size:var(--text-base);">${escapeHtml(item.title)}</h2>
            <p class="card-subtitle" style="margin-block-start:4px;">${escapeHtml(item.detail)}</p>
          </article>`
                )
                .join('')
            : `<div class="empty-state" style="padding:var(--space-6);">
                <h2 class="card-title">No health records yet</h2>
                <p class="card-subtitle" style="margin-block:var(--space-2) var(--space-4);">Upload documents, log symptoms, or track wounds to build your chronological timeline.</p>
                <div style="display:flex;gap:var(--space-2);justify-content:center;flex-wrap:wrap;">
                  <a href="#/documents" class="btn btn--primary btn--sm">Open Medical Records</a>
                  <a href="#/symptoms" class="btn btn--secondary btn--sm">Log Symptoms</a>
                </div>
              </div>`
        }
      </div>
    </section>
  `;
}

export function bindHealthRecordsPage(root) {
  const buttons = root.querySelectorAll('[data-rec-filter]');
  const items = root.querySelectorAll('#records-timeline .timeline-item');

  buttons.forEach((btn) => {
    btn.addEventListener('click', () => {
      buttons.forEach((b) => b.classList.remove('is-active'));
      btn.classList.add('is-active');
      const filter = btn.getAttribute('data-rec-filter');
      items.forEach((el) => {
        const cat = el.getAttribute('data-rec-category') || '';
        const match =
          filter === 'all' ||
          (filter === 'Report' && (cat.includes('Report') || cat.includes('Prescription') || cat.includes('Scan'))) ||
          cat.includes(filter);
        el.hidden = !match;
      });
    });
  });
}
