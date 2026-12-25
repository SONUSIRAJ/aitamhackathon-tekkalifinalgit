import { escapeHtml } from '../utils/dom.js';
import { renderAboutShowcaseSections, bindAboutSubRosaPage } from './AboutSubRosaPage.js?v=20';
import { renderActiveScheduleVitalsSection, bindActiveScheduleVitalsSection } from '../components/ActiveScheduleVitalsSection.js?v=20';

export function renderDashboardPage(state) {
  const todayLabel = new Date().toLocaleDateString('en-US', {
    weekday: 'long',
    year: 'numeric',
    month: 'short',
    day: 'numeric'
  });

  return `
    <div class="ov-shell">
      <header class="ov-page-head">
        <div>
          <h1 class="page-hero-title">Overview</h1>
          <p class="card-subtitle">Detect to Protect — quickly understand Inochi and start using it.</p>
        </div>
        <time class="ov-date-meta">${escapeHtml(todayLabel)}</time>
      </header>

      ${renderAboutShowcaseSections(state)}
      ${renderActiveScheduleVitalsSection(state)}
    </div>
  `;
}

export function bindDashboardPage(root, store) {
  bindAboutSubRosaPage(root);
  bindActiveScheduleVitalsSection(root, store);
}
