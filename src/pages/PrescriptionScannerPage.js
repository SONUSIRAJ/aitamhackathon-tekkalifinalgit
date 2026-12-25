import { escapeHtml, renderSkeletonCards, showToast } from '../utils/dom.js';
import { renderSafetyBanner } from '../components/SafetyBanner.js';
import { PrescriptionScannerModal } from '../components/PrescriptionScannerModal.js?v=2';
import { apiClient } from '../services/apiClient.js';

export function renderPrescriptionScannerPage(state) {
  return `
    ${renderSafetyBanner('default', 'Reads your prescription locally on your device. Extracted medicines must still be confirmed by a clinician.')}

    <section class="surface-card">
      <div class="card-header">
        <div>
          <h1 class="card-title" style="font-size:var(--text-xl);">Prescription Scanner</h1>
          <p class="card-subtitle">
            Upload a photo or PDF of your prescription to extract medicine names, strengths, and dosage instructions.
          </p>
        </div>
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;">
          <button type="button" class="btn btn--primary" id="scanner-page-upload-btn">Upload Prescription</button>
          <button type="button" class="btn btn--teal" id="scanner-page-camera-btn">Take Photo</button>
          <a href="#/prescriptions" class="btn">View Summary</a>
        </div>
      </div>
      <p class="card-subtitle" style="margin-block-start:var(--space-2);font-size:var(--text-xs);">
        Supports JPG, PNG, WEBP, or PDF (max 10 MB). Processed locally — never uploaded to the cloud.
      </p>
    </section>

    <section class="surface-card" aria-labelledby="recent-scans-heading">
      <div class="card-header">
        <div>
          <h2 id="recent-scans-heading" class="card-title">Recent Scans</h2>
          <p class="card-subtitle">Open any scan to check or edit the extracted medicines.</p>
        </div>
        <button type="button" class="btn btn--sm" id="scanner-refresh-list">Refresh</button>
      </div>
      <div id="scanner-history-list">
        ${state.backendOnline ? renderSkeletonCards(2, 'Loading saved prescription scans') : '<p class="card-subtitle">Connect to local backend to view saved scans.</p>'}
      </div>
    </section>
  `;
}

export function bindPrescriptionScannerPage(root, store) {
  const listEl = root.querySelector('#scanner-history-list');

  const loadScans = async () => {
    if (!listEl) return;
    try {
      const scans = await apiClient.listPrescriptionScans(20);
      if (!Array.isArray(scans) || scans.length === 0) {
        listEl.innerHTML = `
          <div class="empty-state" style="padding:var(--space-4);">
            <p class="card-subtitle">No prescription scans yet. Click <strong>Upload Prescription</strong> above to scan your first prescription.</p>
          </div>`;
        return;
      }

      listEl.innerHTML = `
        <div style="display:flex;flex-direction:column;gap:var(--space-3);">
          ${scans.map((s) => {
            const conf = Math.round((s.overall_confidence || 0) * 100);
            const isVerified = s.verification_status === 'verified';
            const title = s.doctor_name ? `Dr. ${s.doctor_name.replace(/^Dr\.?\s*/i, '')}` : 'Prescription Scan';
            const dateText = s.prescription_date || (s.created_at ? s.created_at.slice(0, 10) : '—');
            return `
              <article class="surface-card surface-card--subtle" style="padding:var(--space-3);display:flex;justify-content:space-between;align-items:center;gap:var(--space-3);flex-wrap:wrap;">
                <div>
                  <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
                    <strong>${escapeHtml(title)}</strong>
                    <span class="badge ${isVerified ? 'badge--clinician' : 'badge--warning'}">
                      ${isVerified ? 'Verified' : 'Needs Review'}
                    </span>
                  </div>
                  <p class="card-subtitle" style="margin-block-start:4px;">
                    Date: ${escapeHtml(dateText)} · Match: ${conf}%
                  </p>
                </div>
                <button type="button" class="btn btn--sm btn--primary" data-open-scan="${escapeHtml(s.id)}">
                  View &amp; Edit
                </button>
              </article>`;
          }).join('')}
        </div>`;

      listEl.querySelectorAll('[data-open-scan]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const scanId = btn.getAttribute('data-open-scan');
          new PrescriptionScannerModal({
            scanId,
            onComplete: async () => {
              await store.refreshFromBackend?.();
              await loadScans();
              showToast('Prescription scan saved to Prescription Summary.');
            },
          });
        });
      });
    } catch (err) {
      listEl.innerHTML = `<p class="card-subtitle" style="color:var(--color-danger);">Unable to load scans: ${escapeHtml(err.message)}</p>`;
    }
  };

  root.querySelector('#scanner-page-upload-btn')?.addEventListener('click', () => {
    new PrescriptionScannerModal({
      onComplete: async () => {
        await store.refreshFromBackend?.();
        await loadScans();
        showToast('Prescription scan saved to Prescription Summary.');
      },
    });
  });

  root.querySelector('#scanner-page-camera-btn')?.addEventListener('click', () => {
    new PrescriptionScannerModal({
      openCamera: true,
      onComplete: async () => {
        await store.refreshFromBackend?.();
        await loadScans();
        showToast('Prescription scan saved to Prescription Summary.');
      },
    });
  });

  root.querySelector('#scanner-refresh-list')?.addEventListener('click', loadScans);
  loadScans();
}
