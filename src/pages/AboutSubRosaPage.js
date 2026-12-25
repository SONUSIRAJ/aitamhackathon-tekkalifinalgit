import { escapeHtml, icon } from '../utils/dom.js';
import { renderSafetyBanner } from '../components/SafetyBanner.js';

export const ABOUT_FEATURES = [
  {
    route: 'rppg-scanner',
    title: 'Pulse Scan',
    tag: 'rPPG v2',
    desc: 'Estimate heart rate contactlessly using your webcam with multi-ROI signal consensus.',
    icon: 'heart',
    tone: 'red'
  },
  {
    route: 'smartwatch',
    title: 'Smartwatch',
    tag: 'BLE Live',
    desc: 'Sync live heart rate, SpO2, daily steps, sleep stages, and wrist SOS alerts over Bluetooth.',
    icon: 'clock',
    tone: 'teal'
  },
  {
    route: 'calorie-calculator',
    title: 'Nutrition AI',
    tag: 'Meal Plan',
    desc: 'Personalized meal guidance, food logging, macro tracking, and report-aware diet tips.',
    icon: 'scale',
    tone: 'green'
  },
  {
    route: 'assistant',
    title: 'Health Assistant',
    tag: 'RAG Chat',
    desc: 'Ask health questions and get evidence-linked answers powered by local Medical RAG.',
    icon: 'assistant',
    tone: 'teal'
  },
  {
    route: 'documents',
    title: 'Medical Records',
    tag: 'Vault',
    desc: 'Store, upload, organize, and share your medical documents and clinical history.',
    icon: 'folder',
    tone: 'sky'
  },
  {
    route: 'prescription-scanner',
    title: 'Prescription OCR',
    tag: 'OCR Scan',
    desc: 'Scan prescriptions and extract medicines, dosage schedules, and instructions.',
    icon: 'scan',
    tone: 'lavender'
  },
  {
    route: 'lab-reports',
    title: 'Laboratory Intelligence',
    tag: 'Lab Trends',
    desc: 'Understand lab reports with simple explanations, flagged ranges, and historical trends.',
    icon: 'flask',
    tone: 'green'
  },
  {
    route: 'follow-up',
    title: 'Recommendations',
    tag: 'Risk Engine',
    desc: 'Your health risk snapshot and personalized, evidence-linked next care steps.',
    icon: 'sparkles',
    tone: 'amber'
  },
  {
    route: 'symptoms',
    title: 'Symptom Investigation',
    tag: 'Guided Flow',
    desc: 'Structured questions to log, track, and understand your symptoms before a visit.',
    icon: 'stethoscope',
    tone: 'sky'
  }
];

function scrollToSection(id) {
  const el = document.getElementById(id);
  if (!el) return;
  const reduced =
    document.documentElement.getAttribute('data-reduced-motion') === 'true' ||
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
}

export function renderAboutShowcaseSections(state) {
  const vitals = state.fullProfile?.vitals || state.fullProfile?.vital_measurements || [];
  const latestRppg =
    vitals.find((v) => v.device_source === 'rppg_estimate') ||
    (state.rppgMeasurements || [])[0] ||
    null;
  const docs = state.documents || [];

  return `
    <!-- HERO WELCOME CARD -->
    <section class="ov-hero" aria-labelledby="ov-welcome-heading">
      <div>
        <h2 id="ov-welcome-heading" class="ov-hero__title">
          Welcome to <span class="ov-hero__brand">Inochi</span>
        </h2>
        <p style="font-size:var(--text-xs);font-weight:600;letter-spacing:0.12em;text-transform:uppercase;color:var(--color-teal-700);margin-block-start:6px;">
          Detect to Protect
        </p>
        <p class="ov-hero__desc">
          An AI-powered health companion that helps you organize medical information, understand your health and take better, informed care.
        </p>
        <div class="ov-hero__ctas">
          <button type="button" class="btn btn--primary" id="ov-explore-cta">
            <span>Explore Features</span>
            ${icon('arrowRight', 'ui-ico', 16)}
          </button>
          <button type="button" class="btn btn--secondary" id="ov-how-cta">
            ${icon('playCircle', 'ui-ico', 16)}
            <span>How It Works</span>
          </button>
        </div>
      </div>

      <!-- Genuine Miniature UI Preview of Inochi Desktop & Mobile Workspace -->
      <div class="ov-preview" aria-hidden="true">
        <div class="ov-preview__desktop">
          <div class="ov-preview__bar">
            <span>Inochi</span>
            <span class="ov-preview__dots"><span></span><span></span><span></span></span>
          </div>
          <div class="ov-preview__body">
            <div class="ov-preview__nav">
              <div class="ov-preview__nav-pill is-on"></div>
              <div class="ov-preview__nav-pill"></div>
              <div class="ov-preview__nav-pill"></div>
              <div class="ov-preview__nav-pill"></div>
              <div class="ov-preview__nav-pill"></div>
            </div>
            <div class="ov-preview__cards">
              <div class="ov-preview__tile">
                <span class="ov-preview__tile-label">Records</span>
                <span class="ov-preview__tile-val">${docs.length}</span>
              </div>
              <div class="ov-preview__tile">
                <span class="ov-preview__tile-label">Medicines</span>
                <span class="ov-preview__tile-val">${(state.prescriptions || []).length}</span>
              </div>
              <div class="ov-preview__tile">
                <span class="ov-preview__tile-label">Assistant</span>
                <span class="ov-preview__tile-val">RAG</span>
              </div>
              <div class="ov-preview__tile">
                <span class="ov-preview__tile-label">Pulse</span>
                <span class="ov-preview__tile-val">${latestRppg?.pulse_bpm || latestRppg?.bpm ? `${latestRppg.pulse_bpm || latestRppg.bpm} BPM` : 'Ready'}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="ov-preview__phone">
          <div class="ov-preview__phone-head">Inochi</div>
          <div class="ov-preview__phone-rows">
            <span></span>
            <span></span>
            <span></span>
            <span></span>
          </div>
        </div>
      </div>

      <!-- Five Key Value Highlights -->
      <ul class="ov-checklist">
        <li class="ov-checklist__item">
          <span class="ov-checklist__ico" aria-hidden="true">${icon('check', 'ui-ico', 13)}</span>
          <span>Organize Health Records</span>
        </li>
        <li class="ov-checklist__item">
          <span class="ov-checklist__ico" aria-hidden="true">${icon('check', 'ui-ico', 13)}</span>
          <span>Get AI Health Guidance</span>
        </li>
        <li class="ov-checklist__item">
          <span class="ov-checklist__ico" aria-hidden="true">${icon('check', 'ui-ico', 13)}</span>
          <span>Track &amp; Review Health Risks</span>
        </li>
        <li class="ov-checklist__item">
          <span class="ov-checklist__ico" aria-hidden="true">${icon('check', 'ui-ico', 13)}</span>
          <span>Set Reminders &amp; Appointments</span>
        </li>
        <li class="ov-checklist__item">
          <span class="ov-checklist__ico" aria-hidden="true">${icon('check', 'ui-ico', 13)}</span>
          <span>Understand Reports &amp; Prescriptions</span>
        </li>
      </ul>
    </section>

    <!-- MIDDLE ROW: WHY Inochi + HOW TO USE Inochi -->
    <div class="ov-mid-grid">
      <section class="surface-card" aria-labelledby="ov-why-heading">
        <div class="ov-card-head">
          <span class="ov-head-ico" aria-hidden="true">${icon('target', 'ui-ico', 18)}</span>
          <div>
            <h2 id="ov-why-heading" class="card-title">Why Inochi?</h2>
            <p class="card-subtitle">It solves common healthcare challenges in one place.</p>
          </div>
        </div>

        <div class="ov-why-cols">
          <div class="ov-why-item">
            <span class="ov-why-item__ico" aria-hidden="true">${icon('fileText', 'ui-ico', 20)}</span>
            <span class="ov-why-item__title">All Health Information in one place</span>
          </div>
          <div class="ov-why-item">
            <span class="ov-why-item__ico" aria-hidden="true">${icon('bolt', 'ui-ico', 20)}</span>
            <span class="ov-why-item__title">Faster &amp; Easier Understanding</span>
          </div>
          <div class="ov-why-item">
            <span class="ov-why-item__ico" aria-hidden="true">${icon('checkCircle', 'ui-ico', 20)}</span>
            <span class="ov-why-item__title">Better Care Decisions</span>
          </div>
        </div>
      </section>

      <section class="surface-card" id="ov-how-to-use" aria-labelledby="ov-how-heading">
        <div class="ov-card-head">
          <span class="ov-head-ico" aria-hidden="true">${icon('playCircle', 'ui-ico', 18)}</span>
          <div>
            <h2 id="ov-how-heading" class="card-title">How to Use Inochi?</h2>
            <p class="card-subtitle">A simple 4-step process to get the most out of the platform.</p>
          </div>
        </div>

        <div class="ov-steps-row">
          <a href="#/documents" class="ov-step-card">
            <div class="ov-step-top">
              <span class="ov-step-num">1</span>
              ${icon('upload', 'ui-ico', 18)}
            </div>
            <div class="ov-step-title">Add Your Data</div>
            <p class="ov-step-desc">Upload records or enter basic details</p>
          </a>

          <a href="#/assistant" class="ov-step-card">
            <div class="ov-step-top">
              <span class="ov-step-num">2</span>
              ${icon('sparkles', 'ui-ico', 18)}
            </div>
            <div class="ov-step-title">Use AI Tools</div>
            <p class="ov-step-desc">Ask questions, analyze reports, or check risks</p>
          </a>

          <a href="#/profile" class="ov-step-card">
            <div class="ov-step-top">
              <span class="ov-step-num">3</span>
              ${icon('calendar', 'ui-ico', 18)}
            </div>
            <div class="ov-step-title">Take Action</div>
            <p class="ov-step-desc">Set reminders, book appointments, or follow recommendations</p>
          </a>

          <a href="#/lab-reports" class="ov-step-card">
            <div class="ov-step-top">
              <span class="ov-step-num">4</span>
              ${icon('trendingUp', 'ui-ico', 18)}
            </div>
            <div class="ov-step-title">Stay Informed</div>
            <p class="ov-step-desc">Track your health and review progress</p>
          </a>
        </div>
      </section>
    </div>

    <!-- EXPLORE OUR FEATURES (PINNED HORIZONTAL SCROLL SHOWCASE) -->
    <section class="surface-card ov-showcase" id="ov-explore-features" aria-labelledby="ov-features-heading">
      <div class="ov-showcase__head">
        <div class="ov-card-head" style="margin-block-end:0;">
          <span class="ov-head-ico" aria-hidden="true">${icon('overview', 'ui-ico', 18)}</span>
          <div>
            <h2 id="ov-features-heading" class="card-title">Explore Our Features</h2>
            <p class="card-subtitle">Scroll vertically to glide through Health Tools &amp; modules — click any card to open.</p>
          </div>
        </div>
        <div class="ov-showcase__counter num-tabular" aria-hidden="true">
          <span class="ov-showcase__index" id="ov-showcase-index">01</span>
          <span class="ov-showcase__sep">/</span>
          <span>${String(ABOUT_FEATURES.length).padStart(2, '0')}</span>
        </div>
      </div>

      <div class="ov-showcase__viewport" id="ov-showcase-viewport">
        <div class="ov-showcase__track" id="ov-showcase-track">
          ${ABOUT_FEATURES.map(
            (feat, idx) => `
            <a href="#/${escapeHtml(feat.route)}" class="ov-feat-tile ov-showcase-card ov-showcase-card--${escapeHtml(feat.tone)}">
              <div class="ov-showcase-card__top">
                <span class="ov-feat-ico ov-feat-ico--${escapeHtml(feat.tone)}" aria-hidden="true">
                  ${icon(feat.icon, 'ui-ico', 22)}
                </span>
                <div class="ov-showcase-card__meta">
                  <span class="ov-showcase-card__tag ov-showcase-card__tag--${escapeHtml(feat.tone)}">${escapeHtml(feat.tag)}</span>
                  <span class="ov-showcase-card__num num-tabular">${String(idx + 1).padStart(2, '0')}</span>
                </div>
              </div>
              <div class="ov-showcase-card__body">
                <div class="ov-feat-title ov-showcase-card__title">${escapeHtml(feat.title)}</div>
                <p class="ov-feat-desc ov-showcase-card__desc">${escapeHtml(feat.desc)}</p>
              </div>
              <div class="ov-showcase-card__foot">
                <span>Open module</span>
                <span class="ov-feat-arrow" aria-hidden="true">${icon('arrowRight', 'ui-ico', 16)}</span>
              </div>
            </a>`
          ).join('')}
        </div>
      </div>

      <div class="ov-showcase__footer">
        <div class="ov-showcase__progress-track" aria-hidden="true">
          <div class="ov-showcase__progress-fill" id="ov-showcase-progress"></div>
        </div>
        <span class="ov-showcase__hint">Scroll to explore &rarr;</span>
      </div>
    </section>
  `;
}

export function renderAboutSubRosaPage(state) {
  return `
    <div class="ov-shell">
      <header class="ov-page-head">
        <div>
          <h1 class="page-hero-title">About Inochi</h1>
          <p class="card-subtitle">Detect to Protect — quickly understand Inochi and start using it.</p>
        </div>
        <a href="#/profile" class="btn btn--secondary btn--sm">
          <span>Go to My Profile</span>
          ${icon('arrowRight', 'ui-ico', 15)}
        </a>
      </header>

      ${renderAboutShowcaseSections(state)}

      ${renderSafetyBanner()}
    </div>
  `;
}

export function bindAboutSubRosaPage(root) {
  root.querySelector('#ov-explore-cta')?.addEventListener('click', () => scrollToSection('ov-explore-features'));
  root.querySelector('#ov-how-cta')?.addEventListener('click', () => scrollToSection('ov-how-to-use'));
}
