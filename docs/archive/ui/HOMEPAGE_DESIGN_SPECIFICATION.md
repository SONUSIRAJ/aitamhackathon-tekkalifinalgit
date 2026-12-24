# Homepage Design Specification — SUB ROSA

**Date:** 2026-12-16  
**File:** `src/pages/DashboardPage.js`

---

## Section Hierarchy (Top to Bottom)

1. **Welcome Header:** Time-aware greeting (`Good morning / Good afternoon / Good evening, [Patient Name].`), subtitle `"Your health information, organized in one place."`, current date, and last profile update date when available.
2. **Attention Required:** Surfaces unverified reports, pending recommendations, or missing risk screenings with amber styling (`surface-card--amber`) and direct action links; displays calm `"You're all caught up."` when none exist.
3. **Your Health Overview (Max 4 Cards):** Blood Pressure (systolic/diastolic + measurement date), Weight (`kg` + measurement date), Lab Reports (latest report + date/status), and Health Assessments (latest screening category + link to Early Risk Review). Missing measurements never display `0`.
4. **Quick Actions (Exactly 4):** `Upload Medical Report`, `Describe Symptoms`, `Health Assessment`, `View Medical Records`.
5. **Health Assistant Entry:** `"Have a question about your health records?"` with direct navigation to `#/assistant` and `#/help`.
6. **Recent Activity:** Latest 3–4 patient-facing events with date, status, and provenance badge (no internal OCR/server logs).
7. **Minimal Footer (`#app-footer`):** SUB ROSA identity, clinical caution notice, and links to About, Privacy, and Help & Safety.
