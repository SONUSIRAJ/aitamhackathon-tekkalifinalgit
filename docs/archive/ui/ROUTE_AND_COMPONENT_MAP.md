# Route and Component Map — Medical AI Platform

**Date:** 2026-12-16  
**Router:** Hash-based Vanilla JS SPA (`src/main.js`)

---

## 1. Registered Routes (`ROUTES` in `src/main.js`)

| Hash Route | Title | Section | Page Module |
|---|---|---|---|
| `#/overview` (default) | Home | Main | `src/pages/DashboardPage.js` |
| `#/records` | My Health | Main | `src/pages/HealthRecordsPage.js` |
| `#/documents` | Medical Records | Main | `src/pages/MedicalDocumentsPage.js` |
| `#/assistant` | Health Assistant | Main | `src/pages/AiAssistantPage.js` |
| `#/lab-reports` | Lab Reports | Health Tools | `src/pages/LabReportsPage.js` |
| `#/prescription-scanner` | Scan Prescription | Health Tools | `src/pages/PrescriptionScannerPage.js` |
| `#/prescriptions` | Medicines | Health Tools | `src/pages/PrescriptionSummaryPage.js` |
| `#/symptoms` | Symptoms | Health Tools | `src/pages/SymptomsHistoryPage.js` |
| `#/early-risk` | Health Assessment | Health Tools | `src/pages/EarlyRiskReviewPage.js` |
| `#/follow-up` | Recommendations | Health Tools | `src/pages/FollowUpPage.js` |
| `#/reports` | Medical Reports | Health Tools | `src/pages/MedicalReportsPage.js` |
| `#/rppg-scanner` | Pulse Studio | Health Tools | `src/rppg/heartbeat/TouchlessScannerPage.js` |
| `#/clinical-review` | Clinician Review | Health Tools | `src/pages/ClinicalReviewPage.js` |
| `#/profile` | My Profile | Account | `src/pages/PatientProfilePage.js` |
| `#/notifications` | Notifications | Account | `src/pages/NotificationsPage.js` |
| `#/settings` | Settings | Account | `src/pages/SettingsPage.js` |
| `#/help` | Help & Support | Account | `src/pages/HelpSupportPage.js` |

## 2. Core Shell Components

- **`src/components/Sidebar.js`** — Renders `NAV_GROUPS` (`Main`, `Health Tools`, `Account`), active state highlighting, role-gated links, and mobile drawer bindings.
- **`src/components/TopHeader.js`** — Renders current route title, section label, and mobile menu trigger (`openMobileDrawer`).
- **`src/services/store.js`** — Central client state store.
- **`src/services/apiClient.js`** — Backend FastAPI HTTP client.
