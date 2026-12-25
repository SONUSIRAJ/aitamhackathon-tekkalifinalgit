import { apiClient } from '../services/apiClient.js';
import { escapeHtml, showToast } from '../utils/dom.js';

function computeAgeFromDob(dobStr) {
  if (!dobStr) return '';
  const dob = new Date(`${dobStr}T00:00:00`);
  if (Number.isNaN(dob.getTime())) return '';
  const today = new Date();
  let years = today.getFullYear() - dob.getFullYear();
  const monthDiff = today.getMonth() - dob.getMonth();
  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < dob.getDate())) {
    years -= 1;
  }
  if (years < 0 || years > 125) return '';
  return String(years);
}

function getTodayIso() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function renderAuthLoading() {
  return `
    <div class="auth-loading" role="status" aria-live="polite">
      <div class="auth-loading__spinner" aria-hidden="true"></div>
      <div>Verifying your session…</div>
    </div>
  `;
}

export function renderAuthPage(mode = 'login', { error = '' } = {}) {
  const isSignup = mode === 'signup';
  const today = getTodayIso();

  return `
    <div class="auth-card" role="region" aria-label="${isSignup ? 'Create Account' : 'Sign In'}">
      <aside class="auth-brand">
        <div class="auth-brand__top">
          <div class="auth-brand__mark" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 21s-7-4.5-9.2-9A5.4 5.4 0 0 1 12 6a5.4 5.4 0 0 1 9.2 6C19 16.5 12 21 12 21z"/>
              <path d="M8.5 12h2l1.2-2.2L13.3 14l1.2-2H16"/>
            </svg>
          </div>
          <div>
            <div class="auth-brand__name">Inochi</div>
            <div class="auth-brand__sub">Detect to Protect</div>
          </div>
        </div>

        <h1 class="auth-brand__title">Your health records, in one place.</h1>
      </aside>

      <section class="auth-panel">
        <h2 class="auth-panel__title">${isSignup ? 'Create Account' : 'Sign In'}</h2>

        <div class="auth-tabs" role="tablist" aria-label="Authentication mode">
          <button type="button" role="tab" aria-selected="${!isSignup}" class="auth-tab ${!isSignup ? 'is-active' : ''}" data-auth-mode="login">Sign In</button>
          <button type="button" role="tab" aria-selected="${isSignup}" class="auth-tab ${isSignup ? 'is-active' : ''}" data-auth-mode="signup">Create Account</button>
        </div>

        <div id="auth-error-box" class="auth-alert auth-alert--error" role="alert" ${error ? '' : 'hidden'}>${escapeHtml(error)}</div>

        ${isSignup ? `
          <form id="auth-signup-form" class="auth-form" novalidate>
            <div class="auth-field">
              <label class="auth-label" for="signup-full-name">Full Name</label>
              <input class="auth-input" id="signup-full-name" name="full_name" type="text" autocomplete="name" placeholder="Full name" minlength="2" maxlength="120" required>
            </div>

            <div class="auth-field">
              <label class="auth-label" for="signup-email">Email</label>
              <input class="auth-input" id="signup-email" name="email" type="email" autocomplete="email" placeholder="you@example.com" maxlength="160" required>
            </div>

            <div class="auth-field">
              <label class="auth-label" for="signup-password">Password</label>
              <div class="auth-input-wrap">
                <input class="auth-input auth-input--with-toggle" id="signup-password" name="password" type="password" autocomplete="new-password" placeholder="Min. 6 characters" minlength="6" maxlength="128" required>
                <button type="button" class="auth-pass-toggle" data-toggle-pass="signup-password" aria-label="Show password">Show</button>
              </div>
            </div>

            <div class="auth-row">
              <div class="auth-field">
                <label class="auth-label" for="signup-dob">Date of Birth</label>
                <input class="auth-input" id="signup-dob" name="date_of_birth" type="date" max="${today}" autocomplete="bday" required>
              </div>
              <div class="auth-field">
                <label class="auth-label" for="signup-age">Age</label>
                <input class="auth-input" id="signup-age" name="age" type="number" min="0" max="125" step="1" placeholder="Years" required>
              </div>
            </div>

            <div class="auth-field">
              <label class="auth-label" for="signup-sex">Sex</label>
              <select class="auth-select" id="signup-sex" name="sex_at_birth" required>
                <option value="" disabled selected>Select sex</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
                <option value="Intersex">Intersex</option>
                <option value="Prefer not to say">Prefer not to say</option>
              </select>
            </div>

            <label class="auth-consent">
              <input type="checkbox" id="signup-consent" name="consent_acknowledged" required>
              <span>I agree to the privacy terms.</span>
            </label>

            <button type="submit" class="auth-submit" id="auth-signup-submit">Create Account</button>
          </form>

          <p class="auth-switch-note">
            Already have an account?
            <button type="button" class="auth-switch-link" data-auth-mode="login">Sign In</button>
          </p>
        ` : `
          <form id="auth-login-form" class="auth-form" novalidate>
            <div class="auth-field">
              <label class="auth-label" for="login-email">Email</label>
              <input class="auth-input" id="login-email" name="email" type="email" autocomplete="email" placeholder="you@example.com" maxlength="160" required>
            </div>

            <div class="auth-field">
              <label class="auth-label" for="login-password">Password</label>
              <div class="auth-input-wrap">
                <input class="auth-input auth-input--with-toggle" id="login-password" name="password" type="password" autocomplete="current-password" placeholder="Enter password" maxlength="128" required>
                <button type="button" class="auth-pass-toggle" data-toggle-pass="login-password" aria-label="Show password">Show</button>
              </div>
            </div>

            <button type="submit" class="auth-submit" id="auth-login-submit">Sign In</button>
          </form>

          <p class="auth-switch-note">
            New here?
            <button type="button" class="auth-switch-link" data-auth-mode="signup">Create Account</button>
          </p>
        `}
      </section>
    </div>
  `;
}

export function bindAuthPage(container, store, onSwitchMode) {
  const errBox = container.querySelector('#auth-error-box');
  const setError = (msg) => {
    if (!errBox) return;
    if (!msg) {
      errBox.hidden = true;
      errBox.textContent = '';
    } else {
      errBox.hidden = false;
      errBox.textContent = msg;
    }
  };

  container.querySelectorAll('[data-auth-mode]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.getAttribute('data-auth-mode');
      if (next && onSwitchMode) onSwitchMode(next);
    });
  });

  container.querySelectorAll('[data-toggle-pass]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-toggle-pass');
      const input = id ? container.querySelector(`#${id}`) : null;
      if (!input) return;
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.textContent = show ? 'Hide' : 'Show';
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });
  });

  const dobInput = container.querySelector('#signup-dob');
  const ageInput = container.querySelector('#signup-age');
  if (dobInput && ageInput) {
    dobInput.addEventListener('change', () => {
      const calculated = computeAgeFromDob(dobInput.value);
      if (calculated !== '') {
        ageInput.value = calculated;
      }
    });
  }

  const loginForm = container.querySelector('#auth-login-form');
  loginForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    setError('');
    const fd = new FormData(loginForm);
    const email = String(fd.get('email') || '').trim().toLowerCase();
    const password = String(fd.get('password') || '');

    if (!email || !password) {
      setError('Please enter both your email address and password.');
      return;
    }

    const submitBtn = container.querySelector('#auth-login-submit');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Signing in…';
    }

    try {
      const res = await apiClient.login({ email, password });
      await store.setAuthSession({
        user: res.user,
        token: res.access_token,
        patientId: res.patient_id || res.user?.patient_id || null
      });
      window.location.hash = '#/overview';
      showToast(`Welcome back, ${res.user.full_name}.`);
    } catch (err) {
      setError(err?.message || 'Unable to sign in. Please check your credentials.');
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Sign In';
      }
    }
  });

  const signupForm = container.querySelector('#auth-signup-form');
  signupForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    setError('');
    const fd = new FormData(signupForm);
    const full_name = String(fd.get('full_name') || '').trim();
    const email = String(fd.get('email') || '').trim().toLowerCase();
    const password = String(fd.get('password') || '');
    const date_of_birth = String(fd.get('date_of_birth') || '').trim();
    const rawAge = String(fd.get('age') || '').trim();
    const sex_at_birth = String(fd.get('sex_at_birth') || '').trim();
    const consent_acknowledged = Boolean(fd.get('consent_acknowledged'));

    if (full_name.length < 2) {
      setError('Please enter your full name (at least 2 characters).');
      return;
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      setError('Please enter a valid email address.');
      return;
    }
    if (password.length < 6) {
      setError('Password must be at least 6 characters long.');
      return;
    }
    if (!date_of_birth) {
      setError('Please select your date of birth.');
      return;
    }
    const age = rawAge === '' ? null : Number(rawAge);
    if (age === null || !Number.isInteger(age) || age < 0 || age > 125) {
      setError('Please enter a valid age between 0 and 125.');
      return;
    }
    if (!['Male', 'Female', 'Intersex', 'Prefer not to say'].includes(sex_at_birth)) {
      setError('Please select your sex.');
      return;
    }
    if (!consent_acknowledged) {
      setError('Please confirm the consent checkbox to create your account.');
      return;
    }

    const submitBtn = container.querySelector('#auth-signup-submit');
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Creating account…';
    }

    try {
      const res = await apiClient.register({
        full_name,
        email,
        password,
        date_of_birth,
        age,
        sex_at_birth,
        consent_acknowledged
      });
      await store.setAuthSession({
        user: res.user,
        token: res.access_token,
        patientId: res.patient_id || res.user?.patient_id || null
      });
      window.location.hash = '#/overview';
      showToast(`Account created for ${res.user.full_name}.`);
    } catch (err) {
      setError(err?.message || 'Unable to create your account. Please try again.');
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Create Account';
      }
    }
  });
}
