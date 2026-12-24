import { apiClient } from '../services/apiClient.js';
import { escapeHtml, icon, renderSkeletonCards, runWithButtonLoading, showToast } from '../utils/dom.js';
import { formatHumanDate, formatIsoDatesInText } from '../utils/format.js';
import { getUiCopy } from '../utils/i18n.js';

const STARTER_PROMPTS = [
  'Can I eat rice tonight?',
  'Suggest an iron-rich veg dinner',
  'Low-sugar breakfast ideas',
  'Which snacks should I limit?',
];

const PORTION_UNITS = [
  { value: 'serving', label: 'Serving (default)' },
  { value: 'cup', label: '1 cup' },
  { value: 'katori', label: '1 bowl / katori' },
  { value: 'plate', label: '1 plate (serving)' },
  { value: 'piece', label: '1 piece' },
  { value: 'g', label: 'Grams (g)' },
  { value: 'ml', label: 'Millilitres (ml)' },
];

const DRUG_ALLERGY_KEYWORDS = [
  'penicillin', 'amoxicillin', 'ampicillin', 'sulfa', 'sulfonamide',
  'aspirin', 'ibuprofen', 'nsaid', 'cephalosporin', 'codeine', 'morphine',
  'acetaminophen', 'paracetamol', 'statin', 'metformin', 'latex',
];

const FALLBACK_FOOD_REASONS = {
  'brown-rice-cooked': 'Retains bran fibre for slower glucose release than polished white rice.',
  'jeera-rice': 'Modest spiced rice side; pair with extra dal or sabzi to lower glycemic load.',
  'curd-rice': 'Probiotic yogurt moderates rice glycemic response and aids gentle digestion.',
  'whole-wheat-roti': 'Whole-grain wheat fibre supports steady energy and satiety without refined flour.',
  'steamed-idli': 'Light fermented rice-lentil base; pair with sambar for added fibre and protein.',
  'plain-dosa': 'Crisp fermented crepe; keep oil light and pair with vegetable sambar.',
  'masala-dosa': 'Filling breakfast option; enjoy occasionally and balance with protein-rich sambar.',
  'dal-tadka': 'Lentil protein and soluble fibre blunt post-meal glucose rise and add plant iron.',
  'moong-dal-cooked': 'Easily digested plant protein and iron with low fat for steady energy.',
  'sambar': 'Toor dal fibre plus tamarind Vitamin C helps support iron absorption.',
  'palak-paneer': 'Combines spinach folate/iron with paneer protein; keep added ghee modest.',
  'rajma-curry': 'High-fibre kidney beans deliver slow carbs, plant iron, and lasting fullness.',
  'mixed-veg-sabzi': 'Seasonal vegetable micronutrients and fibre keep meal glycemic load low.',
  'plain-curd-yogurt': 'Calcium-rich probiotic dairy; separate slightly from iron-rich meals.',
  'boiled-egg': 'Complete bioavailable protein with zero carbs to stabilize blood sugar.',
  'grilled-chicken-breast': 'Lean high-protein main with minimal saturated fat and zero glycemic impact.',
  'grilled-fish': 'Lean protein and heart-supportive fats without refined carbohydrates.',
  'banana-raw': 'Convenient potassium and energy snack; pair with almonds to slow sugar uptake.',
  'apple-raw': 'Pectin fibre slows fruit sugar absorption for a steady midday snack.',
  'guava-raw': 'Rich in Vitamin C and fibre, boosting plant iron absorption while keeping sugars gentle.',
  'oats-cooked': 'Beta-glucan soluble fibre helps blunt post-meal blood glucose spikes.',
  'toned-milk': 'Low-fat calcium and protein base for morning cereals or snacks.',
  'almonds-raw': 'Healthy monounsaturated fats, magnesium, and protein prevent mid-meal dips.',
  'peanut-butter': 'Concentrated protein and healthy fats; keep to 1 tbsp with whole grains.',
  'ragi-roti': 'Calcium- and iron-rich finger millet flatbread with high fibre for steady glucose.',
  'jowar-bhakri': 'Sorghum flatbread packed with dietary fibre and plant iron.',
  'bajra-roti': 'Pearl millet provides plant iron plus slow-release complex carbs.',
  'rasam': 'Light tomato-tamarind broth supplies Vitamin C to aid non-heme iron uptake.',
  'palak-spinach-greens': 'Dense in plant iron and Vitamin C to support hemoglobin levels.',
  'moong-dal-khichdi': 'Balanced one-pot moong protein and fibre-rich vegetables for gentle digestion.',
  'vegetable-dalia': 'Cracked whole wheat and veggies provide high fibre and steady morning energy.',
  'vegetable-millet-khichdi': 'Millet and moong dal blend lowers glycemic load while adding dietary iron.',
  'sprouts-chana': 'Sprouted lentils deliver high protein, plant iron, and natural Vitamin C.',
};

const LIMIT_FALLBACK_COPY = {
  'sugary-soft-drink': 'Liquid added sugar spikes blood glucose rapidly without fibre or satiety.',
  'gulab-jamun': 'Concentrated sugar syrup and ghee elevate blood glucose and triglycerides.',
  'deep-fried-samosa': 'Deep-fried refined pastry adds saturated fat and dense calories.',
  'plain-paratha': 'Added ghee or oil raises saturated fat compared with dry whole-wheat roti.',
  'steamed-white-rice': 'Higher glycemic load in large servings; pair small portions with dal or switch to brown rice.',
};

const LIMIT_SUBLABEL_MAP = {
  'steamed-white-rice': 'Glycemic balance',
  'sugary-soft-drink': 'Glycemic balance',
  'plain-paratha': 'Saturated fat',
  'deep-fried-samosa': 'Frying & fat',
  'gulab-jamun': 'Sugar & saturated fat',
};

const LIMIT_SERVING_INFO = {
  'steamed-white-rice': '~195 kcal · 42g carbs · 1g fibre · 1 katori (~150g)',
  'plain-paratha': '~196 kcal · 7g fat · 3g fibre · 1 medium (~60g)',
  'deep-fried-samosa': '~262 kcal · 15g fat · 2g fibre · 1 piece (~85g)',
  'sugary-soft-drink': '~105 kcal · 27g sugar · 0g fibre · 1 glass (250ml)',
  'gulab-jamun': '~163 kcal · 20g sugar · 6g fat · 1 piece (~50g)',
};

function formatDisplayFoodName(name) {
  return String(name || '').replace(/\s*\(1 (?:medium|piece|large|glass)\)\s*$/i, '').trim();
}

function isDrugAllergen(name) {
  const low = String(name || '').trim().toLowerCase();
  return DRUG_ALLERGY_KEYWORDS.some((kw) => low.includes(kw));
}

function formatCategory(cat) {
  const s = String(cat || 'food').replace(/[_-]+/g, ' ').trim();
  return s.replace(/\b\w/g, (c) => c.toUpperCase());
}

function roundNum(val) {
  if (val === null || val === undefined || val === '') return '—';
  const n = Number(val);
  return Number.isFinite(n) ? String(Math.round(n)) : '—';
}

function cleanSuitabilityReason(text) {
  return String(text || '')
    .replace(/\s*selected for balanced fibre, protein, and dietary preference\.?/i, '')
    .trim();
}

function isRealPhotoUrl(url) {
  const u = String(url || '').trim();
  return Boolean(u) && !u.startsWith('data:image/svg+xml');
}

function getPerPortionLine(item, foodsById) {
  if (item?.per_portion && Number.isFinite(Number(item.per_portion.calories_kcal))) {
    const p = item.per_portion;
    return `${Math.round(p.calories_kcal)} kcal · ${Math.round(p.protein_g || 0)}g protein · ${Math.round(p.fiber_g || 0)}g fibre`;
  }
  const catalogFood = foodsById.get(item?.food_id);
  if (catalogFood?.per_100g && catalogFood.serving_grams_default) {
    const factor = Number(catalogFood.serving_grams_default) / 100;
    const kcal = Math.round((catalogFood.per_100g.calories_kcal || 0) * factor);
    const pro = Math.round((catalogFood.per_100g.protein_g || 0) * factor);
    const fib = Math.round((catalogFood.per_100g.fiber_g || 0) * factor);
    return `${kcal} kcal · ${pro}g protein · ${fib}g fibre`;
  }
  const b0 = String(item?.benefits?.[0] || '');
  if (/kcal\s*\/\s*100g/i.test(b0)) return '';
  return b0;
}

function cleanChatAnswer(content) {
  const raw = String(content || '');
  const offlineBanner = /Note:\s*Live AI chat\b[^.]*deterministic nutrition rules\./gi;
  const hadOfflineNotice = offlineBanner.test(raw);
  const cleaned = raw.replace(offlineBanner, '').trim();
  return { text: cleaned, isRuleBased: hadOfflineNotice };
}

function formatInlineMarkdown(escapedLine) {
  return escapedLine
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
}

function formatNutritionMarkdown(raw) {
  const text = String(raw || '').replace(/\r\n/g, '\n').trim();
  if (!text) return '';

  const lines = text.split('\n');
  const html = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trim();
    if (!line) {
      i += 1;
      continue;
    }

    if (/^[-*]\s+/.test(line)) {
      const items = [];
      while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
        items.push(formatInlineMarkdown(escapeHtml(lines[i].trim().replace(/^[-*]\s+/, ''))));
        i += 1;
      }
      html.push(`<ul>${items.map((item) => `<li>${item}</li>`).join('')}</ul>`);
      continue;
    }

    if (/^#{1,3}\s+/.test(line)) {
      const clean = line.replace(/^#{1,3}\s+/, '');
      html.push(`<p><strong>${formatInlineMarkdown(escapeHtml(clean))}</strong></p>`);
      i += 1;
      continue;
    }

    html.push(`<p>${formatInlineMarkdown(escapeHtml(line))}</p>`);
    i += 1;
  }

  return html.join('');
}

function groupWeeklyMeals(meals) {
  const days = [];
  const map = new Map();
  for (const m of meals || []) {
    const slot = String(m.slot || '');
    const match = slot.match(/^(Day\s+\d+)\s*[·\-–]\s*(.+)$/i);
    const dayKey = match ? match[1] : `Day ${Math.floor(days.length / 5) + 1}`;
    const mealSlot = match ? match[2] : slot;
    if (!map.has(dayKey)) {
      const entry = { day: dayKey, meals: [] };
      map.set(dayKey, entry);
      days.push(entry);
    }
    map.get(dayKey).meals.push({ ...m, _displaySlot: mealSlot });
  }
  return days;
}

export function renderCalorieCalculatorPage(state) {
  const t = getUiCopy(state?.preferredLanguage);
  return `
    <div class="nai-page" data-patient-id="${escapeHtml(state.patientId || '')}">
      <header class="nai-header">
        <div class="nai-header-top">
          <div>
            <h1 class="nai-hero-title">${escapeHtml(t.navNutrition)}</h1>
            <p class="nai-hero-sub">${escapeHtml(t.naiSubtitle)}</p>
          </div>
          <a href="#/documents" class="nai-records-link">${escapeHtml(t.naiMedicalRecords)} &rarr;</a>
        </div>
      </header>

      <p class="nai-disclaimer" role="note">
        ${icon('shield', 'ui-ico', 14)}
        <span>${escapeHtml(t.naiDisclaimer)}</span>
      </p>

      <div id="nai-root-body">
        ${renderSkeletonCards(3)}
      </div>

      <!-- Food Detail Modal -->
      <dialog id="nai-food-detail-dialog" class="nai-dialog" aria-labelledby="nai-detail-title">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
          <h2 id="nai-detail-title" class="card-title" style="font-size:18px;">Food Guidance</h2>
          <button type="button" id="nai-detail-close" class="btn btn--secondary btn--sm" autofocus>Close</button>
        </div>
        <div id="nai-detail-body" style="font-size:14px;line-height:1.55;color:var(--color-text-primary);"></div>
      </dialog>

      <!-- Camera Capture Modal -->
      <dialog id="nai-camera-dialog" class="nai-dialog" aria-labelledby="nai-camera-title">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
          <h2 id="nai-camera-title" class="card-title" style="font-size:17px;">Take Photo of Your Food</h2>
          <button type="button" id="nai-camera-close" class="btn btn--secondary btn--sm">Cancel</button>
        </div>
        <video id="nai-camera-video" class="nai-camera-preview" autoplay playsinline muted></video>
        <canvas id="nai-camera-canvas" hidden></canvas>
        <div id="nai-camera-error" style="font-size:13px;color:var(--color-critical);margin-top:8px;" hidden></div>
        <div style="display:flex;justify-content:space-between;gap:10px;margin-top:12px;flex-wrap:wrap;">
          <button type="button" id="nai-camera-switch" class="btn btn--secondary btn--sm">Switch Camera</button>
          <button type="button" id="nai-camera-snap" class="btn btn--primary btn--sm">Capture &amp; Identify</button>
        </div>
      </dialog>

      <!-- Confirmation Modal: "Confirm Food Entry" -->
      <dialog id="nai-confirm-dialog" class="nai-dialog" aria-labelledby="nai-confirm-title">
        <h2 id="nai-confirm-title" class="card-title" style="font-size:18px;margin-bottom:6px;">Confirm Food Entry</h2>
        <p id="nai-confirm-msg" style="margin:0 0 12px;font-size:13px;color:var(--color-text-secondary);"></p>
        <div style="display:flex;flex-direction:column;gap:10px;">
          <div class="field">
            <label for="nai-confirm-food-select" class="field__label">Food Item</label>
            <select id="nai-confirm-food-select" class="field__select"></select>
          </div>
          <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
            <div class="field">
              <label for="nai-confirm-qty" class="field__label">Quantity</label>
              <input id="nai-confirm-qty" type="number" min="0.1" step="0.5" value="1" class="field__input num-tabular" />
            </div>
            <div class="field">
              <label for="nai-confirm-unit" class="field__label">Unit</label>
              <select id="nai-confirm-unit" class="field__select">
                ${PORTION_UNITS.map((u) => `<option value="${u.value}">${u.label}</option>`).join('')}
              </select>
            </div>
          </div>
          <div class="field">
            <label for="nai-confirm-meal" class="field__label">Meal Type</label>
            <select id="nai-confirm-meal" class="field__select">
              <option value="breakfast">Breakfast</option>
              <option value="lunch" selected>Lunch</option>
              <option value="snack">Evening / Morning Snack</option>
              <option value="dinner">Dinner</option>
            </select>
          </div>
          <div class="field">
            <label for="nai-confirm-notes" class="field__label">Notes (optional)</label>
            <input id="nai-confirm-notes" type="text" class="field__input" placeholder="e.g., less oil, homemade" />
          </div>
          <div id="nai-confirm-preview" class="sub-panel" style="font-size:13px;"></div>
        </div>
        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:14px;">
          <button type="button" id="nai-confirm-cancel" class="btn btn--secondary btn--sm">Cancel</button>
          <button type="button" id="nai-confirm-save" class="btn btn--primary btn--sm" autofocus>Confirm and Add</button>
        </div>
      </dialog>
    </div>
  `;
}

export async function bindCalorieCalculatorPage(root, store) {
  const state = store.getState();
  const patientId = state.patientId || state.patient?.id || '';
  const lang = state.preferredLanguage || 'en';
  const t = getUiCopy(lang);
  const bodyEl = root.querySelector('#nai-root-body');

  const detailDialog = root.querySelector('#nai-food-detail-dialog');
  const detailBody = root.querySelector('#nai-detail-body');
  root.querySelector('#nai-detail-close')?.addEventListener('click', () => detailDialog?.close());

  const cameraDialog = root.querySelector('#nai-camera-dialog');
  const videoEl = root.querySelector('#nai-camera-video');
  const canvasEl = root.querySelector('#nai-camera-canvas');
  const camErrEl = root.querySelector('#nai-camera-error');
  const camSwitchBtn = root.querySelector('#nai-camera-switch');
  const camSnapBtn = root.querySelector('#nai-camera-snap');

  const confirmDialog = root.querySelector('#nai-confirm-dialog');
  const confirmMsgEl = root.querySelector('#nai-confirm-msg');
  const confirmFoodSel = root.querySelector('#nai-confirm-food-select');
  const confirmQtyInput = root.querySelector('#nai-confirm-qty');
  const confirmUnitSel = root.querySelector('#nai-confirm-unit');
  const confirmMealSel = root.querySelector('#nai-confirm-meal');
  const confirmNotesInput = root.querySelector('#nai-confirm-notes');
  const confirmPreviewEl = root.querySelector('#nai-confirm-preview');
  const confirmSaveBtn = root.querySelector('#nai-confirm-save');

  let dashboardData = null;
  let allFoods = [];
  let foodsById = new Map();
  let activeTab = 'food_guide';
  let showAllEat = false;
  let showWeeklyHistory = false;
  let weeklyHistoryData = null;
  let mealVariationSeed = 0;
  let mealPlanType = 'daily';
  let activeWeeklyDayIdx = 0;
  let activeCameraStream = null;
  let facingMode = 'environment';
  let pendingEditEntryId = null;
  let pendingImageRef = '';

  function stopCamera() {
    if (activeCameraStream) {
      activeCameraStream.getTracks().forEach((tr) => tr.stop());
      activeCameraStream = null;
    }
  }

  root.querySelector('#nai-camera-close')?.addEventListener('click', () => {
    stopCamera();
    cameraDialog?.close();
  });
  root.querySelector('#nai-confirm-cancel')?.addEventListener('click', () => {
    pendingEditEntryId = null;
    confirmDialog?.close();
  });

  async function updateConfirmPreview() {
    const fid = confirmFoodSel?.value;
    const qty = Math.max(0.1, Number(confirmQtyInput?.value || 1));
    const unit = confirmUnitSel?.value || 'serving';
    if (!fid || !confirmPreviewEl) return;
    try {
      const calc = await apiClient.calculateFoodNutrition({ food_id: fid, quantity: qty, unit, patient_id: patientId });
      const n = calc.nutrients || {};
      const warn = calc.allergy_warnings?.length
        ? `<div style="color:var(--color-critical);margin-top:4px;"><strong>Allergy Warning:</strong> ${escapeHtml(calc.allergy_warnings[0])}</div>`
        : '';
      confirmPreviewEl.innerHTML = `
        <strong class="num-tabular">${escapeHtml(roundNum(n.calories_kcal))} kcal</strong> &middot;
        Protein ${escapeHtml(roundNum(n.protein_g))}g &middot;
        Carbs ${escapeHtml(roundNum(n.carbs_g))}g &middot;
        Fat ${escapeHtml(roundNum(n.fat_g))}g &middot;
        Fibre ${escapeHtml(roundNum(n.fiber_g))}g
        <div style="font-size:12px;color:var(--color-text-secondary);margin-top:2px;">
          ${escapeHtml(String(calc.grams_equivalent))}g (${escapeHtml(calc.portion_assumption)}) &middot; ${calc.is_estimate ? 'Estimated' : 'Reference'}
        </div>
        ${warn}
      `;
    } catch {
      confirmPreviewEl.textContent = 'Select a valid food and quantity.';
    }
  }

  confirmFoodSel?.addEventListener('change', updateConfirmPreview);
  confirmQtyInput?.addEventListener('input', updateConfirmPreview);
  confirmUnitSel?.addEventListener('change', updateConfirmPreview);

  function openConfirmationModal({ foodId = 'dal-tadka', qty = 1, unit = 'serving', meal = 'lunch', notes = '', msg = '', editId = null, imageRef = '' }) {
    pendingEditEntryId = editId;
    pendingImageRef = imageRef || '';
    if (confirmFoodSel) {
      confirmFoodSel.innerHTML = (allFoods.length ? allFoods : [{ id: foodId, name: foodId }])
        .map((f) => `<option value="${escapeHtml(f.id)}" ${f.id === foodId ? 'selected' : ''}>${escapeHtml(f.name)}</option>`)
        .join('');
    }
    if (confirmQtyInput) confirmQtyInput.value = String(qty);
    if (confirmUnitSel) confirmUnitSel.value = unit;
    if (confirmMealSel) confirmMealSel.value = meal;
    if (confirmNotesInput) confirmNotesInput.value = notes;
    if (confirmMsgEl) confirmMsgEl.textContent = msg || 'Review and confirm before saving to your food diary.';
    confirmDialog?.showModal();
    updateConfirmPreview();
  }

  confirmSaveBtn?.addEventListener('click', () =>
    runWithButtonLoading(confirmSaveBtn, 'Saving...', async () => {
      const fid = confirmFoodSel?.value;
      const qty = Math.max(0.1, Number(confirmQtyInput?.value || 1));
      const unit = confirmUnitSel?.value || 'serving';
      const meal = confirmMealSel?.value || 'lunch';
      const notes = confirmNotesInput?.value?.trim() || '';
      try {
        if (pendingEditEntryId) {
          await apiClient.updateFoodDiaryEntry(pendingEditEntryId, {
            patient_id: patientId,
            quantity: qty,
            unit,
            meal_type: meal,
            notes,
          });
          showToast('Food diary entry updated.');
        } else {
          await apiClient.addFoodDiaryEntry({
            patient_id: patientId,
            food_id: fid,
            quantity: qty,
            unit,
            meal_type: meal,
            notes,
            image_ref: pendingImageRef,
          });
          showToast('Added to your food diary.');
        }
        pendingEditEntryId = null;
        confirmDialog?.close();
        await loadDashboard();
      } catch (err) {
        showToast(err.message || 'Could not save food entry.');
      }
    })
  );

  async function startCamera() {
    stopCamera();
    if (!navigator.mediaDevices?.getUserMedia) {
      if (camErrEl) {
        camErrEl.hidden = false;
        camErrEl.textContent = 'Camera is unavailable in this browser. Please use Upload Photo instead.';
      }
      return;
    }
    try {
      activeCameraStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode },
        audio: false,
      });
      if (videoEl) videoEl.srcObject = activeCameraStream;
      if (camErrEl) camErrEl.hidden = true;
    } catch {
      if (camErrEl) {
        camErrEl.hidden = false;
        camErrEl.textContent = 'Camera permission denied or unavailable. Use Upload Photo or Add Meal manually.';
      }
    }
  }

  camSwitchBtn?.addEventListener('click', () => {
    facingMode = facingMode === 'environment' ? 'user' : 'environment';
    startCamera();
  });

  async function handleRecognizeFile(file) {
    try {
      showToast('Analyzing food photograph...');
      const res = await apiClient.recognizeFoodImage(file, patientId);
      const top = res.identified_items?.[0];
      if (top) {
        openConfirmationModal({
          foodId: top.food_id,
          qty: top.quantity || 1,
          unit: top.unit || 'serving',
          msg: `${res.message} Confidence: ${Math.round((res.confidence || 0) * 100)}%`,
          imageRef: res.image_ref || '',
        });
      } else {
        openConfirmationModal({
          foodId: allFoods[0]?.id || 'dal-tadka',
          msg: res.message || 'Select the food manually to confirm.',
          imageRef: res.image_ref || '',
        });
      }
    } catch (err) {
      showToast(err.message || 'Food recognition failed.');
    }
  }

  camSnapBtn?.addEventListener('click', () => {
    if (!videoEl || !canvasEl || !videoEl.videoWidth) {
      showToast('Camera stream is not ready yet.');
      return;
    }
    canvasEl.width = videoEl.videoWidth;
    canvasEl.height = videoEl.videoHeight;
    canvasEl.getContext('2d').drawImage(videoEl, 0, 0);
    canvasEl.toBlob(
      async (blob) => {
        stopCamera();
        cameraDialog?.close();
        if (blob) {
          const file = new File([blob], 'food-capture.jpg', { type: 'image/jpeg' });
          await handleRecognizeFile(file);
        }
      },
      'image/jpeg',
      0.88
    );
  });

  async function loadDashboard() {
    try {
      const [dash, foodsRes] = await Promise.all([
        apiClient.getNutritionDashboard(patientId),
        allFoods.length ? Promise.resolve({ foods: allFoods }) : apiClient.searchFoods('', '', ''),
      ]);
      dashboardData = dash;
      allFoods = foodsRes.foods || [];
      foodsById = new Map(allFoods.map((f) => [f.id, f]));
      renderDashboard(dash);
    } catch (err) {
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="error-state"><span>${escapeHtml(err.message || 'Failed to load Nutrition AI.')}</span></div>`;
      }
    }
  }

  function buildContextCards(rep) {
    const cards = [];
    if (rep.connected && (rep.insights || []).length) {
      for (const ins of rep.insights.slice(0, 3)) {
        const st = String(ins.status || '').toLowerCase();
        const tone = st === 'high' || st === 'low' || st === 'abnormal' ? 'warn' : 'good';
        const dt = ins.report_date ? formatHumanDate(ins.report_date, lang) : 'Latest';
        cards.push({
          tone,
          label: ins.test_name,
          val: `${ins.value} ${ins.unit || ''}`.trim(),
          meta: `${formatCategory(ins.status)} · ${dt}`,
        });
      }
    }
    if (rep.latest_glucose) {
      const g = rep.latest_glucose;
      const gDate = g.measured_at ? formatHumanDate(String(g.measured_at).slice(0, 10), lang) : '';
      const gTone = (g.value_mg_dl || 0) >= 140 ? 'warn' : 'good';
      cards.push({
        tone: gTone,
        label: 'Blood Glucose',
        val: `${g.value_mg_dl} mg/dL`,
        meta: `${formatCategory(g.context || 'recorded')}${gDate ? ` · ${gDate}` : ''}`,
      });
    }
    if (rep.latest_bp) {
      const bp = rep.latest_bp;
      const bpDate = bp.measured_at ? formatHumanDate(bp.measured_at, lang) : '';
      cards.push({
        tone: (bp.systolic || 0) >= 130 ? 'warn' : 'info',
        label: 'Blood Pressure',
        val: `${bp.systolic}/${bp.diastolic} mmHg`,
        meta: bpDate || 'Latest recorded',
      });
    }
    if (Array.isArray(rep.conditions) && rep.conditions.length) {
      cards.push({
        tone: 'info',
        label: 'Health Context',
        val: `${rep.conditions.length} Active Condition${rep.conditions.length === 1 ? '' : 's'}`,
        meta: rep.conditions.slice(0, 2).join(', '),
      });
    }

    const rawAllergies = Array.isArray(rep.food_allergies)
      ? rep.food_allergies
      : (rep.allergies || []).filter((a) => !isDrugAllergen(a));
    const drugAllergies = Array.isArray(rep.drug_allergies)
      ? rep.drug_allergies
      : (rep.allergies || []).filter((a) => isDrugAllergen(a));

    cards.push({
      tone: rawAllergies.length ? 'warn' : 'neutral',
      label: t.naiFoodAllergies,
      val: rawAllergies.length ? rawAllergies.join(', ') : t.naiNoneRecorded,
      meta: drugAllergies.length ? t.naiDrugAllergiesNote : 'Safe dietary screening active',
    });

    return cards;
  }

  function renderFoodGuideTab(data) {
    const prefs = data.preferences || { diet_type: 'veg' };
    const rep = data.report_insights || { connected: false, insights: [] };
    const recs = data.recommendations || { eat_recommendations: [], limit_recommendations: [] };

    const rawLimit = (recs.limit_recommendations || []).filter(
      (item) => !(String(item.status || '').toLowerCase().includes('allergy') && isDrugAllergen(item.relevant_report || item.explanation))
    );
    const eatList = showAllEat ? (recs.eat_recommendations || []) : (recs.eat_recommendations || []).slice(0, 4);
    const limitList = rawLimit.slice(0, 4);
    const contextCards = buildContextCards(rep);

    return `
      <section class="nai-panel" aria-labelledby="nai-context-heading">
        <div class="nai-panel__head">
          <div>
            <h2 id="nai-context-heading" class="nai-panel__title">Health &amp; Dietary Context</h2>
            <p class="nai-panel__sub">
              ${rep.connected
                ? 'Guidance tailored to your latest lab results, vitals, and food allergies.'
                : 'Using your saved vitals, active conditions, and food allergies.'}
            </p>
          </div>
        </div>
        <div class="nai-context-grid">
          ${contextCards
            .map(
              (c) => `
            <div class="nai-context-card">
              <div class="nai-context-card__top">
                <span class="nai-context-card__label">${escapeHtml(c.label)}</span>
                <span class="nai-dot nai-dot--${escapeHtml(c.tone)}" aria-hidden="true"></span>
              </div>
              <div class="nai-context-card__val num-tabular">${escapeHtml(c.val)}</div>
              <div class="nai-context-card__meta">${escapeHtml(c.meta)}</div>
            </div>`
            )
            .join('')}
        </div>
      </section>

      <div class="nai-two-col">
        <section class="nai-panel" aria-labelledby="nai-eat-heading">
          <div class="nai-panel__head">
            <div>
              <h2 id="nai-eat-heading" class="nai-panel__title">${escapeHtml(t.naiWhatToEat)}</h2>
              <p class="nai-panel__sub">${escapeHtml(prefs.diet_type === 'non_veg' ? t.naiNonVegetarian : t.naiVegetarian)} choices tailored to your profile.</p>
            </div>
            <button type="button" id="nai-see-all-eat" class="btn btn--secondary btn--sm">${escapeHtml(showAllEat ? t.naiShowTop4 : t.naiSeeAll)}</button>
          </div>
          <div class="nai-food-grid">
            ${eatList
              .map((item, idx) => {
                const macroLine = getPerPortionLine(item, foodsById);
                const reasonText = FALLBACK_FOOD_REASONS[item.food_id] || formatIsoDatesInText(item.why_recommended || '', lang);
                const portionLabel = item.suggested_portion || '1 serving';
                return `
              <button type="button" class="nai-food-card nai-eat-card" data-eat-idx="${idx}">
                ${isRealPhotoUrl(item.image_url) ? `<img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.food_name)}" />` : ''}
                <div class="nai-food-card__meta">${escapeHtml(formatCategory(item.category))} &middot; ${escapeHtml(portionLabel)}</div>
                <div class="nai-food-card__title">${escapeHtml(formatDisplayFoodName(item.food_name))}</div>
                ${macroLine ? `<div class="nai-food-card__macros num-tabular">${escapeHtml(macroLine)}</div>` : ''}
                <div class="nai-food-card__reason">${escapeHtml(reasonText)}</div>
              </button>`;
              })
              .join('')}
          </div>
        </section>

        <section class="nai-panel" aria-labelledby="nai-limit-heading">
          <div class="nai-panel__head">
            <div>
              <h2 id="nai-limit-heading" class="nai-panel__title">${escapeHtml(t.naiWhatToLimit)}</h2>
              <p class="nai-panel__sub">Keep portions modest or occasional based on your metabolic goals.</p>
            </div>
          </div>
          <div class="nai-food-grid">
            ${limitList.length
              ? limitList
                  .map((item, idx) => {
                    const reasonText = LIMIT_FALLBACK_COPY[item.food_id] || formatIsoDatesInText(item.explanation || '', lang);
                    const subLabel =
                      LIMIT_SUBLABEL_MAP[item.food_id] ||
                      (/Blood Glucose:/i.test(String(item.relevant_report || ''))
                        ? 'Glycemic balance'
                        : formatIsoDatesInText(item.relevant_report || formatCategory(item.category), lang));
                    const limitMacros = LIMIT_SERVING_INFO[item.food_id] || getPerPortionLine(item, foodsById);
                    return `
                  <button type="button" class="nai-food-card nai-limit-card" data-limit-idx="${idx}">
                    ${isRealPhotoUrl(item.image_url) ? `<img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(formatDisplayFoodName(item.food_name))}" />` : ''}
                    <div class="nai-food-card__meta">${escapeHtml(formatCategory(item.category))} &middot; ${escapeHtml(subLabel)}</div>
                    <div class="nai-food-card__title">${escapeHtml(formatDisplayFoodName(item.food_name))}</div>
                    ${limitMacros ? `<div class="nai-food-card__macros nai-food-card__macros--limit num-tabular">${escapeHtml(limitMacros)}</div>` : ''}
                    <div class="nai-food-card__reason">${escapeHtml(reasonText)}</div>
                  </button>`;
                  })
                  .join('')
              : `<div class="nai-food-card__reason">No specific restrictions flagged from current records.</div>`
            }
          </div>
        </section>
      </div>
    `;
  }

  function renderMealPlanTab(data) {
    const prefs = data.preferences || { diet_type: 'veg' };
    const mealPlan = data.meal_plan || { meals: [] };
    const weeklyDays = mealPlanType === 'weekly' ? groupWeeklyMeals(mealPlan.meals || []) : [];
    if (activeWeeklyDayIdx >= weeklyDays.length) activeWeeklyDayIdx = 0;

    const displayedMeals =
      mealPlanType === 'weekly' && weeklyDays.length
        ? weeklyDays[activeWeeklyDayIdx].meals
        : (mealPlan.meals || []).map((m) => ({ ...m, _displaySlot: m.slot }));

    const totals = displayedMeals.reduce(
      (acc, m) => {
        acc.cal += Math.round(Number(m.calories_kcal || 0));
        acc.pro += Math.round(Number(m.protein_g || 0));
        acc.carb += Math.round(Number(m.carbs_g || 0));
        acc.fat += Math.round(Number(m.fat_g || 0));
        acc.fib += Math.round(Number(m.fiber_g || 0));
        return acc;
      },
      { cal: 0, pro: 0, carb: 0, fat: 0, fib: 0 }
    );

    return `
      <section class="nai-panel" aria-labelledby="nai-meal-heading">
        <div class="nai-panel__head">
          <div>
            <h2 id="nai-meal-heading" class="nai-panel__title">${escapeHtml(mealPlanType === 'weekly' ? t.naiWeeklyPlan : t.naiTodaysPlan)}</h2>
            <p class="nai-panel__sub num-tabular">
              ${escapeHtml(t.naiDailyTotal)}: <strong>${totals.cal.toLocaleString()} kcal</strong> &middot;
              P ${totals.pro}g &middot; C ${totals.carb}g &middot; F ${totals.fat}g &middot; Fibre ${totals.fib}g
            </p>
          </div>
          <div class="rec-segmented" role="group" aria-label="Dietary preference">
            <button type="button" class="rec-seg-btn ${prefs.diet_type === 'veg' ? 'is-active' : ''}" data-diet-pref="veg">${escapeHtml(t.naiVegetarian)}</button>
            <button type="button" class="rec-seg-btn ${prefs.diet_type === 'non_veg' ? 'is-active' : ''}" data-diet-pref="non_veg">${escapeHtml(t.naiNonVegetarian)}</button>
          </div>
        </div>

        ${mealPlanType === 'weekly' && weeklyDays.length
          ? `<div class="nai-day-tabs" role="tablist" aria-label="Select day of 7-day plan">
              ${weeklyDays
                .map(
                  (d, i) => `
                <button type="button" class="nai-day-btn ${i === activeWeeklyDayIdx ? 'is-active' : ''}" data-weekly-day="${i}">
                  ${escapeHtml(d.day)}
                </button>`
                )
                .join('')}
            </div>`
          : ''
        }

        <div class="nai-meal-list">
          ${displayedMeals
            .map((m) => {
              const reason = cleanSuitabilityReason(m.why_suitable);
              const macros = [
                m.protein_g !== undefined ? `P ${Math.round(m.protein_g)}g` : null,
                m.carbs_g !== undefined ? `C ${Math.round(m.carbs_g)}g` : null,
                m.fat_g !== undefined ? `F ${Math.round(m.fat_g)}g` : null,
                m.fiber_g !== undefined ? `Fibre ${Math.round(m.fiber_g)}g` : null,
              ]
                .filter(Boolean)
                .join(' · ');
              return `
            <div class="nai-meal-row">
              <span class="nai-meal-slot">${escapeHtml(m._displaySlot)}</span>
              <div>
                <div style="font-weight:600;color:var(--color-navy-900);">
                  ${escapeHtml(m.food_name)}
                  <span style="font-weight:400;color:var(--color-text-secondary);">(${escapeHtml(m.portion)})</span>
                </div>
                <div style="font-size:12px;color:var(--color-text-secondary);margin-top:2px;">
                  ${escapeHtml(reason)}${macros ? ` &middot; <span class="num-tabular">${escapeHtml(macros)}</span>` : ''}
                </div>
              </div>
              <div class="nai-meal-kcal num-tabular">${escapeHtml(roundNum(m.calories_kcal))} kcal</div>
            </div>`;
            })
            .join('')}
        </div>

        <div style="display:flex;gap:10px;flex-wrap:wrap;padding-block-start:4px;">
          <button type="button" id="nai-change-plan-btn" class="btn btn--primary btn--sm">
            ${icon('refresh', 'ui-ico', 15)}
            <span>${escapeHtml(t.naiRefreshPlan)}</span>
          </button>
          <button type="button" id="nai-toggle-weekly-plan" class="btn btn--secondary btn--sm">
            ${icon('calendar', 'ui-ico', 15)}
            <span>${escapeHtml(mealPlanType === 'weekly' ? t.naiShowDaily : t.naiWeeklyPlan)}</span>
          </button>
        </div>
      </section>
    `;
  }

  function renderFoodDiaryTab(data) {
    const diary = data.food_diary || { entries: [], totals: {} };
    const totals = diary.totals || {};

    return `
      <section class="nai-panel" aria-labelledby="nai-diary-heading">
        <div class="nai-panel__head">
          <div>
            <h2 id="nai-diary-heading" class="nai-panel__title">${escapeHtml(t.naiTodaysDiary)}</h2>
            <p class="nai-panel__sub">Log meals via photo, search, or quick entry.</p>
          </div>
          <button type="button" id="nai-toggle-history-btn" class="btn btn--secondary btn--sm">${escapeHtml(showWeeklyHistory ? t.naiTodayOnly : t.naiHistory7d)}</button>
        </div>

        <div class="nai-macro-strip">
          <div class="nai-macro-pill">
            <div class="nai-macro-pill__label">Calories</div>
            <div class="nai-macro-pill__val">${escapeHtml(roundNum(totals.calories_kcal ?? 0))} kcal</div>
          </div>
          <div class="nai-macro-pill">
            <div class="nai-macro-pill__label">Protein</div>
            <div class="nai-macro-pill__val">${escapeHtml(roundNum(totals.protein_g ?? 0))}g</div>
          </div>
          <div class="nai-macro-pill">
            <div class="nai-macro-pill__label">Carbs</div>
            <div class="nai-macro-pill__val">${escapeHtml(roundNum(totals.carbs_g ?? 0))}g</div>
          </div>
          <div class="nai-macro-pill">
            <div class="nai-macro-pill__label">Fat</div>
            <div class="nai-macro-pill__val">${escapeHtml(roundNum(totals.fat_g ?? 0))}g</div>
          </div>
          <div class="nai-macro-pill">
            <div class="nai-macro-pill__label">Fibre</div>
            <div class="nai-macro-pill__val">${escapeHtml(roundNum(totals.fiber_g ?? 0))}g</div>
          </div>
        </div>

        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <input id="nai-manual-search" type="search" class="field__input" style="flex:1;min-width:180px;" placeholder="Search Indian or global food (e.g. Idli, Dal, Roti)..." />
          <button type="button" id="nai-add-manual-btn" class="btn btn--primary btn--sm">
            ${icon('plus', 'ui-ico', 15)}
            <span>${escapeHtml(t.naiAddMeal)}</span>
          </button>
          <button type="button" id="nai-take-photo-btn" class="btn btn--secondary btn--sm">
            ${icon('camera', 'ui-ico', 15)}
            <span>${escapeHtml(t.naiTakePhoto)}</span>
          </button>
          <label class="btn btn--secondary btn--sm" style="cursor:pointer;">
            ${icon('upload', 'ui-ico', 15)}
            <span>${escapeHtml(t.naiUploadPhoto)}</span>
            <input id="nai-upload-photo-input" type="file" accept=".jpg,.jpeg,.png,.webp,image/*" hidden />
          </label>
        </div>

        <div class="nai-diary-list">
          ${(diary.entries || []).length
            ? diary.entries
                .map(
                  (e) => `
                <div class="nai-diary-row">
                  <div>
                    <span class="nai-cat-muted" style="margin-inline-end:8px;">${escapeHtml(formatCategory(e.meal_type))}</span>
                    <strong style="color:var(--color-navy-900);">${escapeHtml(e.food_name)}</strong>
                    <span class="num-tabular" style="color:var(--color-text-secondary);font-size:12px;"> (${escapeHtml(String(e.quantity))} ${escapeHtml(e.unit)} &middot; ${escapeHtml(roundNum(e.nutrients?.calories_kcal))} kcal)</span>
                  </div>
                  <div style="display:flex;gap:8px;align-items:center;">
                    <button type="button" class="btn btn--secondary btn--sm nai-edit-entry" data-entry-id="${escapeHtml(e.id)}">Edit</button>
                    <button type="button" class="nai-text-danger-btn nai-del-entry" data-entry-id="${escapeHtml(e.id)}">Delete</button>
                  </div>
                </div>`
                )
                .join('')
            : `<div class="nai-empty-box"><p class="card-subtitle" style="margin:0;">No meals logged today yet. Snap a photo or search above to log a meal.</p></div>`
          }
        </div>

        ${showWeeklyHistory && weeklyHistoryData
          ? `<div style="border-top:1px solid var(--color-border-subtle);padding-top:12px;font-size:13px;">
              <strong style="color:var(--color-navy-900);">7-Day Food History</strong>
              ${(weeklyHistoryData.days || [])
                .map(
                  (d) => `<div style="margin-top:6px;display:flex;justify-content:space-between;" class="num-tabular">
                    <span><strong>${escapeHtml(formatHumanDate(d.log_date, lang))}</strong> (${escapeHtml(String(d.entry_count))} item${d.entry_count === 1 ? '' : 's'})</span>
                    <strong>${escapeHtml(roundNum(d.calories_kcal))} kcal</strong>
                  </div>`
                )
                .join('') || '<div style="color:var(--color-text-secondary);margin-top:4px;">No history recorded yet.</div>'}
            </div>`
          : ''
        }
      </section>
    `;
  }

  function renderAskAiTab(data) {
    const rawChat = Array.isArray(data.chat_history) ? data.chat_history : [];
    // Filter out any legacy truncated fragments ending with open paren '('
    const chat = rawChat.filter((m) => !/\($/.test(String(m?.content || '').trim()));

    return `
      <section class="nai-panel" aria-labelledby="nai-chat-heading">
        <div>
          <h2 id="nai-chat-heading" class="nai-panel__title">${escapeHtml(t.naiAskAiTitle)}</h2>
          <p class="nai-panel__sub">${escapeHtml(t.naiAskAiSub)}</p>
        </div>

        <div class="nai-chips">
          ${STARTER_PROMPTS.map((q) => `<button type="button" class="nai-chip-btn nai-ask-chip" data-q="${escapeHtml(q)}">${escapeHtml(q)}</button>`).join('')}
        </div>

        <div id="nai-chat-messages" class="nai-chat-messages">
          ${chat.length
            ? chat
                .map((m) => {
                  const isUser = m.role === 'user';
                  const citations = Array.isArray(m.citations) ? m.citations : [];
                  if (isUser) {
                    return `<div class="nai-msg nai-msg--user">${escapeHtml(m.content)}</div>`;
                  }
                  const { text, isRuleBased } = cleanChatAnswer(m.content);
                  const showRuleNote = isRuleBased || m.guidance_mode === 'rule_based';
                  return `
                <div class="nai-msg nai-msg--assistant">
                  ${formatNutritionMarkdown(formatIsoDatesInText(text, lang))}
                  ${showRuleNote || citations.length
                    ? `<div class="nai-msg-meta">
                        ${showRuleNote ? `<span class="nai-rule-note">${escapeHtml(t.naiRuleBasedNote)}</span>` : ''}
                        ${citations.map((c) => `<span class="nai-cit-text">${escapeHtml(c.title || c.source_id || 'Clinical Reference')}</span>`).join('')}
                      </div>`
                    : ''
                  }
                </div>`;
                })
                .join('')
            : `<div class="nai-empty-box">
                <p style="margin:0 0 4px;font-weight:600;color:var(--color-navy-900);">Ask a nutrition question</p>
                <p class="card-subtitle" style="margin:0;">Choose a starter prompt above or ask about meals, iron-rich foods, or portion sizes.</p>
              </div>`
          }
        </div>

        <form id="nai-chat-form" style="display:flex;gap:10px;flex-wrap:wrap;">
          <input id="nai-chat-input" type="text" class="field__input" style="flex:1;min-width:220px;" placeholder="Ask about any food, portion size, or lab-safe meal swap..." required />
          <button type="submit" id="nai-chat-send" class="btn btn--primary btn--sm">
            ${icon('send', 'ui-ico', 15)}
            <span>${escapeHtml(t.naiAskAiBtn)}</span>
          </button>
        </form>
      </section>
    `;
  }

  function renderDashboard(data) {
    if (!bodyEl) return;

    const tabs = [
      { id: 'food_guide', label: t.naiTabFoodGuide },
      { id: 'meal_plan', label: t.naiTabMealPlan },
      { id: 'food_diary', label: t.naiTabFoodDiary },
      { id: 'ask_ai', label: t.naiTabAskAi },
    ];

    let tabHtml = '';
    if (activeTab === 'meal_plan') tabHtml = renderMealPlanTab(data);
    else if (activeTab === 'food_diary') tabHtml = renderFoodDiaryTab(data);
    else if (activeTab === 'ask_ai') tabHtml = renderAskAiTab(data);
    else tabHtml = renderFoodGuideTab(data);

    bodyEl.innerHTML = `
      <div class="rec-segmented nai-tab-bar" role="tablist" aria-label="Nutrition AI views">
        ${tabs
          .map(
            (tb) => `
          <button type="button"
                  role="tab"
                  aria-selected="${activeTab === tb.id ? 'true' : 'false'}"
                  class="rec-seg-btn ${activeTab === tb.id ? 'is-active' : ''}"
                  data-nai-tab="${tb.id}">
            ${escapeHtml(tb.label)}
          </button>`
          )
          .join('')}
      </div>

      <div id="nai-tab-panel" class="nai-tab-panel" role="tabpanel">
        ${tabHtml}
      </div>
    `;

    bindDashboardHandlers(data);
  }

  function bindDashboardHandlers(data) {
    bodyEl.querySelectorAll('[data-nai-tab]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeTab = btn.dataset.naiTab || 'food_guide';
        renderDashboard(data);
      });
    });

    bodyEl.querySelector('#nai-see-all-eat')?.addEventListener('click', () => {
      showAllEat = !showAllEat;
      renderDashboard(data);
    });

    bodyEl.querySelectorAll('[data-weekly-day]').forEach((btn) => {
      btn.addEventListener('click', () => {
        activeWeeklyDayIdx = Number(btn.dataset.weeklyDay || 0);
        renderDashboard(data);
      });
    });

    bodyEl.querySelectorAll('.nai-eat-card').forEach((card) => {
      card.addEventListener('click', () => {
        const item = (data.recommendations?.eat_recommendations || [])[Number(card.dataset.eatIdx)];
        if (!item || !detailBody || !detailDialog) return;
        const macroLine = getPerPortionLine(item, foodsById);
        const reason = FALLBACK_FOOD_REASONS[item.food_id] || formatIsoDatesInText(item.why_recommended || '', lang);
        detailBody.innerHTML = `
          <p><strong>Food:</strong> ${escapeHtml(formatDisplayFoodName(item.food_name))}</p>
          ${macroLine ? `<p><strong>Per Portion:</strong> ${escapeHtml(macroLine)}</p>` : ''}
          <p><strong>Why Recommended:</strong> ${escapeHtml(reason)}</p>
          <p><strong>Suggested Portion:</strong> ${escapeHtml(item.suggested_portion || '1 serving')}</p>
          <p><strong>Alternatives:</strong> ${escapeHtml((item.alternatives || []).join(', ') || 'None')}</p>
          <p style="font-size:12px;color:var(--color-text-secondary);">Source: ${escapeHtml(item.source)}</p>
        `;
        detailDialog.showModal();
      });
    });

    bodyEl.querySelectorAll('.nai-limit-card').forEach((card) => {
      card.addEventListener('click', () => {
        const rawLimit = (data.recommendations?.limit_recommendations || []).filter(
          (item) => !(String(item.status || '').toLowerCase().includes('allergy') && isDrugAllergen(item.relevant_report || item.explanation))
        );
        const item = rawLimit[Number(card.dataset.limitIdx)];
        if (!item || !detailBody || !detailDialog) return;
        const reason = LIMIT_FALLBACK_COPY[item.food_id] || formatIsoDatesInText(item.explanation || '', lang);
        detailBody.innerHTML = `
          <p><strong>Food:</strong> ${escapeHtml(formatDisplayFoodName(item.food_name))}</p>
          <p><strong>Guidance:</strong> ${escapeHtml(reason)}</p>
          <p style="font-size:12px;color:var(--color-text-secondary);">Source: ${escapeHtml(item.source)}</p>
        `;
        detailDialog.showModal();
      });
    });

    bodyEl.querySelectorAll('[data-diet-pref]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const dietType = btn.dataset.dietPref;
        try {
          await apiClient.updateNutritionPreferences({ patient_id: patientId, diet_type: dietType });
          await apiClient.regenerateMealPlan({
            patient_id: patientId,
            diet_type: dietType,
            plan_type: mealPlanType,
            variation_seed: mealVariationSeed,
          });
          showToast(`Switched to ${dietType === 'non_veg' ? 'Non-Vegetarian' : 'Vegetarian'} mode.`);
          await loadDashboard();
        } catch (err) {
          showToast(err.message || 'Could not update preference.');
        }
      });
    });

    bodyEl.querySelector('#nai-change-plan-btn')?.addEventListener('click', (e) =>
      runWithButtonLoading(e.currentTarget, 'Refreshing...', async () => {
        mealVariationSeed += 1;
        await apiClient.regenerateMealPlan({
          patient_id: patientId,
          plan_type: mealPlanType,
          variation_seed: mealVariationSeed,
        });
        showToast('Meal plan refreshed.');
        await loadDashboard();
      })
    );

    bodyEl.querySelector('#nai-toggle-weekly-plan')?.addEventListener('click', (e) =>
      runWithButtonLoading(e.currentTarget, 'Loading...', async () => {
        mealPlanType = mealPlanType === 'weekly' ? 'daily' : 'weekly';
        activeWeeklyDayIdx = 0;
        await apiClient.regenerateMealPlan({
          patient_id: patientId,
          plan_type: mealPlanType,
          variation_seed: mealVariationSeed,
        });
        await loadDashboard();
      })
    );

    bodyEl.querySelector('#nai-take-photo-btn')?.addEventListener('click', () => {
      cameraDialog?.showModal();
      startCamera();
    });

    bodyEl.querySelector('#nai-upload-photo-input')?.addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      if (file) await handleRecognizeFile(file);
      e.target.value = '';
    });

    bodyEl.querySelector('#nai-add-manual-btn')?.addEventListener('click', async () => {
      const q = bodyEl.querySelector('#nai-manual-search')?.value?.trim() || '';
      const matches = q ? (await apiClient.searchFoods(q)).foods || [] : allFoods;
      const picked = matches[0]?.id || allFoods[0]?.id || 'dal-tadka';
      openConfirmationModal({
        foodId: picked,
        msg: q && !matches.length ? `No exact match for "${q}". Pick the closest food below.` : 'Confirm the food and portion to log.',
      });
    });

    bodyEl.querySelectorAll('.nai-edit-entry').forEach((btn) => {
      btn.addEventListener('click', () => {
        const entry = (data.food_diary?.entries || []).find((x) => x.id === btn.dataset.entryId);
        if (!entry) return;
        openConfirmationModal({
          foodId: entry.food_id,
          qty: entry.quantity,
          unit: entry.unit,
          meal: entry.meal_type,
          notes: entry.notes || '',
          editId: entry.id,
          msg: 'Edit quantity, unit, or meal type and confirm.',
        });
      });
    });

    bodyEl.querySelectorAll('.nai-del-entry').forEach((btn) => {
      btn.addEventListener('click', async () => {
        await apiClient.deleteFoodDiaryEntry(btn.dataset.entryId, patientId);
        showToast('Food entry deleted.');
        await loadDashboard();
      });
    });

    bodyEl.querySelector('#nai-toggle-history-btn')?.addEventListener('click', async () => {
      showWeeklyHistory = !showWeeklyHistory;
      if (showWeeklyHistory) {
        weeklyHistoryData = await apiClient.getFoodDiaryHistory(patientId, 7);
      }
      renderDashboard(data);
    });

    const chatBox = bodyEl.querySelector('#nai-chat-messages');
    const chatInput = bodyEl.querySelector('#nai-chat-input');
    const chatSend = bodyEl.querySelector('#nai-chat-send');

    async function sendNutritionQuestion(question) {
      if (!question || !chatBox) return;
      // Clear empty box if this is the first message
      chatBox.querySelector('.nai-empty-box')?.remove();
      chatBox.insertAdjacentHTML('beforeend', `<div class="nai-msg nai-msg--user">${escapeHtml(question)}</div>`);
      chatBox.insertAdjacentHTML('beforeend', `<div class="nai-msg nai-msg--assistant" id="nai-typing">Reviewing your profile &amp; food diary...</div>`);
      chatBox.scrollTop = chatBox.scrollHeight;
      try {
        const res = await apiClient.askNutritionAi({ patient_id: patientId, message: question });
        bodyEl.querySelector('#nai-typing')?.remove();
        const citations = Array.isArray(res.citations) ? res.citations : [];
        const { text, isRuleBased } = cleanChatAnswer(res.answer);
        const showRuleNote = isRuleBased || res.guidance_mode === 'rule_based' || res.ai_generated === false;
        const metaHtml =
          showRuleNote || citations.length
            ? `<div class="nai-msg-meta">
                ${showRuleNote ? `<span class="nai-rule-note">${escapeHtml(t.naiRuleBasedNote)}</span>` : ''}
                ${citations.map((c) => `<span class="nai-cit-text">${escapeHtml(c.title || c.source_id || 'Clinical Reference')}</span>`).join('')}
              </div>`
            : '';
        chatBox.insertAdjacentHTML(
          'beforeend',
          `<div class="nai-msg nai-msg--assistant">${formatNutritionMarkdown(formatIsoDatesInText(text, lang))}${metaHtml}</div>`
        );
        chatBox.scrollTop = chatBox.scrollHeight;
        // Keep in-memory history in sync across tab switches
        data.chat_history = [
          ...(data.chat_history || []),
          { role: 'user', content: question, citations: [] },
          { role: 'assistant', content: text, guidance_mode: showRuleNote ? 'rule_based' : 'ai', citations },
        ];
      } catch (err) {
        bodyEl.querySelector('#nai-typing')?.remove();
        chatBox.insertAdjacentHTML('beforeend', `<div class="error-state">${escapeHtml(err.message || 'Unable to answer right now.')}</div>`);
      }
    }

    bodyEl.querySelectorAll('.nai-ask-chip').forEach((chip) => {
      chip.addEventListener('click', () => {
        if (chatInput) chatInput.value = chip.dataset.q;
        sendNutritionQuestion(chip.dataset.q);
      });
    });

    bodyEl.querySelector('#nai-chat-form')?.addEventListener('submit', (e) => {
      e.preventDefault();
      const q = chatInput?.value?.trim();
      if (!q) return;
      chatInput.value = '';
      runWithButtonLoading(chatSend, 'Thinking...', () => sendNutritionQuestion(q));
    });
  }

  await loadDashboard();
}
