import { escapeHtml, showToast } from '../utils/dom.js';
import { openModal, closeModal } from './Modal.js';
import { apiClient } from '../services/apiClient.js';

export function openEmergencySosModal(store) {
  const state = store.getState();
  const contacts = (state.fullProfile?.emergency_contacts || []).filter((c) => !c.archived);
  const verifiedContacts = contacts.filter((c) => Number(c.verified) === 1 && Number(c.can_receive_alerts) === 1);
  const isAuth = Boolean(state.authToken && state.backendOnline);

  openModal({
    title: 'Emergency SOS Assistance',
    bodyHtml: `
      <div class="surface-card surface-card--red" style="padding:var(--space-4);margin-block-end:var(--space-4);">
        <div style="font-weight:700;color:var(--color-critical);margin-block-end:4px;">Safety-Critical Notice</div>
        <p style="font-size:var(--text-sm);">
          If you are experiencing a life-threatening emergency, call your local emergency number immediately
          (<strong>112</strong> in India / <strong>108</strong> Ambulance).
        </p>
        <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;margin-block-start:var(--space-3);">
          <a href="tel:112" class="btn btn--danger btn--sm">Call 112 (Emergency)</a>
          <a href="tel:108" class="btn btn--secondary btn--sm">Call 108 (Ambulance)</a>
        </div>
      </div>

      <div style="display:grid;gap:var(--space-3);font-size:var(--text-sm);">
        <div>
          <strong>What will be shared if you trigger In-App SOS:</strong>
          <ul style="margin:6px 0 0;padding-inline-start:18px;color:var(--color-text-secondary);">
            <li>Patient name, callback phone, and verified blood group (if recorded).</li>
            <li>Event timestamp and current GPS location (only if you grant browser location permission).</li>
            <li>Alert sent only to <strong>verified</strong> emergency contacts with alert permission (${verifiedContacts.length} verified of ${contacts.length} total).</li>
          </ul>
        </div>

        <label style="display:flex;align-items:center;gap:8px;cursor:pointer;">
          <input type="checkbox" id="sos-include-location" checked>
          <span>Request and include current location (if permitted by browser)</span>
        </label>

        <div>
          <label for="sos-note" class="field__label" style="display:block;margin-block-end:4px;">Brief note (optional)</label>
          <input id="sos-note" class="field__input" placeholder="e.g. Chest discomfort, need immediate callback">
        </div>

        <div id="sos-result-area"></div>
      </div>
    `,
    footerHtml: `
      <button type="button" class="btn btn--secondary" data-modal-close>Cancel</button>
      <button type="button" class="btn btn--danger" id="sos-confirm-trigger" ${!isAuth ? 'disabled title="Sign in required to record server SOS"' : ''}>
        Trigger Emergency SOS
      </button>
    `
  });

  const triggerBtn = document.getElementById('sos-confirm-trigger');
  const resultArea = document.getElementById('sos-result-area');
  if (!triggerBtn) return;

  triggerBtn.addEventListener('click', async () => {
    triggerBtn.disabled = true;
    let countdown = 3;
    triggerBtn.textContent = `Confirming in ${countdown}s...`;
    const timer = setInterval(async () => {
      countdown -= 1;
      if (countdown > 0) {
        triggerBtn.textContent = `Confirming in ${countdown}s...`;
        return;
      }
      clearInterval(timer);
      triggerBtn.textContent = 'Recording SOS...';

      let latitude = null;
      let longitude = null;
      let location_status = 'unavailable';
      const wantLoc = document.getElementById('sos-include-location')?.checked;

      if (wantLoc && navigator.geolocation) {
        try {
          const pos = await new Promise((resolve, reject) =>
            navigator.geolocation.getCurrentPosition(resolve, reject, { timeout: 4500 })
          );
          latitude = pos.coords.latitude;
          longitude = pos.coords.longitude;
          location_status = 'shared';
        } catch (geoErr) {
          location_status = geoErr?.code === 1 ? 'permission_denied' : 'unavailable';
        }
      }

      try {
        const res = await apiClient.triggerSos({
          latitude,
          longitude,
          location_status,
          note: document.getElementById('sos-note')?.value || ''
        });
        await store.refreshFromBackend();
        const deliveries = res.delivery_results || [];
        if (resultArea) {
          resultArea.innerHTML = `
            <div class="surface-card surface-card--amber" style="padding:var(--space-3);margin-block-start:var(--space-2);">
              <div style="font-weight:700;">SOS Event Recorded (${escapeHtml(res.sos_id)})</div>
              <div class="card-subtitle">Location: ${escapeHtml(location_status)} • External SMS Provider: ${res.provider_configured ? 'Active' : 'Not configured on server'}</div>
              ${
                deliveries.length
                  ? `<ul style="margin:8px 0 0;padding-inline-start:18px;">
                      ${deliveries
                        .map(
                          (d) =>
                            `<li><strong>${escapeHtml(d.contact_name)}</strong> (${escapeHtml(d.primary_phone)}): ${escapeHtml(d.status)} — <a href="tel:${escapeHtml(d.primary_phone)}">Call directly</a></li>`
                        )
                        .join('')}
                    </ul>`
                  : `<p class="card-subtitle" style="margin-block-start:6px;">No verified emergency contacts with alert permission were found. Use the direct emergency call buttons above.</p>`
              }
            </div>
          `;
        }
        triggerBtn.textContent = 'SOS Recorded';
        showToast('Emergency SOS event recorded.');
      } catch (err) {
        if (resultArea) {
          resultArea.innerHTML = `<div class="surface-card surface-card--red" style="padding:var(--space-3);">${escapeHtml(err.message || 'SOS request failed.')}</div>`;
        }
        triggerBtn.disabled = false;
        triggerBtn.textContent = 'Retry Emergency SOS';
      }
    }, 1000);

    document.querySelector('[data-modal-close]')?.addEventListener('click', () => clearInterval(timer), { once: true });
  });
}
