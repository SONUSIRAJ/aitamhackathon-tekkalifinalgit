# Navigation & Information Architecture — SUB ROSA

**Date:** 2026-12-16  
**Files:** `src/components/Sidebar.js`, `src/components/TopHeader.js`, `src/main.js`

---

## Sidebar Navigation (`NAV_GROUPS`)

| Group | Route | Label | Notes |
|---|---|---|---|
| **Main** | `#/overview` | Overview | Patient homepage |
| **My Health** | `#/profile` | My Profile | Demographics, history, meds, allergies, vitals, lifestyle |
| **My Health** | `#/documents` | Medical Records | Document library, upload, search, categories |
| **My Health** | `#/lab-reports` | Lab Reports | Structured lab extraction & historical trends |
| **My Health** | `#/prescriptions` | Medicines | Prescription summary |
| **My Health** | `#/symptoms` | Symptoms | Guided symptom interview & red-flag escalation |
| **Health Tools** | `#/assistant` | Health Assistant | Multilingual RAG + voice assistant |
| **Health Tools** | `#/early-risk` | Early Risk Review | Screening checks + Medical Image Review |
| **Health Tools** | `#/follow-up` | Recommendations | Checkup, specialty, lifestyle & follow-up tracking |
| **Health Tools** | `#/rppg-scanner` | Pulse Studio | Independent contactless rPPG innovation |
| **Health Tools** | `#/clinical-review` | Clinician Review | Role-gated (`clinician` only) |
| **Account** | `#/settings` | Settings | Display density, view mode, language |
| **Account** | `#/help` | Help & Safety | About & Safety Centre |

## Header & Mobile Navigation

- **TopHeader:** Sticky 68px bar with mobile menu button, breadcrumb, functional search, unread notification bell, language selector (`EN` / `HI` / `TE`), primary CTA, and profile shortcut. No internal AI provider/model IDs are exposed in the header.
- **Mobile Drawer:** Native `<dialog>` (`#mobile-drawer`) sharing the exact same route labels and bindings.
