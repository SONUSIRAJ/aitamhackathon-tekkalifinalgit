import { PROVENANCE_META } from '../data/demoData.js';

export function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function getProvenanceInfo(tag) {
  return PROVENANCE_META[tag] || PROVENANCE_META.patient_provided;
}

export function getInitials(name) {
  const clean = String(name || 'SR').replace(/\(Demo\)/gi, '').trim();
  const parts = clean.split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] || 'S') + (parts[1]?.[0] || 'R');
}

const SHORT_MONTHS_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatHumanDate(value, lang = 'en') {
  const raw = String(value || '').trim();
  const match = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return raw;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return raw;
  const code = String(lang || 'en').toLowerCase().slice(0, 2);
  if (code === 'hi' || code === 'te') {
    try {
      const dt = new Date(year, month - 1, day);
      return new Intl.DateTimeFormat(code === 'hi' ? 'hi-IN' : 'te-IN', {
        month: 'short',
        day: 'numeric',
        year: 'numeric'
      }).format(dt);
    } catch {
      return `${SHORT_MONTHS_EN[month - 1]} ${day}, ${year}`;
    }
  }
  return `${SHORT_MONTHS_EN[month - 1]} ${day}, ${year}`;
}

export function formatHumanDateTime(value, lang = 'en') {
  const raw = String(value || '').trim();
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})(?:[T\s](\d{2}):(\d{2}))?/);
  if (!match) return raw;
  const datePart = formatHumanDate(match[1], lang);
  if (!match[2] || !match[3]) return datePart;
  const hh = Number(match[2]);
  const mm = match[3];
  if (!Number.isFinite(hh) || hh < 0 || hh > 23) return datePart;
  const period = hh >= 12 ? 'PM' : 'AM';
  const hour12 = hh % 12 === 0 ? 12 : hh % 12;
  return `${datePart} · ${hour12}:${mm} ${period}`;
}

export function formatIsoDatesInText(text, lang = 'en') {
  return String(text || '').replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (m) => formatHumanDate(m, lang));
}
