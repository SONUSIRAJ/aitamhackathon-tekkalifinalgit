import { escapeHtml, showToast } from '../../utils/dom.js';
import { closeModal, openModal } from '../../components/Modal.js';
import { apiClient } from '../../services/apiClient.js';

export function openStartWoundModal(store) {
  openModal({
    title: 'Start Wound Tracking',
    bodyHtml: `
      <p class="card-subtitle" style="margin-block-end:var(--space-3);">
        Create an isolated wound tracking record with its own unique ID and chronological photo timeline.
      </p>
      <form id="mr-start-wound-form" style="display:grid;gap:var(--space-3);">
        <div>
          <label class="field__label" for="wnd-title">Wound Record Title *</label>
          <input id="wnd-title" class="field__input" required placeholder="e.g. Left Forearm Abrasion">
        </div>
        <div class="grid-2">
          <div>
            <label class="field__label" for="wnd-loc">Body Location *</label>
            <input id="wnd-loc" class="field__input" required placeholder="e.g. Left forearm">
          </div>
          <div>
            <label class="field__label" for="wnd-date">Injury / Start Date *</label>
            <input id="wnd-date" type="date" class="field__input" required value="${new Date().toISOString().slice(0, 10)}">
          </div>
        </div>
        <div>
          <label class="field__label" for="wnd-cause">Cause / Description</label>
          <input id="wnd-cause" class="field__input" placeholder="e.g. Minor fall on pavement">
        </div>
        <div>
          <label class="field__label" for="wnd-notes">Initial Notes</label>
          <textarea id="wnd-notes" class="field__textarea" rows="2" placeholder="Initial appearance, dressing applied..."></textarea>
        </div>
        <div>
          <label class="field__label" for="wnd-photo">Initial Photograph (Optional)</label>
          <input id="wnd-photo" type="file" accept="image/png,image/jpeg,image/webp" class="field__input">
          <p class="card-subtitle" style="margin-block-start:4px;">Tip: Use consistent lighting, similar distance, and a ruler/coin scale when possible.</p>
        </div>
        <button type="submit" class="btn btn--primary">Create Wound Tracking Record</button>
      </form>
    `
  });

  document.getElementById('mr-start-wound-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const fd = new FormData();
    fd.append('title', document.getElementById('wnd-title').value.trim());
    fd.append('body_location', document.getElementById('wnd-loc').value.trim());
    fd.append('start_date', document.getElementById('wnd-date').value);
    fd.append('cause', document.getElementById('wnd-cause').value.trim());
    fd.append('initial_notes', document.getElementById('wnd-notes').value.trim());
    const file = document.getElementById('wnd-photo')?.files?.[0];
    if (file) fd.append('file', file);

    try {
      await apiClient.createWound(fd);
      closeModal();
      await store.refreshFromBackend();
      showToast('Wound tracking record created.');
    } catch (err) {
      showToast(err.message || 'Unable to create wound record.');
    }
  });
}

export function openWoundDetailModal(store, wound) {
  const entries = wound.entries || [];
  const firstEntry = entries[0] || null;
  const latestEntry = entries.length > 1 ? entries[entries.length - 1] : null;

  openModal({
    title: `${wound.title} (${wound.id})`,
    bodyHtml: `
      <div class="surface-card surface-card--amber" style="padding:var(--space-3);margin-block-end:var(--space-4);font-size:var(--text-xs);">
        <strong>Safety Notice:</strong> Visual wound comparisons are informational only and cannot diagnose infection, healing stage, or replace clinician evaluation. Seek medical attention for spreading redness, warmth, pus, fever, or worsening pain.
      </div>

      <div style="font-size:var(--text-sm);margin-block-end:var(--space-3);">
        <strong>Location:</strong> ${escapeHtml(wound.body_location)} • <strong>Started:</strong> ${escapeHtml(wound.start_date)}
        ${wound.cause ? ` • <strong>Cause:</strong> ${escapeHtml(wound.cause)}` : ''}
      </div>

      ${
        firstEntry && latestEntry
          ? `<div style="margin-block-end:var(--space-4);">
              <h3 class="card-title" style="margin-block-end:var(--space-2);">Side-by-Side Comparison (Day 1 vs Latest)</h3>
              <div class="mr-wound-compare">
                <div class="mr-wound-photo">
                  <img src="${escapeHtml(firstEntry.photo_url)}" alt="Initial wound photo">
                  <div style="padding:8px;font-size:var(--text-xs);"><strong>Initial:</strong> ${escapeHtml(String(firstEntry.captured_at).slice(0, 16))}</div>
                </div>
                <div class="mr-wound-photo">
                  <img src="${escapeHtml(latestEntry.photo_url)}" alt="Latest wound photo">
                  <div style="padding:8px;font-size:var(--text-xs);"><strong>Latest:</strong> ${escapeHtml(String(latestEntry.captured_at).slice(0, 16))}</div>
                </div>
              </div>
            </div>`
          : ''
      }

      <h3 class="card-title" style="margin-block-end:var(--space-2);">Progress Timeline (${entries.length} ${entries.length === 1 ? 'entry' : 'entries'})</h3>
      ${
        entries.length
          ? `<div style="display:grid;gap:var(--space-2);margin-block-end:var(--space-4);max-height:220px;overflow-y:auto;">
              ${entries
                .map(
                  (en, i) => `
                <div class="surface-card surface-card--subtle" style="padding:var(--space-3);display:flex;gap:var(--space-3);align-items:flex-start;">
                  <img src="${escapeHtml(en.photo_url)}" alt="Entry ${i + 1}" style="width:68px;height:68px;object-fit:cover;border-radius:8px;flex-shrink:0;">
                  <div style="font-size:var(--text-xs);">
                    <div><strong>Entry ${i + 1}</strong> • ${escapeHtml(String(en.captured_at).replace('T', ' ').slice(0, 16))}${en.pain_rating !== null && en.pain_rating !== undefined ? ` • Pain: ${en.pain_rating}/10` : ''}</div>
                    ${en.notes ? `<div style="margin-top:2px;">${escapeHtml(en.notes)}</div>` : ''}
                    ${en.reported_changes ? `<div class="card-subtitle">Changes: ${escapeHtml(en.reported_changes)}</div>` : ''}
                    ${en.visual_summary ? `<div class="card-subtitle">Visual observation: ${escapeHtml(en.visual_summary)}</div>` : ''}
                  </div>
                </div>`
                )
                .join('')}
            </div>`
          : `<p class="card-subtitle" style="margin-block-end:var(--space-3);">No daily photographs added yet.</p>`
      }

      <form id="mr-add-wound-entry-form" style="display:grid;gap:var(--space-2);border-top:1px solid var(--color-border-subtle);padding-top:var(--space-3);">
        <div style="font-weight:700;font-size:var(--text-sm);">Add Daily Wound Photograph</div>
        <p class="card-subtitle">Use consistent lighting, angle, and distance. Previous photos are never overwritten.</p>
        <input id="we-file" type="file" accept="image/png,image/jpeg,image/webp" class="field__input" required>
        <div class="grid-2">
          <input id="we-pain" type="number" min="0" max="10" class="field__input" placeholder="Pain rating (0-10)">
          <input id="we-meas" class="field__input" placeholder="Size / scale note (e.g. 2.5 cm)">
        </div>
        <input id="we-changes" class="field__input" placeholder="Reported changes (e.g. less tenderness)">
        <input id="we-notes" class="field__input" placeholder="Daily notes">
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;margin-top:4px;">
          <button type="submit" class="btn btn--primary btn--sm">Save Daily Photo</button>
          <a href="/api/records/wounds/${encodeURIComponent(wound.id)}/report" target="_blank" class="btn btn--secondary btn--sm">Download Progress Report</a>
          <button type="button" class="btn btn--danger btn--sm" id="we-delete-wound">Delete Wound Record</button>
        </div>
      </form>
    `
  });

  document.getElementById('we-delete-wound')?.addEventListener('click', async () => {
    if (!window.confirm(`Delete wound tracking record "${wound.title}" and all its photos? This cannot be undone.`)) return;
    try {
      await apiClient.deleteWound(wound.id);
      closeModal();
      await store.refreshFromBackend();
      showToast('Wound tracking record deleted.');
    } catch (err) {
      showToast(err.message || 'Unable to delete wound record.');
    }
  });

  document.getElementById('mr-add-wound-entry-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const file = document.getElementById('we-file')?.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    const pain = document.getElementById('we-pain').value;
    if (pain !== '') fd.append('pain_rating', pain);
    fd.append('measurement_text', document.getElementById('we-meas').value.trim());
    fd.append('reported_changes', document.getElementById('we-changes').value.trim());
    fd.append('notes', document.getElementById('we-notes').value.trim());

    try {
      const updated = await apiClient.addWoundEntry(wound.id, fd);
      await store.refreshFromBackend();
      const refreshed = (updated.wounds || []).find((w) => w.id === wound.id);
      closeModal();
      showToast('Daily wound photograph saved.');
      if (refreshed) openWoundDetailModal(store, refreshed);
    } catch (err) {
      showToast(err.message || 'Unable to save wound entry.');
    }
  });
}
