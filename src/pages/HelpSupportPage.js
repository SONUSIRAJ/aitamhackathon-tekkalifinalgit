import { renderSafetyBanner } from '../components/SafetyBanner.js';
import { PROVENANCE_META } from '../data/demoData.js';
import { CLINICAL_LIMITATIONS, FEATURE_STATUS_INVENTORY, PROJECT_IDENTITY } from '../data/featureStatus.js';
import { escapeHtml, icon, showToast } from '../utils/dom.js';
import { getInitials } from '../utils/format.js';
import { closeModal, openModal } from '../components/Modal.js';
import { apiClient } from '../services/apiClient.js';

const DEFAULT_TEAM_CONFIG = {
  team_title: 'A Project Work by SUB ROSA Team',
  institution: PROJECT_IDENTITY.institution,
  mvgr_photo_url: '',
  ending_info:
    'Developed at MVGR College of Engineering as a Student Healthcare Innovation Prototype (SUB ROSA v1.0). Built to help patients organize personal health records, understand lab reports, track wound progress, and prepare structured summaries for qualified clinician evaluation—never as a substitute for professional medical diagnosis or treatment.',
  members: [
    { id: 'tm-1', name: 'SONU SIRAJ', role: 'Team Lead', photo_url: '' },
    { id: 'tm-2', name: 'AKSHAY', role: 'Backend & Security', photo_url: '' },
    { id: 'tm-3', name: 'PRANAV', role: 'UI / Frontend', photo_url: '' },
    { id: 'tm-4', name: 'JASHU', role: 'Medical RAG & Knowledge Base', photo_url: '' }
  ]
};

const PROV_PILL_CLASS = {
  patient_provided: 'ab-prov--patient',
  extracted: 'ab-prov--extracted',
  evidence_supported: 'ab-prov--evidence',
  ai_suggested: 'ab-prov--ai',
  clinician_confirmed: 'ab-prov--clinician'
};

export function renderHelpSupportPage(state = {}) {
  const aboutCfg = state?.aboutConfig || DEFAULT_TEAM_CONFIG;
  const members = aboutCfg.members?.length ? aboutCfg.members : DEFAULT_TEAM_CONFIG.members;

  const provenanceRows = Object.entries(PROVENANCE_META)
    .map(
      ([key, meta]) => `
      <div class="ab-prov-row">
        <span class="ab-prov-pill ${PROV_PILL_CLASS[key] || 'ab-prov--patient'}">${escapeHtml(meta.label)}</span>
        <span style="color:var(--color-text-secondary);">${escapeHtml(meta.description)}</span>
      </div>`
    )
    .join('');

  const featureRows = FEATURE_STATUS_INVENTORY.map(
    (f) => `
      <tr>
        <td style="font-weight:600;color:var(--color-navy-900);">${escapeHtml(f.name)}</td>
        <td><span class="badge ${escapeHtml(f.badgeClass)}">${escapeHtml(f.status)}</span></td>
        <td class="card-subtitle">${escapeHtml(f.summary)}</td>
      </tr>`
  ).join('');

  const limitationItems = CLINICAL_LIMITATIONS.map((item) => `<li>${escapeHtml(item)}</li>`).join('');

  return `
    <div class="ab-shell">
      <!-- DOCUMENTATION SIDEBAR -->
      <aside class="ab-doc-nav" aria-label="Documentation sections">
        <div style="font-size:var(--text-xs);font-weight:700;color:var(--color-navy-900);margin-bottom:4px;">Documentation</div>
        <input type="search" id="ab-topic-search" class="field__input" style="min-block-size:32px;font-size:var(--text-xs);margin-bottom:6px;" placeholder="Filter topics...">
        <a href="#sec-about" class="ab-doc-link is-active" data-ab-nav>About &amp; Safety Centre</a>
        <a href="#sec-how" class="ab-doc-link" data-ab-nav>How It Works</a>
        <a href="#sec-features" class="ab-doc-link" data-ab-nav>Features Guide</a>
        <a href="#sec-arch" class="ab-doc-link" data-ab-nav>System Architecture</a>
        <a href="#sec-rag" class="ab-doc-link" data-ab-nav>Medical RAG</a>
        <a href="#sec-provenance" class="ab-doc-link" data-ab-nav>Provenance Labels</a>
        <a href="#sec-availability" class="ab-doc-link" data-ab-nav>Feature Availability</a>
        <a href="#sec-safety" class="ab-doc-link" data-ab-nav>Safety &amp; Limitations</a>
        <a href="#sec-privacy" class="ab-doc-link" data-ab-nav>Privacy &amp; Data</a>
        <a href="#sec-faqs" class="ab-doc-link" data-ab-nav>FAQs</a>
        <a href="#sec-contact" class="ab-doc-link" data-ab-nav>Contact Support</a>
        <button type="button" class="btn btn--secondary btn--sm ab-loop-btn" id="ab-loop-btn" aria-pressed="false" title="Toggle circular scroll loop">
          Loop: OFF
        </button>
      </aside>

      <!-- MAIN CONTINUOUS VERTICAL WEBPAGE -->
      <div class="ab-main-col">
        ${renderSafetyBanner()}

        <!-- PAGE 1: ABOUT SUB ROSA -->
        <section class="ab-hero" id="sec-about" data-ab-topic="about sub rosa safety centre innovations">
          <div>
            <h1 class="ab-hero__title">About &amp; Safety Centre</h1>
            <p class="ab-hero__sub">
              A complete guide to SUB ROSA — its purpose, dual innovations, system architecture, Medical RAG knowledge grounding, provenance standards, and clinical safety commitments.
            </p>
          </div>
          <div style="text-align:right;">
            <div style="font-size:var(--text-sm);font-weight:600;color:var(--text-primary);">${escapeHtml(PROJECT_IDENTITY.team)} • ${escapeHtml(PROJECT_IDENTITY.institution)}</div>
            <div class="num-tabular" style="font-size:var(--text-xs);opacity:0.88;margin-top:4px;">${escapeHtml(PROJECT_IDENTITY.classification)} • SUB ROSA v1.0</div>
          </div>
        </section>

        <div class="grid-2" data-ab-topic="about sub rosa innovations idrs rppg">
          <section class="ab-card">
            <h2 class="ab-sec-head"><span class="ab-ico ab-ico--blue">${icon('info', 'ui-ico', 18)}</span> About SUB ROSA</h2>
            <p class="card-subtitle" style="font-size:var(--text-base);line-height:1.6;">
              SUB ROSA is a Student Healthcare Innovation Prototype developed by Team SUB ROSA at MVGR College of Engineering. It helps patients organize medical records, understand lab trends, describe symptoms, and prepare structured summaries for clinical visits.
            </p>
          </section>

          <section class="ab-card">
            <h2 class="ab-sec-head"><span class="ab-ico ab-ico--teal">${icon('risk', 'nav-link__icon')}</span> Our Two Innovations</h2>
            <div style="display:grid;gap:var(--space-2);font-size:var(--text-sm);">
              <div><strong>Innovation 01 — Risk Snapshot &amp; Recommendations:</strong> Organizes history, vitals, labs, and symptoms into screening summaries (IDRS, blood-pressure screening, and <code>CVD-Heuristic-Factor-Screen-v1</code>) with personalized next steps. Screening aids only, not confirmed diagnoses.</div>
              <div><strong>Innovation 02 — Contactless rPPG:</strong> Runs independently in Pulse Scan to estimate pulse from webcam facial skin-colour fluctuations under suitable lighting and stillness. Experimental; requires clinical validation.</div>
            </div>
          </section>
        </div>

        <section class="ab-card" id="sec-how" data-ab-topic="how sub rosa works patient journey">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--teal">${icon('followup', 'nav-link__icon')}</span> How SUB ROSA Works – Patient Flow</h2>
          <div class="ab-flow">
            <div class="ab-flow-step"><span class="ab-ico ab-ico--teal">${icon('user', 'nav-link__icon')}</span><strong>Patient</strong><span>Adds health info</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><span class="ab-ico ab-ico--blue">${icon('upload', 'nav-link__icon')}</span><strong>OCR / AI</strong><span>Extracts &amp; structures</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><span class="ab-ico ab-ico--purple">${icon('assistant', 'nav-link__icon')}</span><strong>Knowledge RAG</strong><span>Qdrant retrieval</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><span class="ab-ico ab-ico--amber">${icon('risk', 'nav-link__icon')}</span><strong>Insights</strong><span>Screening &amp; trends</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><span class="ab-ico ab-ico--green">${icon('documents', 'nav-link__icon')}</span><strong>Clinician Visit</strong><span>Share QR / PDF</span></div>
          </div>
        </section>

        <section class="ab-card" id="sec-features" data-ab-topic="features guide records ocr assistant risk symptoms recommendations pulse voice">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--green">${icon('overview', 'nav-link__icon')}</span> Key Features</h2>
          <div class="ab-feat-grid-4">
            <a href="#/profile" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--green">${icon('user', 'nav-link__icon')}</span><strong>Patient Health Records</strong><p class="card-subtitle">Profile, history, meds, allergies, vitals &amp; emergency contacts.</p></a>
            <a href="#/documents" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--blue">${icon('rx', 'nav-link__icon')}</span><strong>Prescription OCR</strong><p class="card-subtitle">Extracts medicines and dosages from prescription images.</p></a>
            <a href="#/lab-reports" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--teal">${icon('documents', 'nav-link__icon')}</span><strong>Laboratory OCR</strong><p class="card-subtitle">Extracts lab values, reference ranges, and trends.</p></a>
            <a href="#/assistant" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--teal">${icon('assistant', 'nav-link__icon')}</span><strong>Health Assistant (RAG)</strong><p class="card-subtitle">Source-cited answers from approved medical knowledge.</p></a>
            <a href="#/follow-up" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--amber">${icon('followup', 'nav-link__icon')}</span><strong>Recommendations</strong><p class="card-subtitle">Risk snapshot (IDRS, BP, CVD) and personalized next steps.</p></a>
            <a href="#/symptoms" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--blue">${icon('symptoms', 'nav-link__icon')}</span><strong>Symptom Investigation</strong><p class="card-subtitle">Guided interview with red-flag emergency escalation.</p></a>
            <a href="#/calorie-calculator" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--green">${icon('scale', 'nav-link__icon')}</span><strong>Nutrition AI</strong><p class="card-subtitle">Report-aware meal guidance and daily nutrition log.</p></a>
            <a href="#/rppg-scanner" class="ab-feat-card" style="text-decoration:none;"><span class="ab-ico ab-ico--purple">${icon('heart', 'nav-link__icon')}</span><strong>Pulse Scan &amp; Voice</strong><p class="card-subtitle">Contactless rPPG pulse estimate + EN/HI/TE voice.</p></a>
          </div>
        </section>

        <!-- PAGE 2: ARCHITECTURE AND MEDICAL RAG -->
        <section class="ab-card" id="sec-arch" data-ab-topic="system architecture sqlite qdrant fastapi ollama groq ocr">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--blue">${icon('overview', 'nav-link__icon')}</span> System Architecture (High Level)</h2>
          <p class="card-subtitle" style="margin-block-end:var(--space-3);">
            SQLite stores private patient records separately from Qdrant's approved medical knowledge vectors.
          </p>
          <div class="ab-arch" style="margin-block-end:var(--space-4);">
            <div class="ab-arch-node" style="text-align:center;"><strong>Patient</strong><br>(User)</div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-arch-node" style="background:var(--color-tint-lavender);border-color:var(--color-tint-lavender-border);"><strong>Frontend</strong><br>Vanilla JS, HTML, CSS</div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-arch-node" style="background:var(--color-tint-green);border-color:var(--color-tint-green-border);"><strong>Backend</strong><br>Python FastAPI</div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-arch-stack">
              <div class="ab-arch-node"><strong>SQLite (<code>subrosa.db</code>):</strong> Patient profiles, records, audit logs</div>
              <div class="ab-arch-node"><strong>Qdrant:</strong> Medical RAG vector database (<code>aditya_medical_knowledge</code>)</div>
              <div class="ab-arch-node"><strong>AI &amp; OCR:</strong> Groq / Ollama (<code>nomic-embed-text:latest</code>), PaddleOCR / TrOCR</div>
            </div>
          </div>

          <h3 class="card-title" style="margin-block-end:var(--space-2);">Data Processing Flow (Medical Record)</h3>
          <div class="ab-flow">
            <div class="ab-flow-step"><strong>Upload / Capture</strong><span>PDF / Image</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>File Validation</strong><span>Type &amp; size</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>OCR / HTR</strong><span>PaddleOCR / TrOCR</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>Extract &amp; Organize</strong><span>Structured values</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>Store in SQLite</strong><span>Separate from file</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>AI / Analysis</strong><span>RAG &amp; Review</span></div>
          </div>
        </section>

        <section class="ab-card" id="sec-rag" data-ab-topic="medical rag retrieval augmented generation qdrant nomic embed">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--teal">${icon('assistant', 'nav-link__icon')}</span> Medical RAG Model – Detailed</h2>
          <div class="ab-flow" style="margin-block-end:var(--space-4);">
            <div class="ab-flow-step"><strong>1. Patient Query</strong><span>Asks question</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>2. Embedding</strong><span>nomic-embed-text</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>3. Qdrant Search</strong><span>Approved corpus</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>4. Context Merge</strong><span>Authorized records</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>5. LLM Answer</strong><span>Groq / Ollama</span></div>
            <span class="ab-arrow">&rarr;</span>
            <div class="ab-flow-step"><strong>6. Cited Reply</strong><span>With sources</span></div>
          </div>
          <div class="grid-2">
            <div class="ab-arch-node">
              <strong>RAG Knowledge Base (Corpus)</strong>
              <ul style="margin:6px 0 0;padding-inline-start:16px;display:grid;gap:2px;">
                <li>Diseases and symptoms</li>
                <li>Medicines and drug information</li>
                <li>Laboratory tests &amp; clinical guidelines</li>
                <li>Approved medical references</li>
              </ul>
            </div>
            <div class="ab-arch-node">
              <strong>Verified RAG Technical Stack</strong>
              <div style="margin-top:6px;display:grid;gap:2px;">
                <div><strong>Vector Database:</strong> Qdrant (local)</div>
                <div><strong>Collection:</strong> <code>aditya_medical_knowledge</code></div>
                <div><strong>Embedding Model:</strong> <code>nomic-embed-text:latest</code></div>
                <div><strong>LLM Options:</strong> Groq / Local Ollama • <strong>Backend:</strong> FastAPI</div>
              </div>
            </div>
          </div>
        </section>

        <!-- PAGE 3: SAFETY, STATUS AND PROJECT INFORMATION -->
        <section class="ab-card" id="sec-provenance" data-ab-topic="provenance labels patient provided extracted evidence ai suggested clinician confirmed">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--purple">${icon('documents', 'nav-link__icon')}</span> Five Provenance Labels</h2>
          <div class="ab-prov-list">${provenanceRows}</div>
        </section>

        <section class="ab-card" id="sec-availability" data-ab-topic="feature availability status operational partial not configured experimental planned">
          <h2 class="ab-sec-head"><span class="ab-ico ab-ico--green">${icon('check', 'ui-ico', 18)}</span> Current Feature Availability</h2>
          <div style="overflow-x:auto;">
            <table class="data-table">
              <thead><tr><th scope="col">Capability</th><th scope="col">Verified Status</th><th scope="col">Implementation Notes</th></tr></thead>
              <tbody>${featureRows}</tbody>
            </table>
          </div>
        </section>

        <div class="grid-2">
          <section class="ab-card" id="sec-safety" data-ab-topic="medical safety limitations cvd heuristic rppg">
            <h2 class="ab-sec-head"><span class="ab-ico ab-ico--red">${icon('risk', 'ui-ico', 18)}</span> Medical Safety Limitations</h2>
            <ul style="margin:0;padding-inline-start:18px;font-size:var(--text-sm);color:var(--color-text-secondary);display:grid;gap:6px;">
              ${limitationItems}
            </ul>
          </section>

          <section class="ab-card" id="sec-privacy" data-ab-topic="privacy data security sqlite supabase groq ollama future development">
            <h2 class="ab-sec-head"><span class="ab-ico ab-ico--blue">${icon('settings', 'nav-link__icon')}</span> Privacy, Data Security &amp; Future Plans</h2>
            <p class="card-subtitle" style="margin-block-end:var(--space-3);">
              Patient records are stored locally in SQLite (<code>subrosa.db</code>) with FastAPI authentication, patient-level access checks, and audit logging. Supabase is not configured. Local Ollama keeps inference offline; Groq uses HTTPS when enabled.
            </p>
            <div style="font-size:var(--text-sm);">
              <strong>Planned Future Development:</strong>
              <ul style="margin:4px 0 0;padding-inline-start:18px;color:var(--color-text-secondary);">
                <li>Clinician-approved discharge SMS &amp; n8n reminders</li>
                <li>Evaluated specialist medical imaging models</li>
                <li>Clinical validation studies &amp; expanded RAG corpus</li>
              </ul>
            </div>
          </section>
        </div>

        <!-- FAQS & CONTACT SUPPORT -->
        <div class="grid-2">
          <section class="ab-card" id="sec-faqs" data-ab-topic="faq questions answers">
            <h2 class="ab-sec-head">Frequently Asked Questions</h2>
            <div style="display:grid;gap:8px;font-size:var(--text-sm);">
              <details><summary style="cursor:pointer;font-weight:600;">Does SUB ROSA diagnose diseases or prescribe medicines?</summary><p class="card-subtitle" style="margin-top:4px;">No. SUB ROSA organizes records and provides screening aids for qualified clinician review only.</p></details>
              <details><summary style="cursor:pointer;font-weight:600;">Are Pulse Scan camera frames uploaded?</summary><p class="card-subtitle" style="margin-top:4px;">No. Contactless rPPG processing runs locally in your browser; only estimated BPM &amp; quality metrics are saved.</p></details>
              <details><summary style="cursor:pointer;font-weight:600;">What is the difference between SQLite and Qdrant?</summary><p class="card-subtitle" style="margin-top:4px;">SQLite stores private patient records; Qdrant stores approved medical reference vectors separately.</p></details>
            </div>
          </section>

          <section class="ab-card" id="sec-contact" data-ab-topic="contact support pdf download">
            <h2 class="ab-sec-head">Support &amp; Clinical Summary Export</h2>
            <p class="card-subtitle" style="margin-block-end:var(--space-3);">
              Academic prototype developed at MVGR College of Engineering. For local technical diagnostics or clinical summary export:
            </p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <a href="/api/reports/summary.pdf" target="_blank" class="btn btn--primary btn--sm">Download Summary PDF</a>
              <a href="#/settings" class="btn btn--secondary btn--sm">Privacy &amp; Consent Settings</a>
            </div>
          </section>
        </div>

        <!-- PROJECT CREDITS FOOTER -->
        <section class="ab-team-showcase" id="ab-team" data-ab-topic="team sonu siraj akshay pranav jashu mvgr">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:var(--space-4);flex-wrap:wrap;">
            <div>
              <div style="font-size:var(--text-xs);text-transform:uppercase;letter-spacing:0.06em;opacity:0.82;">SUB ROSA — Personal Health Companion</div>
              <h2 id="ab-team-heading" style="font-size:1.45rem;font-weight:700;color:var(--text-primary);margin-top:2px;">${escapeHtml(aboutCfg.team_title || DEFAULT_TEAM_CONFIG.team_title)}</h2>
            </div>
            <button type="button" class="btn btn--secondary btn--sm" id="ab-edit-team-btn">Edit Footer</button>
          </div>

          <div class="ab-team-grid">
            ${members
              .map(
                (m) => `
              <article class="ab-member-card">
                <div class="ab-member-avatar-wrap">
                  <div class="ab-member-avatar">
                    ${m.photo_url ? `<img src="${escapeHtml(m.photo_url)}" alt="${escapeHtml(m.name)}">` : `<span>${escapeHtml(getInitials(m.name))}</span>`}
                  </div>
                  <button type="button" class="ab-photo-edit-btn" data-ab-upload-photo="${escapeHtml(m.id)}" title="Upload photo for ${escapeHtml(m.name)}" aria-label="Upload photo for ${escapeHtml(m.name)}">
                    ${icon('camera', 'ui-ico', 12)}
                  </button>
                </div>
                <div class="ab-member-name">${escapeHtml(m.name)}</div>
                <div class="ab-member-role">${escapeHtml(m.role)}</div>
              </article>`
              )
              .join('')}
          </div>

          <div class="ab-ending-bar">
            <div class="ab-mvgr-panel">
              <div class="ab-mvgr-thumb">
                ${aboutCfg.mvgr_photo_url ? `<img src="${escapeHtml(aboutCfg.mvgr_photo_url)}" alt="MVGR College of Engineering">` : icon('overview', 'nav-link__icon')}
              </div>
              <div>
                <div style="font-weight:700;font-size:var(--text-sm);">${escapeHtml(aboutCfg.institution || PROJECT_IDENTITY.institution)}</div>
                <div style="font-size:var(--text-xs);opacity:0.86;">${escapeHtml(PROJECT_IDENTITY.classification)} • SUB ROSA v1.0</div>
              </div>
              <button type="button" class="btn btn--secondary btn--sm" id="ab-upload-mvgr-btn" style="margin-inline-start:8px;">Edit MVGR Photo</button>
            </div>
            <p style="flex:1;min-width:280px;font-size:var(--text-xs);line-height:1.6;opacity:0.92;margin:0;">
              ${escapeHtml(aboutCfg.ending_info || DEFAULT_TEAM_CONFIG.ending_info)}
            </p>
          </div>
          <input type="file" id="ab-hidden-photo-input" accept="image/png,image/jpeg,image/webp" hidden>
        </section>
      </div>
    </div>
  `;
}

let activeObserver = null;
let loopScrollHandler = null;
let loopEnabled = false;

export function cleanupHelpSupportPage() {
  if (activeObserver) {
    activeObserver.disconnect();
    activeObserver = null;
  }
  if (loopScrollHandler) {
    window.removeEventListener('scroll', loopScrollHandler);
    loopScrollHandler = null;
  }
  loopEnabled = false;
}

function buildVisualClone(sourceEl) {
  const clone = sourceEl.cloneNode(true);
  clone.classList.add('ab-loop-clone');
  clone.setAttribute('aria-hidden', 'true');
  clone.querySelectorAll('[id]').forEach((el) => el.removeAttribute('id'));
  clone.querySelectorAll('a, button, input, select, textarea, summary').forEach((el) => {
    el.setAttribute('tabindex', '-1');
  });
  return clone;
}

export function bindHelpSupportPage(root, store) {
  cleanupHelpSupportPage();

  const mainCol = root.querySelector('.ab-main-col');
  const navLinks = Array.from(root.querySelectorAll('[data-ab-nav]'));
  const sections = navLinks
    .map((link) => {
      const id = (link.getAttribute('href') || '').replace(/^#/, '');
      const el = id ? root.querySelector(`#${id}`) : null;
      return el ? { id, el, link } : null;
    })
    .filter(Boolean);

  let clickLockUntil = 0;
  let isNormalizing = false;
  let topClone = null;
  let bottomClone = null;
  let realWrapper = null;

  // Wrap real content in a clean container so we can measure cycle height H accurately
  if (mainCol) {
    realWrapper = document.createElement('div');
    realWrapper.className = 'ab-main-col';
    while (mainCol.firstChild) {
      realWrapper.appendChild(mainCol.firstChild);
    }
    mainCol.appendChild(realWrapper);
  }

  const setActiveLink = (id) => {
    navLinks.forEach((l) => {
      const match = l.getAttribute('href') === `#${id}`;
      l.classList.toggle('is-active', match);
      if (match) {
        l.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      }
    });
  };

  const loopBtn = root.querySelector('#ab-loop-btn');
  const syncLoopUi = () => {
    if (!loopBtn) return;
    loopBtn.classList.toggle('is-on', loopEnabled);
    loopBtn.setAttribute('aria-pressed', String(loopEnabled));
    loopBtn.textContent = loopEnabled ? 'Loop: ON' : 'Loop: OFF';
  };

  const enableCircularLoop = () => {
    if (!mainCol || !realWrapper || topClone || bottomClone) return;
    const prevY = window.scrollY;
    topClone = buildVisualClone(realWrapper);
    bottomClone = buildVisualClone(realWrapper);
    mainCol.insertBefore(topClone, realWrapper);
    mainCol.appendChild(bottomClone);

    const cycleOffset = realWrapper.getBoundingClientRect().top - mainCol.getBoundingClientRect().top;
    isNormalizing = true;
    window.scrollTo({ top: prevY + cycleOffset, behavior: 'instant' });
    requestAnimationFrame(() => {
      isNormalizing = false;
    });
    loopEnabled = true;
    syncLoopUi();
  };

  const disableCircularLoop = () => {
    if (!mainCol || !realWrapper) {
      loopEnabled = false;
      syncLoopUi();
      return;
    }
    const cycleOffset = topClone ? realWrapper.getBoundingClientRect().top - mainCol.getBoundingClientRect().top : 0;
    const cycleHeight = realWrapper.offsetHeight;
    let targetY = window.scrollY - cycleOffset;
    if (cycleHeight > 0) {
      targetY = ((targetY % cycleHeight) + cycleHeight) % cycleHeight;
    }
    topClone?.remove();
    bottomClone?.remove();
    topClone = null;
    bottomClone = null;
    isNormalizing = true;
    window.scrollTo({ top: Math.max(0, targetY), behavior: 'instant' });
    requestAnimationFrame(() => {
      isNormalizing = false;
    });
    loopEnabled = false;
    syncLoopUi();
  };

  syncLoopUi();
  loopBtn?.addEventListener('click', () => {
    if (loopEnabled) {
      disableCircularLoop();
    } else {
      enableCircularLoop();
    }
  });

  loopScrollHandler = () => {
    if (!loopEnabled || isNormalizing || !mainCol || !realWrapper || !topClone) return;
    const topStart = realWrapper.getBoundingClientRect().top + window.scrollY;
    const cycleHeight = bottomClone
      ? bottomClone.getBoundingClientRect().top + window.scrollY - topStart
      : realWrapper.offsetHeight;
    if (cycleHeight <= 0) return;

    const y = window.scrollY;
    if (y >= topStart + cycleHeight) {
      isNormalizing = true;
      window.scrollTo({ top: y - cycleHeight, behavior: 'instant' });
      requestAnimationFrame(() => {
        isNormalizing = false;
      });
    } else if (y < topStart - 40) {
      isNormalizing = true;
      window.scrollTo({ top: y + cycleHeight, behavior: 'instant' });
      requestAnimationFrame(() => {
        isNormalizing = false;
      });
    }
  };
  window.addEventListener('scroll', loopScrollHandler, { passive: true });

  // Smooth-scroll selected section into center of visible area
  navLinks.forEach((link) => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      const id = (link.getAttribute('href') || '').replace(/^#/, '');
      const target = id ? realWrapper?.querySelector(`#${id}`) || root.querySelector(`#${id}`) : null;
      if (!target) return;

      clickLockUntil = Date.now() + 700;
      setActiveLink(id);

      const topbarHeight = 76;
      const rect = target.getBoundingClientRect();
      const targetTop = rect.top + window.scrollY;
      const availableHeight = window.innerHeight - topbarHeight;
      const centeredTop = targetTop - topbarHeight - Math.max(16, (availableHeight - rect.height) / 2);
      const maxTop = targetTop - topbarHeight - 16;
      const finalTop = Math.max(0, Math.min(centeredTop, maxTop));

      window.scrollTo({ top: finalTop, behavior: 'smooth' });
    });
  });

  // Automatic active-section tracking via IntersectionObserver (real sections only)
  if (typeof IntersectionObserver !== 'undefined' && sections.length) {
    activeObserver = new IntersectionObserver(
      (entries) => {
        if (Date.now() < clickLockUntil) return;
        const visible = entries
          .filter((en) => en.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
        if (visible.length > 0) {
          setActiveLink(visible[0].target.id);
        }
      },
      {
        root: null,
        rootMargin: '-18% 0px -55% 0px',
        threshold: [0.05, 0.25, 0.5]
      }
    );
    sections.forEach((s) => activeObserver.observe(s.el));
  }

  root.querySelector('#ab-topic-search')?.addEventListener('input', (e) => {
    const q = e.target.value.trim().toLowerCase();
    root.querySelectorAll('[data-ab-topic]').forEach((sec) => {
      const hay = `${sec.getAttribute('data-ab-topic') || ''} ${sec.textContent || ''}`.toLowerCase();
      sec.hidden = Boolean(q && !hay.includes(q));
    });
  });

  const fileInput = root.querySelector('#ab-hidden-photo-input');
  let pendingTargetKey = null;

  root.querySelectorAll('[data-ab-upload-photo]').forEach((btn) => {
    btn.addEventListener('click', () => {
      pendingTargetKey = btn.getAttribute('data-ab-upload-photo');
      fileInput?.click();
    });
  });

  root.querySelector('#ab-upload-mvgr-btn')?.addEventListener('click', () => {
    pendingTargetKey = 'mvgr';
    fileInput?.click();
  });

  fileInput?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file || !pendingTargetKey) return;
    try {
      const res = await apiClient.uploadAboutPhoto(pendingTargetKey, file);
      if (res?.config) {
        store.setPreferences({ aboutConfig: res.config });
      } else {
        await store.refreshFromBackend();
      }
      showToast('Photo updated.');
    } catch (err) {
      showToast(err.message || 'Unable to upload photo.');
    } finally {
      e.target.value = '';
    }
  });

  root.querySelector('#ab-edit-team-btn')?.addEventListener('click', () => {
    const cfg = store.getState().aboutConfig || DEFAULT_TEAM_CONFIG;
    const members = cfg.members?.length ? cfg.members : DEFAULT_TEAM_CONFIG.members;

    openModal({
      title: 'Edit Footer — Team Names, Roles & Ending Info',
      bodyHtml: `
        <form id="ab-edit-form" style="display:grid;gap:var(--space-3);">
          <div class="grid-2">
            <div>
              <label class="field__label">Team Heading</label>
              <input id="ab-f-title" class="field__input" required value="${escapeHtml(cfg.team_title)}">
            </div>
            <div>
              <label class="field__label">Institution</label>
              <input id="ab-f-inst" class="field__input" required value="${escapeHtml(cfg.institution)}">
            </div>
          </div>
          ${members
            .map(
              (m, idx) => `
            <div class="grid-2">
              <div>
                <label class="field__label">Member ${idx + 1} Name</label>
                <input class="field__input ab-m-name" data-m-idx="${idx}" required value="${escapeHtml(m.name)}">
              </div>
              <div>
                <label class="field__label">Member ${idx + 1} Role</label>
                <input class="field__input ab-m-role" data-m-idx="${idx}" required value="${escapeHtml(m.role)}">
              </div>
            </div>`
            )
            .join('')}
          <div>
            <label class="field__label">Ending Description</label>
            <textarea id="ab-f-ending" class="field__textarea" rows="3" required>${escapeHtml(cfg.ending_info)}</textarea>
          </div>
          <div id="ab-preview-box" hidden class="surface-card surface-card--subtle" style="padding:var(--space-3);font-size:var(--text-xs);"></div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button type="submit" class="btn btn--primary btn--sm">Save Changes</button>
            <button type="button" class="btn btn--secondary btn--sm" id="ab-preview-btn">Preview</button>
            <button type="button" class="btn btn--tertiary btn--sm" data-modal-close>Cancel</button>
          </div>
        </form>
      `
    });

    document.getElementById('ab-preview-btn')?.addEventListener('click', () => {
      const box = document.getElementById('ab-preview-box');
      if (!box) return;
      box.hidden = false;
      box.innerHTML = `<strong>${escapeHtml(document.getElementById('ab-f-title').value)}</strong> • ${escapeHtml(document.getElementById('ab-f-inst').value)}<br>${escapeHtml(document.getElementById('ab-f-ending').value)}`;
    });

    document.getElementById('ab-edit-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const updatedMembers = members.map((m, idx) => ({
        id: m.id,
        name: document.querySelector(`.ab-m-name[data-m-idx="${idx}"]`)?.value.trim() || m.name,
        role: document.querySelector(`.ab-m-role[data-m-idx="${idx}"]`)?.value.trim() || m.role,
        photo_url: m.photo_url || ''
      }));

      try {
        const saved = await apiClient.updateAboutConfig({
          team_title: document.getElementById('ab-f-title').value.trim(),
          institution: document.getElementById('ab-f-inst').value.trim(),
          mvgr_photo_url: cfg.mvgr_photo_url || '',
          ending_info: document.getElementById('ab-f-ending').value.trim(),
          members: updatedMembers
        });
        store.setPreferences({ aboutConfig: saved });
        closeModal();
        showToast('Footer details saved.');
      } catch (err) {
        showToast(err.message || 'Unable to save details.');
      }
    });
  });
}
