# Responsive & Accessibility Report — SUB ROSA

**Date:** 2026-12-16

---

## 1. Responsive Breakpoints & Layout

- **Desktop (`> 1100px`):** Fixed `248px` sidebar (`--sidebar-width`), `68px` sticky header (`--topbar-height`), `1280px` max content width, `32px` main padding (`--space-8`), `grid-2` / `grid-3` / `grid-4` layouts.
- **Tablet / Small Desktop (`<= 1100px`):** Collapsible sidebar/drawer, reduced horizontal padding, responsive multi-column grids.
- **Mobile:** Native `<dialog>` navigation drawer (`#mobile-drawer`), single-column content stacking, touch-friendly `44px` minimum button height (`.btn`), horizontal scroll wrappers on data tables (`overflow-x: auto`).

## 2. Accessibility Implementations

- Skip-to-main-content link (`<a href="#main-content" class="skip-link">`) in `index.html`.
- Semantic landmarks (`<aside>`, `<header>`, `<main>`, `<footer>`, `<nav aria-label="Breadcrumb">`, `<article>`, `<section aria-labelledby>`).
- Screen-reader labels (`.sr-only`) on search, language selector, and form inputs.
- Visible `:focus-visible` outlines (`2px solid var(--color-teal-muted)`) and accessible contrast (`#173B45` / `#24333A` on `#FFFFFF` / `#F6F8F7`).
- Status badges pair color with explicit text labels (never color alone).
- Live toast announcements (`aria-live="polite"`).
