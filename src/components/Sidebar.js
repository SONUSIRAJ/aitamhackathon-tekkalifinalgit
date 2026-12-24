import { escapeHtml, icon } from '../utils/dom.js';
import { getUiCopy } from '../utils/i18n.js';
import { forceTopbarVisible, setProfileLandingMode } from '../utils/motion.js?v=22';

export const NAV_GROUPS = [
  {
    id: 'main',
    label: 'Main',
    items: [
      { route: 'profile', label: 'My Profile', icon: 'user' },
      { route: 'documents', label: 'Medical Records', icon: 'documents' }
    ]
  },
  {
    id: 'tools',
    label: 'Health Tools',
    i18nKey: 'sectionHealthTools',
    items: [
      { route: 'assistant', label: 'Health Assistant', icon: 'assistant' },
      { route: 'follow-up', label: 'Recommendations', i18nKey: 'navRecommendations', icon: 'followup' },
      { route: 'rppg-scanner', label: 'Pulse Scan', icon: 'heart' },
      { route: 'smartwatch', label: 'Smartwatch', icon: 'clock' },
      { route: 'calorie-calculator', label: 'Nutrition AI', i18nKey: 'navNutrition', icon: 'scale' },
      { route: 'clinical-review', label: 'Clinician Review', icon: 'clinical', roleRequired: 'clinician' }
    ]
  },
  {
    id: 'system',
    label: 'Account',
    items: [
      { route: 'settings', label: 'Settings', icon: 'settings' },
      { route: 'about', label: 'About SUB ROSA', icon: 'info' },
      { route: 'help', label: 'Help & Support', icon: 'help' }
    ]
  }
];

export function renderSidebarMarkup(state, activeRoute, { isMobile = false } = {}) {
  const t = getUiCopy(state.preferredLanguage);
  const unreadCount = state.notifications.filter((n) => !n.read).length;

  const groupsHtml = NAV_GROUPS.map((group) => {
    const groupLabel = group.i18nKey ? t[group.i18nKey] : group.label;
    const visibleItems = group.items.filter(
      (item) => !item.roleRequired || item.roleRequired === state.role
    );
    const itemsHtml = visibleItems
      .map((item) => {
        const isActive = item.route === activeRoute;
        const itemLabel = item.i18nKey ? t[item.i18nKey] : item.label;
        const badgeHtml =
          item.hasUnreadBadge && unreadCount > 0
            ? `<span class="nav-link__badge" aria-label="${unreadCount} unread">${unreadCount}</span>`
            : '';
        return `
          <li class="nav-item">
            <a href="#/${item.route}"
               class="nav-link ${isActive ? 'is-active' : ''}"
               data-route="${item.route}"
               ${isActive ? 'aria-current="page"' : ''}
               title="${escapeHtml(itemLabel)}">
              ${icon(item.icon)}
              <span class="nav-link__label">${escapeHtml(itemLabel)}</span>
              ${badgeHtml}
            </a>
          </li>
        `;
      })
      .join('');

    return `
      <section class="nav-group" aria-label="${escapeHtml(groupLabel)}">
        <div class="nav-group__label">${escapeHtml(groupLabel)}</div>
        <ul class="nav-group__list">${itemsHtml}</ul>
      </section>
    `;
  }).join('');

  return `
    <div class="sidebar__brand">
      <a href="#/profile" class="brand-lockup" data-brand-home title="SUB ROSA — Opening Showcase">
        <div class="brand-mark" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
            <path d="M3 12h4l3-6 4 12 3-6h4" stroke="#2DD4BF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </div>
        <div class="brand-text">
          <div class="brand-title">SUB ROSA</div>
          <div class="brand-subtitle">Healthcare Platform</div>
        </div>
      </a>
      ${
        isMobile
          ? `<button type="button" class="sidebar__collapse-btn" data-mobile-close aria-label="Close navigation menu" autofocus>${icon('collapse', 'nav-link__icon')}</button>`
          : `<button type="button" class="sidebar__collapse-btn" id="sidebar-collapse-btn" aria-label="${state.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}" aria-expanded="${!state.sidebarCollapsed}" title="${state.sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}">${icon(state.sidebarCollapsed ? 'expand' : 'collapse', 'nav-link__icon')}</button>`
      }
    </div>

    <div class="sidebar__scroll">
      ${groupsHtml}
    </div>
  `;
}

export function bindSidebarEvents(rootEl, store, onNavigate) {
  const collapseBtn = rootEl.querySelector('#sidebar-collapse-btn');
  if (collapseBtn) {
    collapseBtn.addEventListener('click', () => store.toggleSidebarCollapse());
  }

  rootEl.querySelector('[data-brand-home]')?.addEventListener('click', (e) => {
    setProfileLandingMode('intro');
    document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
    if (window.location.hash === '#/profile' || !window.location.hash) {
      e.preventDefault();
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
    if (onNavigate) onNavigate();
  });

  rootEl.querySelectorAll('[data-route]').forEach((link) => {
    link.addEventListener('click', (e) => {
      const route = link.getAttribute('data-route');
      if (route === 'profile') {
        setProfileLandingMode('content');
        forceTopbarVisible({ lockMs: 900 });
        if (window.location.hash === '#/profile') {
          e.preventDefault();
          const content = document.getElementById('mp-profile-content');
          if (content) {
            const topbar = document.getElementById('topbar');
            const offset = (topbar ? Math.round(topbar.getBoundingClientRect().bottom) : 76) + 18;
            const y = Math.max(0, Math.round(content.getBoundingClientRect().top + window.scrollY - offset));
            window.scrollTo({ top: y, behavior: 'smooth' });
          }
        }
      }
      document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
      if (onNavigate) onNavigate();
    });

    const showCollapsedTooltip = () => {
      if (!store.getState().sidebarCollapsed) return;
      document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
      const rect = link.getBoundingClientRect();
      const tip = document.createElement('div');
      tip.className = 'sidebar-tooltip';
      tip.setAttribute('role', 'tooltip');
      tip.textContent = link.getAttribute('title') || '';
      tip.style.left = `${rect.right + 10}px`;
      tip.style.top = `${rect.top + rect.height / 2}px`;
      document.body.appendChild(tip);
    };
    const hideCollapsedTooltip = () => {
      document.querySelectorAll('.sidebar-tooltip').forEach((el) => el.remove());
    };
    link.addEventListener('mouseenter', showCollapsedTooltip);
    link.addEventListener('focus', showCollapsedTooltip);
    link.addEventListener('mouseleave', hideCollapsedTooltip);
    link.addEventListener('blur', hideCollapsedTooltip);
  });
}
