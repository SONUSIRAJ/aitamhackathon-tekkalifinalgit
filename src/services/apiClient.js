/**
 * Inochi Frontend API Client
 * Connects to unified Python FastAPI (/api/*) with session Bearer or demo role header.
 */

class ApiClient {
  constructor() {
    this.token = null;
    this.role = 'patient';
    this.patientId = null;
    this.available = false;
  }

  getToken() {
    return this.token;
  }

  getPatientId() {
    return this.patientId;
  }

  setSession({ token, role, patientId }) {
    if (token !== undefined) this.token = token;
    if (role !== undefined) this.role = role;
    if (patientId !== undefined) this.patientId = patientId;
  }

  headers(extra = {}) {
    const h = { ...extra };
    if (this.token) {
      h.Authorization = `Bearer ${this.token}`;
    }
    return h;
  }

  withPatientId(path, explicitPatientId = null) {
    const pid = explicitPatientId || this.patientId;
    if (!pid) return path;
    const sep = path.includes('?') ? '&' : '?';
    return `${path}${sep}patient_id=${encodeURIComponent(pid)}`;
  }

  async checkHealth() {
    try {
      const res = await fetch('/api/health', { method: 'GET' });
      if (!res.ok) {
        this.available = false;
        return null;
      }
      const data = await res.json();
      this.available = data?.status === 'ok';
      return data;
    } catch {
      this.available = false;
      return null;
    }
  }

  async request(path, options = {}) {
    const res = await fetch(`/api${path}`, {
      ...options,
      headers: this.headers(options.headers || {})
    });
    const isJson = res.headers.get('content-type')?.includes('application/json');
    const body = isJson ? await res.json() : await res.blob();
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      if (isJson) {
        const raw = body?.detail;
        if (Array.isArray(raw)) {
          detail = raw
            .map((e) => {
              const field = Array.isArray(e?.loc) ? e.loc[e.loc.length - 1] : '';
              return field ? `${field}: ${e.msg}` : (e?.msg || 'Invalid value');
            })
            .join('; ');
        } else if (typeof raw === 'string' && raw.trim()) {
          detail = raw;
        } else if (raw) {
          detail = JSON.stringify(raw);
        }
      }
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    return body;
  }

  register(payload) {
    return this.request('/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  login(payload) {
    return this.request('/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  getMe() {
    return this.request('/auth/me');
  }

  logout() {
    return this.request('/auth/logout', { method: 'POST' });
  }

  fetchWorkspace(patientId = null) {
    return this.request(this.withPatientId('/workspace', patientId));
  }

  fetchFullProfile(patientId = null) {
    return this.request(this.withPatientId('/profile/full', patientId));
  }

  profileAction(path, method = 'POST', payload = null) {
    const opts = { method };
    if (payload !== null) {
      opts.headers = { 'Content-Type': 'application/json' };
      opts.body = JSON.stringify(payload);
    }
    return this.request(this.withPatientId(`/profile${path}`), opts);
  }

  exportProfile() {
    return this.request(this.withPatientId('/profile/export'));
  }

  uploadDocument(file, category, patientId = null) {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('category', category);
    const pid = patientId || this.patientId;
    if (pid) fd.append('patient_id', pid);
    return this.request('/documents/upload', { method: 'POST', body: fd });
  }

  retryDocument(docId) {
    return this.request(this.withPatientId(`/documents/${encodeURIComponent(docId)}/retry`), { method: 'POST' });
  }

  deleteDocument(docId) {
    return this.request(this.withPatientId(`/documents/${encodeURIComponent(docId)}`), { method: 'DELETE' });
  }

  addSymptom(payload) {
    return this.request(this.withPatientId('/symptoms'), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  startSymptomInterview(message, language = 'en', patientId = null) {
    return this.request('/clinical/symptoms/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, language, patient_id: patientId || this.patientId })
    });
  }

  answerSymptomInterview(sessionId, answer) {
    return this.request('/clinical/symptoms/answer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, answer })
    });
  }

  getSymptomInterviewSession(sessionId) {
    return this.request(`/clinical/symptoms/session/${encodeURIComponent(sessionId)}`);
  }

  assessDiseaseRisk(payload = {}) {
    return this.request('/clinical/risk/assess', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, patient_id: payload.patient_id || this.patientId })
    });
  }

  listRiskHistory(patientId = null) {
    return this.request(this.withPatientId('/clinical/risk/history', patientId));
  }

  getImageModelRegistry() {
    return this.request('/clinical/images/registry');
  }

  inspectMedicalImage(file, modality, patientId = null) {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('modality', modality);
    const pid = patientId || this.patientId;
    if (pid) fd.append('patient_id', pid);
    return this.request('/clinical/images/inspect', { method: 'POST', body: fd });
  }

  listImageAssessments(patientId = null) {
    return this.request(this.withPatientId('/clinical/images/history', patientId));
  }

  generateRecommendations(patientId = null) {
    return this.request(this.withPatientId('/clinical/recommendations/generate', patientId), { method: 'POST' });
  }

  listRecommendations(patientId = null) {
    return this.request(this.withPatientId('/clinical/recommendations', patientId));
  }

  updateRecommendationStatus(recId, status, patientId = null) {
    return this.request(`/clinical/recommendations/${encodeURIComponent(recId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ patient_id: patientId || this.patientId, status })
    });
  }

  checkMedicationSafety(payload) {
    return this.request('/clinical/medication-safety', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  getLabPanelSummary(patientId, includeRag = true) {
    return this.request(`/labs/panel-summary?patient_id=${encodeURIComponent(patientId)}&include_rag=${includeRag ? 'true' : 'false'}`);
  }

  searchFoods(query = '', category = '', region = '') {
    const params = new URLSearchParams();
    if (query) params.set('query', query);
    if (category) params.set('category', category);
    if (region) params.set('region', region);
    return this.request(`/nutrition/foods?${params.toString()}`);
  }

  calculateFoodNutrition(payload) {
    return this.request('/nutrition/calculate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  calculateRecipeNutrition(payload) {
    return this.request('/nutrition/recipe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  getFoodLog(patientId, logDate = '') {
    const params = new URLSearchParams({ patient_id: patientId });
    if (logDate) params.set('log_date', logDate);
    return this.request(`/nutrition/log?${params.toString()}`);
  }

  addFoodLog(payload) {
    return this.request('/nutrition/log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteFoodLog(entryId, patientId) {
    return this.request(`/nutrition/log/${encodeURIComponent(entryId)}?patient_id=${encodeURIComponent(patientId)}`, {
      method: 'DELETE'
    });
  }

  getRiskProgressSummary(patientId, range = '3M', startDate = '', endDate = '') {
    const params = new URLSearchParams({ patient_id: patientId, range });
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    return this.request(`/clinical/risk-progress?${params.toString()}`);
  }

  addPatientFollowUp(payload) {
    return this.request('/clinical/follow-ups', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  togglePatientFollowUp(followupId, payload) {
    return this.request(`/clinical/follow-ups/${encodeURIComponent(followupId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  getNutritionDashboard(patientId) {
    return this.request(`/nutrition/dashboard?patient_id=${encodeURIComponent(patientId)}`);
  }

  updateNutritionPreferences(payload) {
    return this.request('/nutrition/food-preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  regenerateMealPlan(payload) {
    return this.request('/nutrition/meal-plan/regenerate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  recognizeFoodImage(file, patientId) {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('patient_id', patientId);
    return this.request('/nutrition/food-recognition', {
      method: 'POST',
      body: fd
    });
  }

  addFoodDiaryEntry(payload) {
    return this.request('/nutrition/food-diary', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  updateFoodDiaryEntry(entryId, payload) {
    return this.request(`/nutrition/food-diary/${encodeURIComponent(entryId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteFoodDiaryEntry(entryId, patientId) {
    return this.request(`/nutrition/food-diary/${encodeURIComponent(entryId)}?patient_id=${encodeURIComponent(patientId)}`, {
      method: 'DELETE'
    });
  }

  getFoodDiaryHistory(patientId, days = 7) {
    return this.request(`/nutrition/food-diary/history?patient_id=${encodeURIComponent(patientId)}&days=${days}`);
  }

  askNutritionAi(payload) {
    return this.request('/nutrition/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  createPrescription(payload) {
    return this.request('/prescriptions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  updatePrescription(rxId, payload) {
    return this.request(`/prescriptions/${encodeURIComponent(rxId)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  reviewObservation(obsId, payload) {
    return this.request(`/clinical-review/observations/${encodeURIComponent(obsId)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  addFollowUp(text) {
    return this.request('/clinical-review/follow-ups', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) });
  }

  fetchRppgMeasurements(patientId = null) {
    return this.request(this.withPatientId('/rppg/measurements', patientId));
  }

  logRppg(payload) {
    return this.request(this.withPatientId('/rppg/measurements'), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  }

  downloadSummaryPdf() {
    return this.request('/reports/summary.pdf');
  }

  // Local Ollama AI Status, Streaming & Chat History
  getAiStatus() {
    return this.request('/ai/status');
  }

  getRagStatus() {
    return this.request('/rag/status');
  }

  cancelAiRequest(requestId) {
    return this.request(`/ai/cancel/${encodeURIComponent(requestId)}`, { method: 'POST' });
  }

  queryAssistant(message, language, conversationId = null, model = null) {
    const payload = { message, language, conversation_id: conversationId };
    if (model) payload.model = model;
    return this.request('/assistant/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  async streamAssistant(message, language, conversationId = null, handlers = {}, signal = null, model = null) {
    const headers = this.headers({ 'Content-Type': 'application/json' });
    const payload = { message, language, conversation_id: conversationId };
    if (model) payload.model = model;

    const resp = await fetch('/api/assistant/stream', {
      method: 'POST',
      headers,
      signal,
      body: JSON.stringify(payload)
    });

    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}));
      throw new Error(errBody.detail || `Streaming request failed (${resp.status})`);
    }
    if (!resp.body) throw new Error('ReadableStream not supported');

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split('\n\n');
      buffer = parts.pop() || '';
      for (const part of parts) {
        const line = part.split('\n').find((l) => l.startsWith('data: '));
        if (!line) continue;
        const evt = JSON.parse(line.slice(6));
        if (evt.type === 'meta') handlers.onMeta?.(evt);
        else if (evt.type === 'delta') handlers.onDelta?.(evt);
        else if (evt.type === 'done') handlers.onDone?.(evt);
        else if (evt.type === 'error') handlers.onError?.(evt);
      }
    }
  }

  createVoiceSession(patientId = null) {
    return this.request(this.withPatientId('/voice/session', patientId), { method: 'POST' });
  }

  transcribeVoice(audioBlob, language = 'auto') {
    const fd = new FormData();
    fd.append('file', audioBlob, 'recording.webm');
    fd.append('language', language);
    return this.request('/voice/transcribe', { method: 'POST', body: fd });
  }

  async synthesizeSpeech(text, language = 'en', speed = 1.0, signal = null) {
    const headers = this.headers({ 'Content-Type': 'application/json' });
    const resp = await fetch('/api/voice/tts', {
      method: 'POST',
      headers,
      signal,
      body: JSON.stringify({ text, language, speed })
    });
    if (!resp.ok) {
      let msg = `TTS failed (${resp.status})`;
      try {
        const err = await resp.json();
        if (err?.detail) msg = err.detail;
      } catch {}
      throw new Error(msg);
    }
    return resp.blob();
  }

  listMedicalKnowledgeSources() {
    return this.request('/rag/knowledge/sources');
  }

  uploadMedicalKnowledge(file, metadata = {}) {
    const fd = new FormData();
    fd.append('file', file);
    Object.entries(metadata).forEach(([k, v]) => {
      if (v !== undefined && v !== null) fd.append(k, String(v));
    });
    return this.request('/rag/knowledge/upload', { method: 'POST', body: fd });
  }

  approveMedicalKnowledge(sourceId) {
    return this.request(`/rag/knowledge/${encodeURIComponent(sourceId)}/approve`, { method: 'POST' });
  }

  rejectMedicalKnowledge(sourceId) {
    return this.request(`/rag/knowledge/${encodeURIComponent(sourceId)}/reject`, { method: 'POST' });
  }

  searchRag(query, patientId = null) {
    const payload = { query, limit: 5, include_knowledge: true };
    if (patientId) payload.patient_id = patientId;
    return this.request('/rag/search', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  askRag(query, { patientId = null, limit = 5, model = null } = {}) {
    const payload = { query, limit };
    if (patientId) payload.patient_id = patientId;
    if (model) payload.model = model;
    return this.request('/rag/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  listMemories() {
    return this.request(this.withPatientId('/memories'));
  }

  addMemory(category, memory) {
    return this.request(this.withPatientId('/memories'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ category, memory })
    });
  }

  updateMemory(id, memory) {
    return this.request(this.withPatientId(`/memories/${encodeURIComponent(id)}`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ memory })
    });
  }

  deleteMemory(id) {
    return this.request(this.withPatientId(`/memories/${encodeURIComponent(id)}`), { method: 'DELETE' });
  }

  listConversations() {
    return this.request(this.withPatientId('/conversations'));
  }

  createConversation(title = 'New Health Conversation') {
    return this.request(this.withPatientId(`/conversations?title=${encodeURIComponent(title)}`), { method: 'POST' });
  }

  getConversation(id) {
    return this.request(`/conversations/${encodeURIComponent(id)}`);
  }

  appendConversationMessage(conversationId, role, content, language = 'en', { actionOutcome = '', actionId = '' } = {}) {
    const qs = new URLSearchParams({ role, content, language });
    if (actionOutcome) qs.set('action_outcome', actionOutcome);
    if (actionId) qs.set('action_id', actionId);
    return this.request(`/conversations/${encodeURIComponent(conversationId)}/messages?${qs.toString()}`, {
      method: 'POST'
    });
  }

  deleteConversation(id) {
    return this.request(`/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' });
  }

  clearAllConversations() {
    return this.request(this.withPatientId('/conversations'), { method: 'DELETE' });
  }

  // Prescription Scanner API
  listPrescriptionScans(limit = 20) {
    return this.request(`/prescriptions/scans?limit=${limit}`);
  }

  getPrescriptionScan(scanId) {
    return this.request(`/prescriptions/scans/${encodeURIComponent(scanId)}`);
  }

  correctPrescriptionItem(scanId, itemId, payload) {
    return this.request(`/prescriptions/scans/${encodeURIComponent(scanId)}/items/${encodeURIComponent(itemId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  verifyPrescriptionItem(scanId, itemId, payload = {}) {
    return this.request(`/prescriptions/scans/${encodeURIComponent(scanId)}/items/${encodeURIComponent(itemId)}/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  savePrescriptionScan(scanId, confirmUncertain = false) {
    return this.request(`/prescriptions/scans/${encodeURIComponent(scanId)}/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm_uncertain: Boolean(confirmUncertain) })
    });
  }

  approvePrescriptionScan(scanId) {
    return this.request(`/prescriptions/scans/${encodeURIComponent(scanId)}/approve`, {
      method: 'POST'
    });
  }

  // ── Laboratory Intelligence (/api/labs/*) ───────────────────────────────

  scanLabReport(file, { patientId = null, documentId = null } = {}) {
    const fd = new FormData();
    fd.append('file', file);
    const params = new URLSearchParams();
    if (patientId) params.set('patient_id', patientId);
    if (documentId) params.set('document_id', documentId);
    const qs = params.toString() ? `?${params.toString()}` : '';
    return this.request(`/labs/scan${qs}`, { method: 'POST', body: fd });
  }

  listLabScans(limit = 20, offset = 0) {
    return this.request(`/labs/scans?limit=${limit}&offset=${offset}`);
  }

  getLabScan(scanId) {
    return this.request(`/labs/scans/${encodeURIComponent(scanId)}`);
  }

  listLabResults({ testName = null, reviewNeeded = null, limit = 50, offset = 0 } = {}) {
    const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (testName) params.set('test_name', testName);
    if (reviewNeeded !== null) params.set('review_needed', String(Boolean(reviewNeeded)));
    return this.request(`/labs/results?${params.toString()}`);
  }

  getLabResultHistory(testName, limit = 20) {
    return this.request(`/labs/results/history/${encodeURIComponent(testName)}?limit=${limit}`);
  }

  correctLabResult(resultId, payload) {
    return this.request(`/labs/results/${encodeURIComponent(resultId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  verifyLabResult(resultId, payload = {}) {
    return this.request(`/labs/results/${encodeURIComponent(resultId)}/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  approveLabScan(scanId, payload = { confirm_uncertain: false, clinician_note: '' }) {
    return this.request(`/labs/scans/${encodeURIComponent(scanId)}/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  // --- Smart Care: Glucose, Appointments, Medicine Reminders, SOS, QR ---
  getGlucose() {
    return this.request(this.withPatientId('/smart/glucose'));
  }

  addGlucose(payload) {
    return this.request(this.withPatientId('/smart/glucose'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  setGlucoseTarget(payload) {
    return this.request(this.withPatientId('/smart/glucose/target'), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteGlucose(readingId) {
    return this.request(this.withPatientId(`/smart/glucose/${encodeURIComponent(readingId)}`), { method: 'DELETE' });
  }

  listAppointments() {
    return this.request(this.withPatientId('/smart/appointments'));
  }

  createAppointment(payload) {
    return this.request(this.withPatientId('/smart/appointments'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  updateAppointment(aptId, payload) {
    return this.request(this.withPatientId(`/smart/appointments/${encodeURIComponent(aptId)}`), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteAppointment(aptId) {
    return this.request(this.withPatientId(`/smart/appointments/${encodeURIComponent(aptId)}`), { method: 'DELETE' });
  }

  getMedicineReminders() {
    return this.request(this.withPatientId('/smart/medicine-reminders'));
  }

  createMedicineSchedule(payload) {
    return this.request(this.withPatientId('/smart/medicine-reminders/schedules'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteMedicineSchedule(scheduleId) {
    return this.request(this.withPatientId(`/smart/medicine-reminders/schedules/${encodeURIComponent(scheduleId)}`), { method: 'DELETE' });
  }

  takeDose(doseId) {
    return this.request(this.withPatientId(`/smart/medicine-reminders/doses/${encodeURIComponent(doseId)}/take`), { method: 'POST' });
  }

  snoozeDose(doseId, minutes) {
    return this.request(this.withPatientId(`/smart/medicine-reminders/doses/${encodeURIComponent(doseId)}/snooze`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ minutes })
    });
  }

  skipDose(doseId) {
    return this.request(this.withPatientId(`/smart/medicine-reminders/doses/${encodeURIComponent(doseId)}/skip`), { method: 'POST' });
  }

  verifyEmergencyContact(contactId) {
    return this.request(this.withPatientId(`/smart/emergency-contacts/${encodeURIComponent(contactId)}/verify`), { method: 'POST' });
  }

  triggerSos(payload) {
    return this.request(this.withPatientId('/smart/sos/trigger'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  getSosHistory() {
    return this.request(this.withPatientId('/smart/sos/history'));
  }

  listQrTokens() {
    return this.request(this.withPatientId('/smart/qr/tokens'));
  }

  createQrToken(payload) {
    return this.request(this.withPatientId('/smart/qr/tokens'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  revokeQrToken(tokenId) {
    return this.request(this.withPatientId(`/smart/qr/tokens/${encodeURIComponent(tokenId)}/revoke`), { method: 'POST' });
  }

  resolveQrToken(token) {
    return this.request(`/smart/qr/resolve?token=${encodeURIComponent(token)}`);
  }

  uploadProfilePhoto(file) {
    const fd = new FormData();
    fd.append('file', file);
    return this.request(this.withPatientId('/smart/profile/photo'), { method: 'POST', body: fd });
  }

  createDemoQr(mode, expires_minutes = 30) {
    return this.request(this.withPatientId('/smart/qr/demo'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode, expires_minutes })
    });
  }

  // --- Medical Records Hub: Wounds, Folders, Metadata Patch, Medicine Analysis ---
  listWounds() {
    return this.request(this.withPatientId('/records/wounds'));
  }

  createWound(formData) {
    if (this.patientId && !formData.has('patient_id')) formData.append('patient_id', this.patientId);
    return this.request('/records/wounds', { method: 'POST', body: formData });
  }

  addWoundEntry(woundId, formData) {
    if (this.patientId && !formData.has('patient_id')) formData.append('patient_id', this.patientId);
    return this.request(`/records/wounds/${encodeURIComponent(woundId)}/entries`, { method: 'POST', body: formData });
  }

  deleteWound(woundId) {
    return this.request(this.withPatientId(`/records/wounds/${encodeURIComponent(woundId)}`), { method: 'DELETE' });
  }

  listFolders() {
    return this.request(this.withPatientId('/records/folders'));
  }

  createFolder(name) {
    return this.request(this.withPatientId('/records/folders'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name })
    });
  }

  deleteFolder(folderId) {
    return this.request(this.withPatientId(`/records/folders/${encodeURIComponent(folderId)}`), {
      method: 'DELETE'
    });
  }

  patchDocumentMeta(docId, payload) {
    return this.request(this.withPatientId(`/records/documents/${encodeURIComponent(docId)}`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  analyzeMedicinePackage(formData) {
    if (this.patientId && !formData.has('patient_id')) formData.append('patient_id', this.patientId);
    return this.request('/records/medicine-analyze', { method: 'POST', body: formData });
  }

  getAboutConfig() {
    return this.request('/records/about-config');
  }

  updateAboutConfig(payload) {
    return this.request('/records/about-config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  uploadAboutPhoto(targetKey, file) {
    const fd = new FormData();
    fd.append('target_key', targetKey);
    fd.append('file', file);
    return this.request('/records/about-photo', { method: 'POST', body: fd });
  }

  // --- Intelligent Health Assistant Actions, Summary, Attachments & Rename ---
  getPendingActions() {
    return this.request(this.withPatientId('/assistant/actions/pending'));
  }

  applyAssistantAction(actionId, overrideProposed = null) {
    return this.request(this.withPatientId(`/assistant/actions/${encodeURIComponent(actionId)}/apply`), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ override_proposed: overrideProposed })
    });
  }

  cancelAssistantAction(actionId) {
    return this.request(this.withPatientId(`/assistant/actions/${encodeURIComponent(actionId)}/cancel`), { method: 'POST' });
  }

  getAssistantSummary(period = 'weekly') {
    return this.request(this.withPatientId(`/assistant/summary?period=${encodeURIComponent(period)}`));
  }

  analyzeAssistantAttachment(file, recordType = 'Auto', conversationId = '') {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('record_type', recordType);
    if (this.patientId) fd.append('patient_id', this.patientId);
    if (conversationId) fd.append('conversation_id', conversationId);
    return this.request('/assistant/analyze-attachment', { method: 'POST', body: fd });
  }

  renameConversation(conversationId, title) {
    return this.request(`/conversations/${encodeURIComponent(conversationId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title })
    });
  }

  // --- Smartwatch Connectivity (SQLite-backed per patient_id) ---
  fetchSmartwatchState(patientId = null) {
    return this.request(this.withPatientId('/smartwatch/state', patientId));
  }

  saveSmartwatchSession(payload) {
    return this.request(this.withPatientId('/smartwatch/sessions'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  clearSmartwatchSessions() {
    return this.request(this.withPatientId('/smartwatch/sessions'), { method: 'DELETE' });
  }

  updateSmartwatchSettings(payload) {
    return this.request(this.withPatientId('/smartwatch/settings'), {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  updateSmartwatchMetrics(payload) {
    return this.request(this.withPatientId('/smartwatch/metrics'), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  createSmartwatchReminder(payload) {
    return this.request(this.withPatientId('/smartwatch/reminders'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  updateSmartwatchReminder(reminderId, payload) {
    return this.request(this.withPatientId(`/smartwatch/reminders/${encodeURIComponent(reminderId)}`), {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  deleteSmartwatchReminder(reminderId) {
    return this.request(this.withPatientId(`/smartwatch/reminders/${encodeURIComponent(reminderId)}`), {
      method: 'DELETE'
    });
  }

  logSmartwatchMedication(payload) {
    return this.request(this.withPatientId('/smartwatch/medication-logs'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  }

  clearSmartwatchMedicationLogs() {
    return this.request(this.withPatientId('/smartwatch/medication-logs'), { method: 'DELETE' });
  }
}

export const apiClient = new ApiClient();
