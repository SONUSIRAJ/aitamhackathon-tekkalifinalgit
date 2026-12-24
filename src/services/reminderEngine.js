// In-app + Browser Notification Engine for scheduled medicine doses.
// Note: Ordinary browser tabs cannot fire notifications when closed; native mobile / push service is required for closed-app delivery.

const notifiedKeys = new Set();

export function checkDueMedicineReminders(state, onDueDose) {
  const doses = state.medicineDoses || [];
  const now = new Date();
  const todayLocal = now.toISOString().slice(0, 10);

  for (const dose of doses) {
    if (!['Upcoming', 'Reminder sent', 'Snoozed'].includes(dose.status)) continue;

    let dueTime = null;
    if (dose.status === 'Snoozed' && dose.snoozed_until) {
      dueTime = new Date(dose.snoozed_until);
    } else if (dose.scheduled_for && dose.scheduled_for.slice(0, 10) === todayLocal) {
      dueTime = new Date(dose.scheduled_for);
    }

    if (!dueTime || Number.isNaN(dueTime.getTime())) continue;
    const diffMs = now.getTime() - dueTime.getTime();
    if (diffMs < 0 || diffMs > 120 * 60 * 1000) continue;

    const dedupeKey = `${dose.id}:${dose.status}:${dose.snoozed_until || dose.scheduled_for}`;
    if (notifiedKeys.has(dedupeKey)) continue;
    notifiedKeys.add(dedupeKey);

    if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
      const title = 'Time for your medicine';
      const body = dose.hide_name_on_lockscreen
        ? `Scheduled dose (${dose.prescribed_dose} ${dose.dosage_unit || ''}). Open SUB ROSA to view details.`
        : `${dose.medicine_name} (${dose.prescribed_dose} ${dose.dosage_unit || ''}) — ${dose.instructions || 'Follow prescribed instructions.'}`;
      try {
        new Notification(title, { body, tag: dedupeKey });
      } catch {
        // Ignore browser notification errors
      }
    }

    if (typeof onDueDose === 'function') {
      onDueDose(dose);
    }
  }
}
