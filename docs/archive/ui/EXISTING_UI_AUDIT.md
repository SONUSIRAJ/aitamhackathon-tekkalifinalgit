# Existing UI/UX Audit

**Audit Date:** 2026-12-16  
**Stack:** Vanilla JS ES Modules (`index.html`, `src/main.js`, `src/pages/*`, `src/components/*`, `src/styles/*`).

## Key Findings
1. **Navigation Clutter (`Sidebar.js`):**
   - `NAV_GROUPS` exposed 17 items with overlapping labels (`Medical Documents` vs `Medical Reports` vs `Lab Reports`, `Prescription Scanner` vs `Prescription Summary`) and technical names (`Early Risk Review`, `Touchless HR (Pulse Studio)`, `AI Assistant`).
2. **Technical & Prototype Jargon Exposed to Patients:**
   - `DashboardPage.js`: `"SUB ROSA Health Hub • Demo Workspace"`, `"Isolated Innovation 02"`, `"rPPG Estimate"`.
   - `EarlyRiskReviewPage.js`: `"Innovation 01 — Early Risk Review Workflow (SET 03)"`, `"RAG Boundary: Not Configured (Demo Placeholders)"`, `"Step 5–8: RAG PLACEHOLDER"`, `"RAG Scheduled Phase 3"`.
   - `AiAssistantPage.js`: `"Medical AI Chat & Voice Assistant"` with `"Local Ollama"` / technical jargon in subtitle.
   - `SymptomsHistoryPage.js`: `"Symptoms & Medical History Intake"` + `"Adaptive Symptom Interview (EN / HI / TE)"`.
3. **Visual Hierarchy & Card Density:**
   - `DashboardPage.js` stacked 10+ cards/blocks (banner + welcome + 4-step rail + 4 KPI cards + 2 split cards + activity table).
   - `EarlyRiskReviewPage.js` showed raw demo placeholder cards above the real deterministic risk screening and image upload tools.
4. **Preserved Assets:**
   - Clean `tokens.css` palette, `ProvenanceBadge.js`, `SafetyBanner.js`, `Modal.js`, `PrescriptionScannerPage.js`/`Modal.js` (already simplified), and all working backend API bindings in `apiClient.js`.
