import { createEmptyState } from '../data/demoData.js';
import { apiClient } from './apiClient.js';
import { clearLegacySmartwatchStorage } from '../smartwatch/smartwatchStorage.js';

const SESSION_STORAGE_KEY = 'sub_rosa_session_v1';
const LEGACY_DEMO_KEY = 'sub_rosa_workspace_v3';
const PULSE_HISTORY_CLEANUP_KEY = 'sub_rosa_pulse_history_cleanup_v1';

class WorkspaceStore {
  constructor() {
    this.listeners = new Set();
    this.objectUrls = new Map();
    this.state = this.load();
    apiClient.setSession({
      token: this.state.authToken,
      role: this.state.role,
      patientId: this.state.patientId
    });
  }

  load() {
    try {
      localStorage.removeItem(LEGACY_DEMO_KEY);
      if (!localStorage.getItem(PULSE_HISTORY_CLEANUP_KEY)) {
        // One-time cleanup of any legacy cached Pulse History test entries
        for (const k of ['sub_rosa_pulse_history', 'sub_rosa_rppg_measurements', 'rppgMeasurements']) {
          localStorage.removeItem(k);
        }
        localStorage.setItem(PULSE_HISTORY_CLEANUP_KEY, '1');
      }
    } catch {
      // Ignore storage access errors
    }
    const defaults = createEmptyState();
    try {
      const raw = localStorage.getItem(SESSION_STORAGE_KEY);
      if (!raw) return defaults;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return defaults;
      return {
        ...defaults,
        authToken: parsed.authToken || null,
        authUser: parsed.authUser || null,
        patientId: parsed.patientId || null,
        role: parsed.role || 'patient',
        sidebarCollapsed: Boolean(parsed.sidebarCollapsed),
        compactDensity: Boolean(parsed.compactDensity),
        preferredLanguage: parsed.preferredLanguage || 'en',
        themeMode: parsed.themeMode || 'light',
        fontSize: parsed.fontSize || 'standard',
        reducedMotion: Boolean(parsed.reducedMotion),
        highContrast: Boolean(parsed.highContrast)
      };
    } catch {
      return defaults;
    }
  }

  persist() {
    try {
      const snapshot = {
        authToken: this.state.authToken,
        authUser: this.state.authUser,
        patientId: this.state.patientId,
        role: this.state.role,
        sidebarCollapsed: this.state.sidebarCollapsed,
        compactDensity: this.state.compactDensity,
        preferredLanguage: this.state.preferredLanguage,
        themeMode: this.state.themeMode,
        fontSize: this.state.fontSize,
        reducedMotion: this.state.reducedMotion,
        highContrast: this.state.highContrast
      };
      localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(snapshot));
    } catch {
      // Ignore storage quota errors
    }
  }

  _clearAuthFields() {
    const keep = {
      backendOnline: this.state.backendOnline,
      ragStatus: this.state.ragStatus,
      grokVoiceConfigured: this.state.grokVoiceConfigured,
      sidebarCollapsed: this.state.sidebarCollapsed,
      compactDensity: this.state.compactDensity,
      preferredLanguage: this.state.preferredLanguage,
      themeMode: this.state.themeMode,
      fontSize: this.state.fontSize,
      reducedMotion: this.state.reducedMotion,
      highContrast: this.state.highContrast
    };
    this.state = {
      ...createEmptyState(),
      ...keep,
      authChecking: false
    };
    apiClient.setSession({ token: null, role: 'patient', patientId: null });
    clearLegacySmartwatchStorage();
  }

  subscribe(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  notify() {
    this.persist();
    for (const fn of this.listeners) {
      fn(this.state);
    }
  }

  getState() {
    return this.state;
  }

  async initBackendSync() {
    const health = await apiClient.checkHealth();
    this.state.backendOnline = Boolean(health);
    this.state.ragStatus = health?.rag_status || 'not_configured';
    this.state.grokVoiceConfigured = Boolean(health?.grok_voice_configured);

    if (this.state.backendOnline && this.state.authToken) {
      try {
        const me = await apiClient.getMe();
        this.state.authUser = me.user;
        this.state.patientId = me.patient_id || me.user?.patient_id || null;
        this.state.role = me.user?.role || 'patient';
        this.state.patient = {
          ...this.state.patient,
          id: this.state.patientId || '',
          fullName: me.user?.full_name || '',
          email: me.user?.email || '',
          dateOfBirth: me.user?.date_of_birth || '',
          age: me.user?.age ?? null,
          sex: me.user?.sex_at_birth || ''
        };
        apiClient.setSession({
          token: this.state.authToken,
          role: this.state.role,
          patientId: this.state.patientId
        });
        this.state.authChecking = false;
        await this.refreshFromBackend();
        return;
      } catch {
        this._clearAuthFields();
        this.notify();
        return;
      }
    }

    if (!this.state.authToken) {
      this._clearAuthFields();
    } else {
      this.state.authChecking = false;
    }
    this.notify();
  }

  async refreshFromBackend() {
    if (!this.state.backendOnline || !this.state.authToken) return;
    if (this.state.role !== 'patient' && !this.state.patientId) {
      this.notify();
      return;
    }
    try {
      const [remote, fullProfile] = await Promise.all([
        apiClient.fetchWorkspace(this.state.patientId),
        apiClient.fetchFullProfile(this.state.patientId)
      ]);
      this.state.patient = remote.patient || this.state.patient;
      this.state.documents = remote.documents || [];
      this.state.symptomsAndHistory = remote.symptomsAndHistory || [];
      this.state.prescriptions = remote.prescriptions || [];
      this.state.riskObservations = remote.riskObservations || [];
      this.state.suggestedFollowUps = remote.suggestedFollowUps || [];
      this.state.rppgMeasurements = remote.rppgMeasurements || [];
      this.state.notifications = remote.notifications || [];
      this.state.reviewHistory = remote.reviewHistory || [];
      this.state.fullProfile = fullProfile;

      const [mems, convs, glucoseRes, aptRes, medRemRes, qrRes, sosRes, woundsRes, foldersRes, aboutRes, pendingRes] = await Promise.all([
        apiClient.listMemories().catch(() => ({ memories: [] })),
        apiClient.listConversations().catch(() => ({ conversations: [] })),
        apiClient.getGlucose().catch(() => ({ readings: [], target: null })),
        apiClient.listAppointments().catch(() => ({ appointments: [] })),
        apiClient.getMedicineReminders().catch(() => ({ schedules: [], doses: [] })),
        apiClient.listQrTokens().catch(() => ({ tokens: [], access_logs: [] })),
        apiClient.getSosHistory().catch(() => ({ events: [] })),
        apiClient.listWounds().catch(() => ({ wounds: [] })),
        apiClient.listFolders().catch(() => ({ folders: [] })),
        apiClient.getAboutConfig().catch(() => null),
        apiClient.getPendingActions().catch(() => ({ actions: [] }))
      ]);
      this.state.assistantMemories = mems.memories || [];
      this.state.conversations = convs.conversations || [];
      this.state.glucoseReadings = glucoseRes.readings || [];
      this.state.glucoseTarget = glucoseRes.target || null;
      this.state.smartAppointments = aptRes.appointments || fullProfile?.appointments || [];
      this.state.medicineSchedules = medRemRes.schedules || [];
      this.state.medicineDoses = medRemRes.doses || [];
      this.state.qrTokens = qrRes.tokens || [];
      this.state.qrAccessLogs = qrRes.access_logs || [];
      this.state.sosHistory = sosRes.events || [];
      this.state.wounds = woundsRes.wounds || [];
      this.state.recordFolders = foldersRes.folders || [];
      if (aboutRes) this.state.aboutConfig = aboutRes;
      this.state.pendingAssistantActions = pendingRes.actions || [];
      if (fullProfile?.identity) {
        this.state.patientId = fullProfile.patient_id || this.state.patientId;
        this.state.patient = {
          ...this.state.patient,
          id: fullProfile.patient_id || this.state.patient.id,
          fullName: fullProfile.identity.full_name || this.state.patient.fullName,
          dateOfBirth: fullProfile.identity.date_of_birth || this.state.patient.dateOfBirth,
          age: fullProfile.identity.age ?? this.state.patient.age,
          sex: fullProfile.identity.sex_at_birth || this.state.patient.sex,
          bloodGroup: fullProfile.identity.blood_group || ''
        };
      }
      const activeConvValid = this.state.activeConversationId && this.state.conversations.some((c) => c.id === this.state.activeConversationId);
      if (!activeConvValid) {
        this.state.activeConversationId = this.state.conversations[0]?.id || null;
      }
      if (this.state.activeConversationId) {
        const thread = await apiClient.getConversation(this.state.activeConversationId).catch(() => null);
        if (thread && Array.isArray(thread.messages)) {
          this.state.assistantMessages = thread.messages.map((m) => ({
            id: m.id,
            sender: m.role === 'user' ? 'user' : 'assistant',
            lang: m.language || 'en',
            text: m.content,
            citations: m.citations || [],
            provenance: m.provenance || 'ai_suggested',
            created_at: m.created_at || '',
            pending_action: m.pending_action || null,
            meta: m.meta || {}
          }));
        }
      } else {
        this.state.assistantMessages = [];
      }
    } catch (err) {
      if (err?.status === 401 || /session|token|authentication|401/i.test(err?.message || '')) {
        this._clearAuthFields();
        this.notify();
        return;
      }
      // Keep existing state on transient error
    }
    this.notify();
  }

  setFullProfile(fullProfile) {
    this.state.fullProfile = fullProfile;
    if (fullProfile?.identity) {
      this.state.patientId = fullProfile.patient_id || this.state.patientId;
      this.state.patient = {
        ...this.state.patient,
        id: fullProfile.patient_id || this.state.patient.id,
        fullName: fullProfile.identity.full_name,
        dateOfBirth: fullProfile.identity.date_of_birth || '',
        age: fullProfile.identity.age ?? this.state.patient.age,
        sex: fullProfile.identity.sex_at_birth || this.state.patient.sex,
        bloodGroup: fullProfile.identity.blood_group || '',
        phone: fullProfile.contact?.primary_phone || '',
        email: fullProfile.contact?.email || this.state.patient.email,
        preferredLanguage: fullProfile.identity.primary_language || this.state.patient.preferredLanguage
      };
    }
    this.notify();
  }

  setProfileTab(tab) {
    this.state.activeProfileTab = tab;
    this.notify();
  }

  async setAuthSession({ user, token, patientId = null }) {
    const resolvedPid = patientId || user?.patient_id || null;
    const keep = {
      backendOnline: this.state.backendOnline,
      ragStatus: this.state.ragStatus,
      grokVoiceConfigured: this.state.grokVoiceConfigured,
      sidebarCollapsed: this.state.sidebarCollapsed,
      compactDensity: this.state.compactDensity,
      preferredLanguage: this.state.preferredLanguage,
      themeMode: this.state.themeMode,
      fontSize: this.state.fontSize,
      reducedMotion: this.state.reducedMotion,
      highContrast: this.state.highContrast
    };
    this.state = {
      ...createEmptyState(),
      ...keep,
      authChecking: false,
      authUser: user,
      authToken: token,
      patientId: resolvedPid,
      role: user?.role || 'patient',
      patient: {
        ...createEmptyState().patient,
        id: resolvedPid || '',
        fullName: user?.full_name || '',
        email: user?.email || '',
        dateOfBirth: user?.date_of_birth || '',
        age: user?.age ?? null,
        sex: user?.sex_at_birth || ''
      }
    };
    apiClient.setSession({ token, role: this.state.role, patientId: resolvedPid });
    this.notify();
    if (this.state.backendOnline) {
      await this.refreshFromBackend();
    }
  }

  async logoutSession() {
    if (this.state.backendOnline && this.state.authToken) {
      await apiClient.logout().catch(() => null);
    }
    this._clearAuthFields();
    try {
      localStorage.removeItem(SESSION_STORAGE_KEY);
    } catch {
      // Ignore storage access errors
    }
    this.notify();
  }

  setRole(role) {
    this.state.role = role === 'clinician' ? 'clinician' : 'patient';
    this.state.activeConversationId = null;
    apiClient.setSession({ role: this.state.role });
    this.notify();
    if (this.state.backendOnline && this.state.authToken) this.refreshFromBackend();
  }

  toggleSidebarCollapse() {
    this.state.sidebarCollapsed = !this.state.sidebarCollapsed;
    this.notify();
  }

  setDensity(compact) {
    this.state.compactDensity = Boolean(compact);
    this.notify();
  }

  setLanguage(lang) {
    this.state.preferredLanguage = lang;
    this.notify();
  }

  setPreferences(patch = {}) {
    Object.assign(this.state, patch);
    this.notify();
  }

  setLocalPreviewUrl(docId, file) {
    if (this.objectUrls.has(docId)) {
      URL.revokeObjectURL(this.objectUrls.get(docId).url);
    }
    this.objectUrls.set(docId, {
      url: URL.createObjectURL(file),
      mime: file.type || ''
    });
  }

  getLocalPreview(docId) {
    return this.objectUrls.get(docId) || null;
  }

  toggleSelectedReviewDoc(docId) {
    const current = new Set(this.state.selectedReviewDocIds || []);
    if (current.has(docId)) current.delete(docId);
    else current.add(docId);
    this.state.selectedReviewDocIds = [...current];
    this.notify();
  }

  updatePatientProfile(updates) {
    this.state.patient = {
      ...this.state.patient,
      ...updates,
      lastUpdated: new Date().toISOString().slice(0, 10)
    };
    this.notify();
  }

  addDocument(doc) {
    this.state.documents = [doc, ...this.state.documents];
    this.state.notifications = [
      {
        id: `notif-${Date.now()}`,
        title: `Uploaded ${doc.name}`,
        body: doc.status === 'processed' ? 'Document stored and ready for review.' : 'Requires retry or manual visual review.',
        time: 'Just now',
        category: 'Document',
        read: false,
        targetRoute: 'documents'
      },
      ...this.state.notifications
    ];
    this.notify();
  }

  updateDocumentStatus(docId, patch) {
    this.state.documents = this.state.documents.map((d) => (d.id === docId ? { ...d, ...patch } : d));
    this.notify();
  }

  removeDocument(docId) {
    if (this.objectUrls.has(docId)) {
      URL.revokeObjectURL(this.objectUrls.get(docId).url);
      this.objectUrls.delete(docId);
    }
    this.state.documents = this.state.documents.filter((d) => d.id !== docId);
    this.notify();
  }

  addSymptomEntry(entry) {
    this.state.symptomsAndHistory = [entry, ...this.state.symptomsAndHistory];
    this.notify();
  }

  addPrescription(rx) {
    this.state.prescriptions = [rx, ...this.state.prescriptions];
    this.notify();
  }

  updatePrescription(rxId, patch) {
    this.state.prescriptions = this.state.prescriptions.map((r) => (r.id === rxId ? { ...r, ...patch } : r));
    this.notify();
  }

  updateObservationDecision(obsId, status, clinicianNote) {
    if (this.state.role !== 'clinician') return;
    this.state.riskObservations = this.state.riskObservations.map((obs) =>
      obs.id === obsId
        ? { ...obs, status, clinicianNote: clinicianNote ?? obs.clinicianNote, provenance: status === 'confirmed' ? 'clinician_confirmed' : obs.provenance }
        : obs
    );
    this.state.reviewHistory = [
      {
        id: `rev-${Date.now()}`,
        timestamp: new Date().toISOString().slice(0, 16).replace('T', ' '),
        actor: this.state.clinicianUser.fullName,
        action: `Marked "${obsId}" as ${status}${clinicianNote ? ` — ${clinicianNote}` : ''}`,
        provenance: 'clinician_confirmed'
      },
      ...this.state.reviewHistory
    ];
    this.state.caseStage = 'followup';
    this.notify();
  }

  toggleFollowUpApproval(fuId) {
    if (this.state.role !== 'clinician') return;
    this.state.suggestedFollowUps = this.state.suggestedFollowUps.map((f) =>
      f.id === fuId ? { ...f, approvedByClinician: !f.approvedByClinician, provenance: !f.approvedByClinician ? 'clinician_confirmed' : 'ai_suggested' } : f
    );
    this.notify();
  }

  addFollowUpNote(text) {
    if (this.state.role !== 'clinician' || !text.trim()) return;
    this.state.suggestedFollowUps = [
      { id: `fu-${Date.now()}`, type: 'Clinician Plan', text: text.trim(), provenance: 'clinician_confirmed', approvedByClinician: true },
      ...this.state.suggestedFollowUps
    ];
    this.notify();
  }

  addRppgMeasurement(reading) {
    this.state.rppgMeasurements = [reading, ...this.state.rppgMeasurements];
    this.notify();
  }

  addAssistantMessage(msg) {
    this.state.assistantMessages = [...this.state.assistantMessages, msg];
    this.notify();
  }

  setAssistantThread(conversationId, messages) {
    this.state.activeConversationId = conversationId;
    this.state.assistantMessages = messages;
    this.notify();
  }

  clearAssistantMessages() {
    this.state.assistantMessages = [];
    this.notify();
  }

  addSimulatedSms(recipient, message) {
    this.state.dischargeSmsLog = [
      {
        id: `sms-${Date.now()}`,
        recipient,
        message,
        status: 'Simulated (Demo Only — Not Dispatched)',
        sentAt: new Date().toISOString().slice(0, 16).replace('T', ' ')
      },
      ...this.state.dischargeSmsLog
    ];
    this.notify();
  }

  markNotificationRead(id) {
    this.state.notifications = this.state.notifications.map((n) => (n.id === id ? { ...n, read: true } : n));
    this.notify();
  }

  markAllNotificationsRead() {
    this.state.notifications = this.state.notifications.map((n) => ({ ...n, read: true }));
    this.notify();
  }

  async resetDemo() {
    await this.logoutSession();
  }
}

export const store = new WorkspaceStore();
