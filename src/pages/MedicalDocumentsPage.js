import { escapeHtml, icon, showToast } from '../utils/dom.js';
import { formatBytes } from '../utils/format.js';
import { renderProvenanceBadge } from '../components/ProvenanceBadge.js';
import { closeModal, openModal } from '../components/Modal.js';
import { PrescriptionScannerModal } from '../components/PrescriptionScannerModal.js';
import { apiClient } from '../services/apiClient.js';
import { openStartWoundModal, openWoundDetailModal } from './records/WoundProgressSection.js?v=2';
import { renderHealthTrendsCardShell, bindHealthTrendsCard } from '../components/HealthTrendsCard.js?v=27';

const ALLOWED_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg', '.webp'];
const MAX_BYTES = 15 * 1024 * 1024;

let selectedFolder = 'all';
let filterCategory = 'all';
let filterDate = '';
let searchQuery = '';
let sortOrder = 'newest';
let visibleLimit = 10;

function isImageDoc(doc) {
  const mime = String(doc?.mimeType || '').toLowerCase();
  if (mime.startsWith('image/')) return true;
  return /\.(png|jpe?g|webp)$/i.test(String(doc?.name || ''));
}

function mapDocFolder(category, customNames = new Set()) {
  const raw = String(category || '').trim();
  const c = raw.toLowerCase();
  if (customNames.has(c)) return `custom:${raw}`;
  if (c.includes('lab')) return 'lab_reports';
  if (c.includes('prescription') || c === 'rx') return 'prescriptions';
  if (c.includes('medicine')) return 'medicines';
  if (c.includes('history')) return 'medical_history';
  if (c.includes('wound')) return 'wound_progress';
  if (c.includes('document') || c.includes('scan') || c.includes('discharge') || c.includes('note')) return 'medical_documents';
  return 'other';
}

function buildUnifiedRecords(state) {
  const items = [];
  const customNames = new Set((state.recordFolders || []).map((cf) => String(cf.name || '').trim().toLowerCase()).filter(Boolean));

  (state.documents || []).forEach((doc) => {
    const folder = mapDocFolder(doc.category, customNames);
    items.push({
      id: doc.id,
      kind: 'document',
      folder,
      name: doc.name,
      categoryLabel: doc.category || 'Medical Document',
      date: String(doc.uploadedAt || '').slice(0, 10) || 'Recent',
      time: String(doc.uploadedAt || '').slice(11, 16) || '',
      description: doc.summary || 'Uploaded health document',
      status: doc.status === 'processed' ? 'Processed' : doc.status || 'Ready to review',
      provenance: doc.provenance || 'extracted',
      thumbUrl: isImageDoc(doc) ? `/api/documents/${encodeURIComponent(doc.id)}/file` : '',
      raw: doc
    });
  });

  (state.prescriptions || []).forEach((rx) => {
    items.push({
      id: rx.id,
      kind: 'medicine',
      folder: 'medicines',
      name: `${rx.medication}${rx.dosage ? ` (${rx.dosage})` : ''}`,
      categoryLabel: 'Medicine',
      date: String(rx.updatedAt || rx.createdAt || '').slice(0, 10) || 'Recent',
      time: '',
      description: rx.instruction || `${rx.frequency || 'Prescribed medicine'}`,
      status: rx.verified ? 'Verified' : 'Needs Verification',
      provenance: rx.provenance || 'extracted',
      raw: rx
    });
  });

  (state.symptomsAndHistory || []).forEach((sym) => {
    items.push({
      id: sym.id,
      kind: 'history',
      folder: 'medical_history',
      name: sym.title,
      categoryLabel: 'Medical History',
      date: String(sym.date || sym.loggedAt || '').slice(0, 10) || 'Recent',
      time: '',
      description: sym.notes || `${sym.duration || ''} • ${sym.severity || ''}`,
      status: sym.status || 'Recorded',
      provenance: sym.provenance || 'patient_provided',
      raw: sym
    });
  });

  (state.wounds || []).forEach((wnd) => {
    const entries = wnd.entries || [];
    const latest = entries[entries.length - 1] || null;
    items.push({
      id: wnd.id,
      kind: 'wound',
      folder: 'wound_progress',
      name: wnd.title,
      categoryLabel: 'Wound Progress',
      date: String(wnd.start_date || wnd.created_at || '').slice(0, 10),
      time: '',
      description: `${wnd.body_location} • ${entries.length} ${entries.length === 1 ? 'photo' : 'photos'}`,
      status: wnd.status || 'Active',
      provenance: 'patient_provided',
      thumbUrl: latest?.photo_url || '',
      raw: wnd
    });
  });

  return items;
}

function pillClass(folder) {
  if (folder === 'medicines') return 'mr-cat-pill--med';
  if (folder === 'lab_reports') return 'mr-cat-pill--lab';
  if (folder === 'prescriptions') return 'mr-cat-pill--rx';
  if (folder === 'wound_progress') return 'mr-cat-pill--wound';
  return 'mr-cat-pill--default';
}

export function renderMedicalDocumentsPage(state) {
  const allItems = buildUnifiedRecords(state);
  const counts = {
    all: allItems.length,
    medical_documents: allItems.filter((i) => i.folder === 'medical_documents').length,
    lab_reports: allItems.filter((i) => i.folder === 'lab_reports').length,
    prescriptions: allItems.filter((i) => i.folder === 'prescriptions').length,
    medicines: allItems.filter((i) => i.folder === 'medicines').length,
    medical_history: allItems.filter((i) => i.folder === 'medical_history').length,
    wound_progress: allItems.filter((i) => i.folder === 'wound_progress').length,
    other: allItems.filter((i) => i.folder === 'other').length
  };

  const folders = [
    { id: 'all', label: 'All Records', icon: 'documents', count: counts.all },
    { id: 'medical_documents', label: 'Medical Documents', icon: 'documents', count: counts.medical_documents },
    { id: 'lab_reports', label: 'Lab Reports', icon: 'risk', count: counts.lab_reports },
    { id: 'prescriptions', label: 'Prescriptions', icon: 'rx', count: counts.prescriptions },
    { id: 'medicines', label: 'Medicines', icon: 'rx', count: counts.medicines },
    { id: 'medical_history', label: 'Medical History', icon: 'symptoms', count: counts.medical_history },
    { id: 'wound_progress', label: 'Wound Progress', icon: 'heart', count: counts.wound_progress },
    { id: 'other', label: 'Other Records', icon: 'overview', count: counts.other }
  ];

  const matchesFolder = (itemFolder, target) => {
    if (target === 'all') return true;
    if (String(target).startsWith('custom:')) {
      return String(itemFolder).toLowerCase() === String(target).toLowerCase();
    }
    return itemFolder === target;
  };

  let filtered = allItems.filter((item) => {
    if (!matchesFolder(item.folder, selectedFolder)) return false;
    if (!matchesFolder(item.folder, filterCategory)) return false;
    if (filterDate && !item.date.startsWith(filterDate)) return false;
    if (searchQuery) {
      const q = searchQuery.toLowerCase();
      if (!item.name.toLowerCase().includes(q) && !item.description.toLowerCase().includes(q) && !item.categoryLabel.toLowerCase().includes(q)) {
        return false;
      }
    }
    return true;
  });

  filtered.sort((a, b) => (sortOrder === 'oldest' ? a.date.localeCompare(b.date) : b.date.localeCompare(a.date)));
  const visibleItems = filtered.slice(0, visibleLimit);

  return `
    <div class="mr-shell">
      <!-- 8 FEATURE SHORTCUTS (4x2 GRID) -->
      <section class="mr-shortcuts" aria-label="Medical Records Quick Actions">
        <button type="button" class="mr-shortcut mr-shortcut--primary" id="mr-btn-capture">
          <span class="mr-shortcut__icon">${icon('camera', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Capture Health Record</div>
            <div class="mr-shortcut__sub">Take a photo or scan (docs, reports, wounds)</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut mr-shortcut--secondary" id="mr-btn-upload">
          <span class="mr-shortcut__icon">${icon('upload', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Upload Health Record</div>
            <div class="mr-shortcut__sub">From device (image / PDF)</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-med-analysis">
          <span class="mr-shortcut__icon">${icon('rx', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Medicine Analysis</div>
            <div class="mr-shortcut__sub">Identify &amp; learn</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-report-summary">
          <span class="mr-shortcut__icon">${icon('documents', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Report Summary</div>
            <div class="mr-shortcut__sub">Key results &amp; insights</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-health-insights">
          <span class="mr-shortcut__icon">${icon('heart', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Health Insights</div>
            <div class="mr-shortcut__sub">AI-suggested explanations</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-set-reminder">
          <span class="mr-shortcut__icon">${icon('bell', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Set Reminder</div>
            <div class="mr-shortcut__sub">For medicines &amp; follow-ups</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-organize">
          <span class="mr-shortcut__icon">${icon('overview', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">Organize Records</div>
            <div class="mr-shortcut__sub">Sort and manage easily</div>
          </span>
        </button>

        <button type="button" class="mr-shortcut" id="mr-btn-progress">
          <span class="mr-shortcut__icon">${icon('risk', 'nav-link__icon')}</span>
          <span>
            <div class="mr-shortcut__title">View Progress</div>
            <div class="mr-shortcut__sub">Wounds &amp; lab trends</div>
          </span>
        </button>
      </section>

      <!-- RECORD FOLDERS (LEFT) + RECORD TIMELINE (RIGHT) -->
      <div class="mr-workspace">
        <aside class="mr-panel" aria-label="Record Folders">
          <div class="mr-panel__head" style="margin-block-end:var(--space-3);">
            <h2 class="mr-panel__title">${icon('documents', 'nav-link__icon')} Record Folders</h2>
          </div>

          <div class="mr-folder-list">
            ${folders
              .map(
                (f) => `
              <button type="button" class="mr-folder-btn ${selectedFolder === f.id ? 'is-active' : ''}" data-mr-folder="${f.id}">
                <span class="mr-folder-btn__left">${icon(f.icon, 'nav-link__icon')} <span>${escapeHtml(f.label)}</span></span>
                <span class="mr-folder-count">${f.count}</span>
              </button>`
              )
              .join('')}
          </div>

          ${
            (state.recordFolders || []).length
              ? `<div style="margin-block-start:var(--space-3);padding-block-start:var(--space-3);border-block-start:1px solid var(--color-border-subtle);">
                  <div class="card-subtitle" style="margin-block-end:6px;">Custom Folders</div>
                  <div class="mr-folder-list">
                    ${(state.recordFolders || [])
                      .map((cf) => {
                        const fid = `custom:${cf.name}`;
                        const active = String(selectedFolder).toLowerCase() === fid.toLowerCase();
                        const cnt = allItems.filter((i) => String(i.folder).toLowerCase() === fid.toLowerCase()).length;
                        return `
                          <div style="display:flex;align-items:center;gap:4px;">
                            <button type="button" class="mr-folder-btn ${active ? 'is-active' : ''}" data-mr-folder="${escapeHtml(fid)}" style="flex:1;min-inline-size:0;">
                              <span class="mr-folder-btn__left">${icon('documents', 'nav-link__icon')} <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(cf.name)}</span></span>
                              <span class="mr-folder-count">${cnt}</span>
                            </button>
                            <button type="button" class="btn btn--ghost btn--sm" data-mr-del-folder="${escapeHtml(cf.id)}" data-mr-del-folder-name="${escapeHtml(cf.name)}" title="Delete folder ${escapeHtml(cf.name)}" aria-label="Delete folder ${escapeHtml(cf.name)}" style="padding:4px 7px;min-block-size:32px;color:var(--color-text-secondary);">&times;</button>
                          </div>`;
                      })
                      .join('')}
                  </div>
                </div>`
              : ''
          }

          <div style="margin-block-start:var(--space-4);padding-block-start:var(--space-3);border-block-start:1px solid var(--color-border-subtle);">
            <button type="button" class="btn btn--secondary btn--sm" id="mr-start-wound-btn" style="width:100%;">+ Start Wound Tracking</button>
          </div>
        </aside>

        <section class="mr-panel" aria-label="Record Timeline">
          <div class="mr-panel__head">
            <h2 class="mr-panel__title">${icon('clock', 'nav-link__icon')} Record Timeline</h2>
            <div class="mr-timeline-controls">
              <input type="search" id="mr-search-input" class="field__input" style="width:170px;min-block-size:36px;" placeholder="Search records..." value="${escapeHtml(searchQuery)}">
              <select id="mr-cat-filter" class="field__select" style="width:auto;min-block-size:36px;">
                <option value="all" ${filterCategory === 'all' ? 'selected' : ''}>All Records</option>
                <option value="medical_documents" ${filterCategory === 'medical_documents' ? 'selected' : ''}>Medical Documents</option>
                <option value="lab_reports" ${filterCategory === 'lab_reports' ? 'selected' : ''}>Lab Reports</option>
                <option value="prescriptions" ${filterCategory === 'prescriptions' ? 'selected' : ''}>Prescriptions</option>
                <option value="medicines" ${filterCategory === 'medicines' ? 'selected' : ''}>Medicines</option>
                <option value="medical_history" ${filterCategory === 'medical_history' ? 'selected' : ''}>Medical History</option>
                <option value="wound_progress" ${filterCategory === 'wound_progress' ? 'selected' : ''}>Wound Progress</option>
                <option value="other" ${filterCategory === 'other' ? 'selected' : ''}>Other Records</option>
                ${(state.recordFolders || []).map((cf) => {
                  const val = `custom:${cf.name}`;
                  return `<option value="${escapeHtml(val)}" ${String(filterCategory).toLowerCase() === val.toLowerCase() ? 'selected' : ''}>${escapeHtml(cf.name)}</option>`;
                }).join('')}
              </select>
              <input type="date" id="mr-date-filter" class="field__input" style="width:auto;min-block-size:36px;" value="${escapeHtml(filterDate)}" title="Filter by date">
              <select id="mr-sort-select" class="field__select" style="width:auto;min-block-size:36px;">
                <option value="newest" ${sortOrder === 'newest' ? 'selected' : ''}>Newest first</option>
                <option value="oldest" ${sortOrder === 'oldest' ? 'selected' : ''}>Oldest first</option>
              </select>
            </div>
          </div>

          ${
            visibleItems.length
              ? `<div class="mr-timeline">
                  ${visibleItems
                    .map(
                      (item, idx) => `
                    <div class="mr-tl-item">
                      <span class="mr-tl-node ${idx > 0 ? 'mr-tl-node--amber' : ''}" aria-hidden="true"></span>
                      <div class="mr-tl-date">${escapeHtml(item.date)}</div>
                      <div class="mr-tl-card" data-mr-open="${escapeHtml(item.kind)}:${escapeHtml(item.id)}">
                        <div class="mr-tl-card__left">
                          <div class="mr-thumb">
                            ${
                              item.thumbUrl
                                ? `<img src="${escapeHtml(item.thumbUrl)}" alt="${escapeHtml(item.name)}">`
                                : icon(item.kind === 'medicine' ? 'rx' : item.kind === 'wound' ? 'heart' : 'documents', 'nav-link__icon')
                            }
                          </div>
                          <div style="min-inline-size:0;">
                            <div style="font-weight:700;font-size:var(--text-sm);color:var(--color-navy-900);">${escapeHtml(item.name)}</div>
                            <div class="card-subtitle" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                              ${escapeHtml(item.description)}${item.time ? ` • Added at ${escapeHtml(item.time)}` : ''}
                            </div>
                          </div>
                        </div>
                        <div style="display:flex;align-items:center;gap:var(--space-2);flex-shrink:0;">
                          <span class="mr-cat-pill ${pillClass(item.folder)}">${escapeHtml(item.categoryLabel)}</span>
                          <span style="color:var(--color-text-secondary);display:inline-flex;" aria-hidden="true">${icon('chevronRight', 'ui-ico', 16)}</span>
                        </div>
                      </div>
                    </div>`
                    )
                    .join('')}
                </div>`
              : `<div class="empty-state">
                  ${icon('documents', 'nav-link__icon')}
                  <h3 class="card-title">No records in this view</h3>
                  <p class="card-subtitle">Use Capture Health Record or Upload Health Record above to add files, reports, medicines, or wound photos.</p>
                </div>`
          }

          ${
            filtered.length > visibleLimit
              ? `<div style="margin-block-start:var(--space-4);text-align:center;">
                  <button type="button" class="btn btn--secondary btn--sm" id="mr-load-more">Load More (${filtered.length - visibleLimit} remaining)</button>
                </div>`
              : ''
          }
        </section>
      </div>

      ${renderHealthTrendsCardShell(state)}
    </div>
  `;
}

function openCaptureOrUploadModal(store, mode = 'upload') {
  const isCapture = mode === 'capture';
  openModal({
    title: isCapture ? 'Capture Health Record' : 'Upload Health Record',
    bodyHtml: `
      <form id="mr-upload-form" style="display:grid;gap:var(--space-3);">
        <div>
          <label class="field__label" for="mr-rec-type">Record Type *</label>
          <select id="mr-rec-type" class="field__select">
            <option value="Auto-Detect" selected>Auto-Detect (Recommended — sorts automatically)</option>
            <option value="Prescription">Prescription</option>
            <option value="Lab Report">Lab Report</option>
            <option value="Medicine Photo">Medicine Photo</option>
            <option value="Wound Progress">Wound Progress</option>
            <option value="Medical History">Medical History</option>
            <option value="Medical Document">Medical Document</option>
            <option value="Other">Other</option>
            ${(store.getState().recordFolders || []).map((cf) => `<option value="${escapeHtml(cf.name)}">${escapeHtml(cf.name)}</option>`).join('')}
          </select>
        </div>
        <div>
          <label class="field__label" for="mr-rec-file">${isCapture ? 'Camera / Photo Capture *' : 'Select File (Image or PDF up to 15 MB) *'}</label>
          <input id="mr-rec-file" type="file" ${isCapture ? 'accept="image/*" capture="environment"' : 'accept=".pdf,.png,.jpg,.jpeg,.webp"'} class="field__input" required>
        </div>
        <div id="mr-upload-status" class="card-subtitle"></div>
        <button type="submit" class="btn btn--primary">${isCapture ? 'Capture & Save Record' : 'Upload & Process Record'}</button>
      </form>
    `
  });

  document.getElementById('mr-upload-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const recType = document.getElementById('mr-rec-type').value;
    const file = document.getElementById('mr-rec-file')?.files?.[0];
    const statusEl = document.getElementById('mr-upload-status');
    if (!file) return;

    if (file.size > MAX_BYTES) {
      if (statusEl) statusEl.textContent = 'File exceeds 15 MB limit.';
      return;
    }
    const ext = `.${(file.name.split('.').pop() || '').toLowerCase()}`;
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      if (statusEl) statusEl.textContent = 'Unsupported file type. Use PDF, PNG, JPG, or WEBP.';
      return;
    }

    // Duplicate prevention check
    const dup = (store.getState().documents || []).find((d) => d.name === file.name && Number(d.sizeBytes) === Number(file.size));
    if (dup) {
      if (statusEl) statusEl.textContent = `A file named "${file.name}" (${formatBytes(file.size)}) is already uploaded.`;
      return;
    }

    if (recType === 'Wound Progress') {
      closeModal();
      openStartWoundModal(store);
      return;
    }

    if (statusEl) statusEl.textContent = 'Uploading, running OCR, and sorting into the right section...';
    try {
      const res = await apiClient.uploadDocument(file, recType);
      const uploaded = res?.document;
      if (uploaded) store.setLocalPreviewUrl(uploaded.id, file);
      await store.refreshFromBackend();
      closeModal();
      const finalCat = uploaded?.detected_category || uploaded?.category || recType;
      const itemCount = Number(uploaded?.extracted_items_count || 0);
      if (finalCat === 'Wound Progress') {
        showToast('Sorted into Wound Progress — tracking record created!');
      } else if (finalCat === 'Prescription') {
        showToast(itemCount ? `Sorted into Prescriptions (${itemCount} medicine(s) ready for review).` : 'Sorted into Prescriptions & sent to Prescription Scanner.');
      } else if (finalCat === 'Lab Report') {
        showToast(itemCount ? `Sorted into Lab Reports (${itemCount} parameter(s) extracted).` : 'Sorted into Lab Reports.');
      } else {
        showToast(`Sorted into ${finalCat} and processed.`);
      }
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message || 'Upload failed.';
    }
  });
}

function openMedicineAnalysisModal(store, docId = '') {
  openModal({
    title: 'Medicine Analysis',
    bodyHtml: `
      <p class="card-subtitle" style="margin-block-end:var(--space-3);">
        Upload or photograph a medicine package, or enter the medicine name to view plain-language reference information.
      </p>
      <form id="mr-med-analyze-form" style="display:grid;gap:var(--space-3);margin-block-end:var(--space-4);">
        <input id="ma-file" type="file" accept="image/*" capture="environment" class="field__input">
        <input id="ma-name" class="field__input" placeholder="Or enter medicine name (e.g. Paracetamol, Ferrous Ascorbate, Salbutamol)">
        <button type="submit" class="btn btn--primary btn--sm">Analyze Medicine</button>
      </form>
      <div id="ma-result"></div>
    `
  });

  async function runAnalyze({ useDocId = '' } = {}) {
    const out = document.getElementById('ma-result');
    if (out) out.innerHTML = '<p class="card-subtitle">Analyzing via OCR &amp; medicine catalog...</p>';
    const fd = new FormData();
    const file = document.getElementById('ma-file')?.files?.[0];
    if (file) fd.append('file', file);
    if (useDocId && !file) fd.append('document_id', useDocId);
    fd.append('query_name', document.getElementById('ma-name')?.value.trim() || '');

    try {
      const res = await apiClient.analyzeMedicinePackage(fd);
      const m = res.medicine;
      if (!m) {
        out.innerHTML = `
          <div class="surface-card surface-card--amber" style="padding:var(--space-3);font-size:var(--text-sm);">
            ${res.photo_url ? `<img src="${escapeHtml(res.photo_url)}" alt="Medicine photo" style="max-height:140px;border-radius:8px;object-fit:contain;margin-bottom:8px;">` : ''}
            <strong>Uncertain Identification</strong>
            <p class="card-subtitle" style="margin-top:4px;">${escapeHtml(res.safety_note)}</p>
            ${res.extracted_text ? `<p class="card-subtitle">OCR text: ${escapeHtml(res.extracted_text)}</p>` : ''}
          </div>
        `;
        return;
      }
      out.innerHTML = `
        <div class="surface-card surface-card--subtle" style="padding:var(--space-4);display:grid;gap:8px;font-size:var(--text-sm);">
          ${res.photo_url ? `<img src="${escapeHtml(res.photo_url)}" alt="Medicine photo" style="max-height:140px;border-radius:8px;object-fit:contain;">` : ''}
          <div><strong>${escapeHtml(m.generic_name)}</strong> (${escapeHtml(m.drug_class)}) • <span class="badge badge--evidence">${escapeHtml(res.confidence)}</span></div>
          <div><strong>Brands:</strong> ${escapeHtml((m.brand_names || []).join(', ') || '—')}</div>
          <div><strong>Strengths / Forms:</strong> ${escapeHtml((m.strengths || []).join(', '))} • ${escapeHtml((m.formulations || []).join(', '))}</div>
          <div><strong>Expiry Date:</strong> ${escapeHtml(res.expiry_date)}</div>
          <div><strong>General Usage:</strong> ${escapeHtml(m.plain_summary)}</div>
          <div><strong>Common Side Effects:</strong> ${escapeHtml((m.side_effects || []).join(', '))}</div>
          <div><strong>Important Precautions:</strong> ${escapeHtml((m.warnings || []).join('; '))}</div>
          <div class="card-subtitle">Source: ${escapeHtml(m.source_reference)} • ${escapeHtml(res.safety_note)}</div>
          <button type="button" class="btn btn--primary btn--sm" id="ma-set-rem-btn">Set Medicine Reminder (Confirm Dose)</button>
        </div>
      `;
      document.getElementById('ma-set-rem-btn')?.addEventListener('click', () => {
        closeModal();
        openSetReminderModal(store, m.generic_name);
      });
    } catch (err) {
      if (out) out.innerHTML = `<p class="card-subtitle" style="color:var(--color-critical);">${escapeHtml(err.message || 'Analysis failed.')}</p>`;
    }
  }

  document.getElementById('mr-med-analyze-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    await runAnalyze();
  });

  if (docId) {
    void runAnalyze({ useDocId: docId });
  }
}

function openSetReminderModal(store, defaultMedName = '') {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Kolkata';
  openModal({
    title: 'Set Medicine Reminder (Confirm Prescription Details)',
    bodyHtml: `
      <p class="card-subtitle" style="margin-block-end:var(--space-3);">
        Confirm your prescribed details before scheduling. Reminders appear in My Profile Today's Schedule.
      </p>
      <form id="mr-rem-form" style="display:grid;gap:var(--space-3);">
        <input id="rem-med" class="field__input" required value="${escapeHtml(defaultMedName)}" placeholder="Medicine name *">
        <div class="grid-2">
          <input id="rem-dose" class="field__input" required value="1 tablet" placeholder="Prescribed dose *">
          <input id="rem-time" type="time" class="field__input" required value="08:00">
        </div>
        <div class="grid-2">
          <input id="rem-start" type="date" class="field__input" required value="${new Date().toISOString().slice(0, 10)}">
          <input id="rem-end" type="date" class="field__input" placeholder="End date (optional)">
        </div>
        <input id="rem-inst" class="field__input" placeholder="Instructions (e.g. Take after food)">
        <button type="submit" class="btn btn--primary">Confirm &amp; Save Reminder</button>
      </form>
    `
  });

  document.getElementById('mr-rem-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    try {
      await apiClient.createMedicineSchedule({
        medicine_name: document.getElementById('rem-med').value.trim(),
        prescribed_dose: document.getElementById('rem-dose').value.trim(),
        dosage_unit: '',
        reminder_times: [document.getElementById('rem-time').value || '08:00'],
        start_date: document.getElementById('rem-start').value,
        end_date: document.getElementById('rem-end').value,
        instructions: document.getElementById('rem-inst').value.trim(),
        timezone: tz
      });
      closeModal();
      await store.refreshFromBackend();
      showToast('Medicine reminder scheduled and synced to My Profile.');
    } catch (err) {
      showToast(err.message || 'Unable to save reminder.');
    }
  });
}

function openRecordDetailModal(store, item) {
  if (item.kind === 'wound') {
    openWoundDetailModal(store, item.raw);
    return;
  }
  if (item.kind === 'medicine') {
    const rx = item.raw;
    openModal({
      title: rx.medication,
      bodyHtml: `
        <div style="display:grid;gap:8px;font-size:var(--text-sm);">
          <div><strong>Dosage:</strong> ${escapeHtml(rx.dosage || '—')} • <strong>Frequency:</strong> ${escapeHtml(rx.frequency || '—')}</div>
          <div><strong>Instructions:</strong> ${escapeHtml(rx.instruction || '—')}</div>
          <div>${renderProvenanceBadge(rx.provenance || 'extracted')}</div>
          <div style="display:flex;gap:8px;margin-top:8px;">
            <button type="button" class="btn btn--primary btn--sm" id="det-set-rem">Set Medicine Reminder</button>
            <a href="#/prescriptions" class="btn btn--secondary btn--sm" id="det-open-rx">Open Full Medicines View</a>
          </div>
        </div>
      `
    });
    document.getElementById('det-set-rem')?.addEventListener('click', () => {
      closeModal();
      openSetReminderModal(store, rx.medication);
    });
    document.getElementById('det-open-rx')?.addEventListener('click', () => closeModal());
    return;
  }

  if (item.kind === 'history') {
    openModal({
      title: item.name,
      bodyHtml: `
        <div style="display:grid;gap:8px;font-size:var(--text-sm);">
          <div><strong>Date:</strong> ${escapeHtml(item.date)} • <strong>Status:</strong> ${escapeHtml(item.status)}</div>
          <div>${escapeHtml(item.description)}</div>
          <a href="#/symptoms" class="btn btn--secondary btn--sm" id="det-open-sym">Open Symptom History</a>
        </div>
      `
    });
    document.getElementById('det-open-sym')?.addEventListener('click', () => closeModal());
    return;
  }

  const doc = item.raw;
  openModal({
    title: doc.name,
    bodyHtml: `
      <div style="display:grid;gap:var(--space-3);font-size:var(--text-sm);">
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <strong style="font-size:var(--text-xs);color:var(--color-text-secondary);">${escapeHtml(doc.category)}</strong>
          ${renderProvenanceBadge(doc.provenance)}
          <time class="card-subtitle num-tabular">Uploaded: ${escapeHtml(doc.uploadedAt)}</time>
        </div>

        <form id="mr-edit-doc-form" style="display:grid;gap:var(--space-2);">
          <label class="field__label">Record Name</label>
          <input id="ed-doc-name" class="field__input" value="${escapeHtml(doc.name)}">
          <label class="field__label">Category / Folder</label>
          <select id="ed-doc-cat" class="field__select">
            ${['Medical Document', 'Lab Report', 'Prescription', 'Medicine Photo', 'Wound Progress', 'Medical History', 'Other', ...(store.getState().recordFolders || []).map((cf) => cf.name)].map((c) => `<option value="${escapeHtml(c)}" ${doc.category === c ? 'selected' : ''}>${escapeHtml(c)}</option>`).join('')}
          </select>
          <label class="field__label">Extracted Summary (Correct if inaccurate)</label>
          <textarea id="ed-doc-sum" class="field__textarea" rows="4">${escapeHtml(doc.summary || '')}</textarea>
          <div style="display:flex;gap:var(--space-2);flex-wrap:wrap;margin-top:4px;">
            <button type="submit" class="btn btn--primary btn--sm">Save Corrections</button>
            <button type="button" class="btn btn--secondary btn--sm" id="ed-doc-resort">Re-Scan &amp; Auto-Sort</button>
            ${String(doc.category || '').toLowerCase().includes('prescription') ? `<a href="#/prescription-scanner" class="btn btn--secondary btn--sm" id="ed-doc-open-rx">Open Prescription Scanner</a>` : ''}
            ${String(doc.category || '').toLowerCase().includes('lab') ? `<a href="#/lab-reports" class="btn btn--secondary btn--sm" id="ed-doc-open-lab">Open Lab Reports</a>` : ''}
            ${String(doc.category || '').toLowerCase().includes('medicine') ? `<button type="button" class="btn btn--secondary btn--sm" id="ed-doc-analyze-med">Analyze Medicine</button>` : ''}
            ${String(doc.category || '').toLowerCase().includes('history') ? `<a href="#/symptoms" class="btn btn--secondary btn--sm" id="ed-doc-open-hist">Open Symptoms &amp; History</a>` : ''}
            <a href="/api/documents/${encodeURIComponent(doc.id)}/file" target="_blank" class="btn btn--secondary btn--sm">Open Original File</a>
            <button type="button" class="btn btn--danger btn--sm" id="ed-doc-del">Delete Record</button>
          </div>
        </form>
        ${doc.extracted_text ? `
          <details style="margin-top:4px;">
            <summary style="cursor:pointer;font-size:var(--text-xs);font-weight:600;color:var(--color-text-secondary);">View extracted OCR text</summary>
            <pre style="margin-top:6px;padding:10px;border-radius:8px;background:var(--color-bg-subtle);border:1px solid var(--color-border-subtle);font-size:12px;white-space:pre-wrap;max-height:220px;overflow:auto;">${escapeHtml(doc.extracted_text)}</pre>
          </details>
        ` : ''}
      </div>
    `
  });

  document.getElementById('ed-doc-open-rx')?.addEventListener('click', () => closeModal());
  document.getElementById('ed-doc-open-lab')?.addEventListener('click', () => closeModal());
  document.getElementById('ed-doc-open-hist')?.addEventListener('click', () => closeModal());
  document.getElementById('ed-doc-analyze-med')?.addEventListener('click', () => {
    closeModal();
    openMedicineAnalysisModal(store, doc.id);
  });
  document.getElementById('ed-doc-resort')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = 'Scanning...';
    try {
      const r = await apiClient.retryDocument(doc.id);
      closeModal();
      await store.refreshFromBackend();
      const sortedCat = r?.document?.category || 'Medical Document';
      showToast(sortedCat === 'Wound Progress' ? 'Moved into Wound Progress — tracking record created!' : `Re-scanned & sorted into ${sortedCat}.`);
    } catch (err) {
      btn.disabled = false;
      btn.textContent = 'Re-Scan & Auto-Sort';
      showToast(err.message || 'Unable to re-scan.');
    }
  });

  document.getElementById('mr-edit-doc-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const chosenCat = document.getElementById('ed-doc-cat').value;
    try {
      const res = await apiClient.patchDocumentMeta(doc.id, {
        file_name: document.getElementById('ed-doc-name').value.trim(),
        category: chosenCat,
        summary: document.getElementById('ed-doc-sum').value.trim()
      });
      closeModal();
      await store.refreshFromBackend();
      if (res?.routed_to === 'wound_progress') {
        showToast('Moved into Wound Progress — tracking record created!');
      } else if (chosenCat !== doc.category && (chosenCat === 'Prescription' || chosenCat === 'Lab Report')) {
        showToast(`Moved to ${chosenCat} — use Re-Scan & Auto-Sort to extract items.`);
      } else {
        showToast('Record details updated.');
      }
    } catch (err) {
      showToast(err.message || 'Unable to update record.');
    }
  });

  document.getElementById('ed-doc-del')?.addEventListener('click', async () => {
    if (!window.confirm(`Delete "${doc.name}"? This cannot be undone.`)) return;
    try {
      await apiClient.deleteDocument(doc.id);
      store.removeDocument(doc.id);
      closeModal();
      await store.refreshFromBackend();
      showToast('Record deleted.');
    } catch (err) {
      showToast(err.message || 'Unable to delete record.');
    }
  });
}

export function bindMedicalDocumentsPage(root, store) {
  // 8 Shortcuts
  root.querySelector('#mr-btn-capture')?.addEventListener('click', () => openCaptureOrUploadModal(store, 'capture'));
  root.querySelector('#mr-btn-upload')?.addEventListener('click', () => openCaptureOrUploadModal(store, 'upload'));
  root.querySelector('#mr-btn-med-analysis')?.addEventListener('click', () => openMedicineAnalysisModal(store));
  root.querySelector('#mr-btn-report-summary')?.addEventListener('click', () => {
    window.location.hash = '#/lab-reports';
  });
  root.querySelector('#mr-btn-health-insights')?.addEventListener('click', () => {
    window.location.hash = '#/assistant';
  });
  root.querySelector('#mr-btn-set-reminder')?.addEventListener('click', () => openSetReminderModal(store));

  root.querySelector('#mr-btn-organize')?.addEventListener('click', () => {
    openModal({
      title: 'Organize Records & Create Folder',
      bodyHtml: `
        <form id="mr-new-folder-form" style="display:grid;gap:var(--space-3);">
          <label class="field__label" for="mr-folder-name">Create Custom Folder</label>
          <input id="mr-folder-name" class="field__input" required placeholder="e.g. Cardiology 2026">
          <button type="submit" class="btn btn--primary btn--sm">Create Folder</button>
        </form>
        <p class="card-subtitle" style="margin-top:var(--space-3);">Tip: Click any record in the timeline to move its category, rename it, correct extracted text, or delete it.</p>
      `
    });
    document.getElementById('mr-new-folder-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const name = document.getElementById('mr-folder-name')?.value.trim() || '';
      if (!name) return;
      try {
        await apiClient.createFolder(name);
        closeModal();
        await store.refreshFromBackend();
        showToast('Folder created.');
      } catch (err) {
        showToast(err.message || 'Unable to create folder.');
      }
    });
  });

  root.querySelector('#mr-btn-progress')?.addEventListener('click', () => {
    const wounds = store.getState().wounds || [];
    if (wounds.length) {
      openWoundDetailModal(store, wounds[0]);
    } else {
      openStartWoundModal(store);
    }
  });

  root.querySelector('#mr-start-wound-btn')?.addEventListener('click', () => openStartWoundModal(store));

  // Folders (built-in + custom)
  root.querySelectorAll('[data-mr-folder]').forEach((btn) => {
    btn.addEventListener('click', () => {
      selectedFolder = btn.getAttribute('data-mr-folder');
      filterCategory = 'all';
      visibleLimit = 10;
      store.notify();
    });
  });

  root.querySelectorAll('[data-mr-del-folder]').forEach((btn) => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const fid = btn.getAttribute('data-mr-del-folder');
      const fname = btn.getAttribute('data-mr-del-folder-name') || 'folder';
      if (!window.confirm(`Delete custom folder "${fname}"? Any records inside will be kept under Medical Documents.`)) return;
      try {
        await apiClient.deleteFolder(fid);
        if (String(selectedFolder).toLowerCase() === `custom:${fname}`.toLowerCase()) selectedFolder = 'all';
        if (String(filterCategory).toLowerCase() === `custom:${fname}`.toLowerCase()) filterCategory = 'all';
        await store.refreshFromBackend();
        showToast(`Deleted folder "${fname}".`);
      } catch (err) {
        showToast(err.message || 'Unable to delete folder.');
      }
    });
  });

  // Timeline filters
  root.querySelector('#mr-search-input')?.addEventListener('input', (e) => {
    searchQuery = e.target.value;
    store.notify();
  });
  root.querySelector('#mr-cat-filter')?.addEventListener('change', (e) => {
    filterCategory = e.target.value;
    selectedFolder = 'all';
    store.notify();
  });
  root.querySelector('#mr-date-filter')?.addEventListener('change', (e) => {
    filterDate = e.target.value;
    store.notify();
  });
  root.querySelector('#mr-sort-select')?.addEventListener('change', (e) => {
    sortOrder = e.target.value;
    store.notify();
  });
  root.querySelector('#mr-load-more')?.addEventListener('click', () => {
    visibleLimit += 10;
    store.notify();
  });

  // Open detail modal on timeline click
  const allItems = buildUnifiedRecords(store.getState());
  root.querySelectorAll('[data-mr-open]').forEach((card) => {
    card.addEventListener('click', () => {
      const [kind, id] = card.getAttribute('data-mr-open').split(':');
      const item = allItems.find((x) => x.kind === kind && x.id === id);
      if (item) openRecordDetailModal(store, item);
    });
  });

  // Keep PrescriptionScannerModal import referenced for OCR scanner deep-link
  void PrescriptionScannerModal;

  bindHealthTrendsCard(root, store);
}
