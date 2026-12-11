/* Email + OTP Login & Create Account Gateway (WCAG 2.2, DPDP/GDPR) */
(function () {
  const COUNTRY_CODES = [
    ['+91', 'India (+91)'],
    ['+1', 'USA / Canada (+1)'],
    ['+44', 'UK (+44)'],
    ['+971', 'UAE (+971)'],
    ['+65', 'Singapore (+65)'],
    ['+61', 'Australia (+61)'],
    ['+49', 'Germany (+49)']
  ];

  let expTimer = null;
  let cdTimer = null;

  const stopAuthTimers = () => {
    clearInterval(expTimer); expTimer = null;
    clearInterval(cdTimer); cdTimer = null;
  };

  const fmtMMSS = (sec) => {
    const s = Math.max(0, Number(sec) || 0);
    return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
  };

  const validateSignupField = (field, S) => {
    const e = S.suErrors || {};
    if (field === 'name') {
      const v = (S.suName || '').trim();
      e.name = v.length >= 2 ? '' : 'Enter your full name (at least 2 characters).';
    } else if (field === 'email') {
      const v = (S.suEmail || '').trim();
      e.email = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) ? '' : 'Enter a valid email address.';
    } else if (field === 'pass') {
      const v = S.suPass || '';
      e.pass = (v.length >= 8 && v.length <= 128) ? '' : 'Password must be 8 to 128 characters.';
    } else if (field === 'phone') {
      const digits = (S.suPhone || '').replace(/\D/g, '').replace(/^0+/, '');
      if (S.suCc === '+91') {
        e.phone = (digits.length === 10 && /^[6-9]/.test(digits))
          ? '' : 'Enter a valid 10-digit Indian mobile number starting with 6-9.';
      } else {
        const ccLen = (S.suCc || '+91').replace(/\D/g, '').length;
        e.phone = (digits.length > 0 && ccLen + digits.length >= 7 && ccLen + digits.length <= 15)
          ? '' : 'Enter a valid phone number (7 to 15 E.164 digits).';
      }
    } else if (field === 'tos') {
      e.tos = S.suTos ? '' : 'You must accept the Terms of Service and Privacy Policy.';
    }
    S.suErrors = e;
    return !e[field];
  };

  window.ResuAuth = {
    attachApi(api) {
      api.authMe = () => api.req('/api/auth/me', {}, 6000);
      api.loginPassword = (email, password, mkt) => api.post('/api/auth/login/password', {
        email, password, marketing_opt_in: Boolean(mkt)
      }, 10000);
      api.requestOtp = (email, mkt) => api.post('/api/auth/request-otp', {
        email, marketing_opt_in: Boolean(mkt), consent_accepted: true
      }, 10000);
      api.verifyOtp = (email, otp, mkt) => api.post('/api/auth/verify-otp', {
        email, otp, marketing_opt_in: Boolean(mkt)
      }, 10000);
      api.signupRequestOtp = (p) => api.post('/api/auth/signup/request-otp', p, 10000);
      api.signupVerifyOtp = (email, otp) => api.post('/api/auth/signup/verify-otp', { email, otp }, 10000);
      api.logout = () => api.post('/api/auth/logout', {}, 6000);
      api.authPing = () => api.post('/api/auth/ping', {}, 6000);
      api.deleteAccount = () => api.req('/api/auth/account', { method: 'DELETE' }, 8000);
    },

    renderLoginGateway(ctx) {
      const { S, sm, stageHdr, tag, d, esc, lbl, btn, bSec, I } = ctx;
      if (!S.authMode) S.authMode = 'signin';
      if (!S.suCc) S.suCc = '+91';
      if (!S.suOtpDigits) S.suOtpDigits = ['', '', '', '', '', ''];
      if (!S.suErrors) S.suErrors = {};
      const isSignup = S.authMode === 'signup';

      const tabs = `<div class="row" role="tablist" aria-label="Authentication mode" style="margin-bottom:14px">
        <button type="button" role="tab" aria-selected="${!isSignup}" class="${!isSignup ? 'b-pri' : 'b-sec'}" data-action="am_in">Sign In</button>
        <button type="button" role="tab" aria-selected="${isSignup}" class="${isSignup ? 'b-pri' : 'b-sec'}" data-action="am_up">Create Account</button>
      </div>`;

      const centerWrap = (inner) => `<div style="min-height:calc(100vh - 110px);display:flex;align-items:center;justify-content:center;padding:16px 0">${inner}</div>`;
      if (!isSignup) {
        const step2 = S.otpStep === 2;
        sm(centerWrap(`<section id="login-gateway" class="pnl w96 stk" style="width:100%;max-width:680px;margin:0 auto">${stageHdr('AUTH // EMAIL OTP', 'Sign In to ResuListic', I.alert(16), tag('COOKIE // CSRF'))}
${tabs}
${S.authErr ? `<div class="err-b" role="alert">${esc(S.authErr)}</div>` : ''}${S.authNotice ? d('pnl m', esc(S.authNotice)) : ''}
${!step2 ? `<label for="auth-email-input">${lbl('Email Address')}</label>
<input id="auth-email-input" class="inp" type="email" inputmode="email" autocomplete="email" aria-describedby="si-email-hint" placeholder="you@domain.com" value="${esc(S.authEmail || '')}">
<p id="si-email-hint" class="mu">Enter your registered email and password; a 6-digit OTP will be sent next.</p>
<label for="auth-pass-input">${lbl('Password')}</label>
<input id="auth-pass-input" class="inp" type="password" autocomplete="current-password" minlength="8" maxlength="128" placeholder="Enter your password">
<div class="pnl m">${lbl('Privacy Notice (DPDP / GDPR)')}<p class="mu">We collect your email solely for OTP authentication, session security, and assessment delivery. You can withdraw consent and delete your account anytime from the header.</p>
<label class="row"><input id="auth-mkt-opt" type="checkbox" ${Boolean(S.mktOpt) ? 'checked' : ''}><span>Receive product updates</span></label></div>
<div class="row">${btn('b-pri', 'lp', S.authBusy ? 'Checking...' : 'Verify Password & Send OTP', S.authBusy ? 'disabled' : '')}${bSec('am_up', 'Need an account? Create Account')}</div>`
 : `<p class="mu">Enter the 6-digit code sent to <strong>${esc(S.authEmail || '')}</strong>.</p>
<label for="auth-otp-input">${lbl('6-Digit Verification Code')}</label>
<input id="auth-otp-input" class="inp" type="text" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="000000" value="${esc(S.authOtp || '')}">
<div class="row">${btn('b-pri', 'vo', S.authBusy ? 'Verifying...' : 'Verify & Enter', S.authBusy ? 'disabled' : '')}${bSec('ao', 'Resend OTP')}${bSec('ce', 'Change Email')}</div>`}
</section>`));
        return;
      }

      // Create Account: 2-Step Email-Only OTP Flow
      const suStep2 = S.suStep === 2;
      const err = S.suErrors;
      const progress = `<div class="row" aria-label="Registration progress" style="margin-bottom:12px">
        ${tag('1. Details', !suStep2 ? 't-act' : '')}
        <span class="mu" aria-hidden="true">-&gt;</span>
        ${tag('2. Email OTP', suStep2 ? 't-act' : '')}
      </div>`;

      const policyModal = S.suPolicyModal ? `<div id="su-policy-modal" class="pnl" role="dialog" aria-modal="true" aria-labelledby="pol-title" style="border:2px solid var(--border-strong);margin-top:12px">
        <div class="bet"><strong id="pol-title">${S.suPolicyModal === 'tos' ? 'Terms of Service' : 'Privacy Policy (DPDP 2025 & GDPR)'}</strong>${bSec('su_pol_close', 'Close')}</div>
        <p class="mu" style="margin-top:8px">${S.suPolicyModal === 'tos'
          ? 'By creating an account, you agree to take assessments honestly, respect platform rate limits, and keep your verified email accurate.'
          : 'Data collected: Full Name (candidate profile), Email Address (sole OTP channel & security alerts), and Phone Number (account recovery & critical alerts only — no SMS OTPs). You may withdraw consent and delete your account anytime via Delete Account.'}</p>
      </div>` : '';

      if (!suStep2) {
        sm(centerWrap(`<section id="login-gateway" class="pnl w96 stk" style="width:100%;max-width:680px;margin:0 auto">${stageHdr('CREATE ACCOUNT // EMAIL OTP', 'Create Your ResuListic Account', I.alert(16), tag('EMAIL OTP ONLY'))}
${tabs}${progress}
${S.authErr ? `<div class="err-b" role="alert">${esc(S.authErr)}</div>` : ''}
<label for="su-name">${lbl('Full Name *')}</label>
<input id="su-name" class="inp" type="text" autocomplete="name" aria-required="true" aria-describedby="su-name-hint su-name-err" aria-invalid="${Boolean(err.name)}" placeholder="Aarav Sharma" value="${esc(S.suName || '')}">
<p id="su-name-hint" class="mu">Minimum 2 characters.</p>
<p id="su-name-err" class="err-b" role="alert" style="display:${err.name ? 'block' : 'none'}">${esc(err.name || '')}</p>

<label for="su-email">${lbl('Email Address (OTP Channel) *')}</label>
<input id="su-email" class="inp" type="email" inputmode="email" autocomplete="email" aria-required="true" aria-describedby="su-email-hint su-email-err" aria-invalid="${Boolean(err.email)}" placeholder="you@domain.com" value="${esc(S.suEmail || '')}">
<p id="su-email-hint" class="mu">Verification OTPs are sent to your email only.</p>
<p id="su-email-err" class="err-b" role="alert" style="display:${err.email ? 'block' : 'none'}">${esc(err.email || '')}</p>

<label for="su-pass">${lbl('Password *')}</label>
<input id="su-pass" class="inp" type="password" autocomplete="new-password" minlength="8" maxlength="128" aria-required="true" aria-describedby="su-pass-hint su-pass-err" aria-invalid="${Boolean(err.pass)}" placeholder="At least 8 characters">
<p id="su-pass-hint" class="mu">Minimum 8 characters (no arbitrary symbol rules).</p>
<p id="su-pass-err" class="err-b" role="alert" style="display:${err.pass ? 'block' : 'none'}">${esc(err.pass || '')}</p>

<label for="su-phone">${lbl('Phone Number *')}</label>
<div class="row" style="gap:8px;align-items:stretch">
  <label for="su-cc" class="sr-only" style="position:absolute;width:1px;height:1px;overflow:hidden">Country calling code</label>
  <select id="su-cc" class="inp" style="max-width:170px" aria-label="Country calling code">
    ${COUNTRY_CODES.map(([code, label]) => `<option value="${code}" ${S.suCc === code ? 'selected' : ''}>${esc(label)}</option>`).join('')}
  </select>
  <input id="su-phone" class="inp" type="tel" inputmode="tel" autocomplete="tel-national" aria-required="true" aria-describedby="su-phone-hint su-phone-err" aria-invalid="${Boolean(err.phone)}" placeholder="9876543210" value="${esc(S.suPhone || '')}" style="flex:1">
</div>
<p id="su-phone-hint" class="mu">Used for account recovery &amp; critical alerts only — OTP is sent to your email.</p>
<p id="su-phone-err" class="err-b" role="alert" style="display:${err.phone ? 'block' : 'none'}">${esc(err.phone || '')}</p>

<div class="pnl m">
  ${lbl('Privacy Notice (India DPDP Rules 2025 & GDPR)')}
  <ul class="mu" style="margin:6px 0 8px 18px">
    <li><strong>Full Name:</strong> Displayed on your candidate profile and assessment reports.</li>
    <li><strong>Email Address:</strong> Used for 6-digit login OTPs, session security, and email-change alerts.</li>
    <li><strong>Phone Number:</strong> Used strictly for account recovery and critical security alerts (never SMS OTP).</li>
    <li><strong>Your Rights:</strong> Withdraw consent or erase your account anytime via <strong>Delete Account</strong>.</li>
  </ul>
  <label class="row" style="margin-bottom:6px">
    <input id="su-tos" type="checkbox" ${S.suTos ? 'checked' : ''} aria-required="true" aria-invalid="${Boolean(err.tos)}" aria-describedby="su-tos-err">
    <span>I agree to the <button type="button" class="b-sec b-sm" data-action="su_tos_view">Terms of Service</button> and <button type="button" class="b-sec b-sm" data-action="su_priv_view">Privacy Policy</button> *</span>
  </label>
  <p id="su-tos-err" class="err-b" role="alert" style="display:${err.tos ? 'block' : 'none'}">${esc(err.tos || '')}</p>
  <label class="row">
    <input id="su-mkt" type="checkbox" ${S.suMkt ? 'checked' : ''}>
    <span>Optional: receive product updates and feature announcements</span>
  </label>
</div>
${policyModal}
<div class="row" style="margin-top:12px">
  ${btn('b-pri', 'su_send', S.authBusy ? 'Sending Email OTP...' : 'Continue to Email OTP', S.authBusy ? 'disabled' : '')}
  ${bSec('am_in', 'Already have an account? Sign In')}
</div></section>`));
        const suPassEl = document.getElementById('su-pass');
        if (S.suPass && suPassEl) suPassEl.value = S.suPass;
      } else {
        const rem = S.suRemAttempts ?? 5;
        const expTxt = fmtMMSS(S.suExpirySec ?? 600);
        const cdSec = S.suCooldownSec ?? 0;
        const boxes = [0, 1, 2, 3, 4, 5].map((i) => (
          `<input id="su-otp-${i}" data-otp-idx="${i}" class="inp otp-box" type="text" inputmode="numeric" maxlength="1" `
          + `${i === 0 ? 'autocomplete="one-time-code"' : 'autocomplete="off"'} aria-label="Digit ${i + 1} of 6" `
          + `aria-describedby="su-otp-hint ${S.authErr ? 'su-otp-err' : ''}" aria-invalid="${Boolean(S.authErr)}" `
          + `value="${esc(S.suOtpDigits[i] || '')}" style="width:44px;text-align:center;font-size:1.15rem;font-weight:700">`
        )).join('');

        sm(centerWrap(`<section id="login-gateway" class="pnl w96 stk" style="width:100%;max-width:680px;margin:0 auto">${stageHdr('VERIFY EMAIL // 6-DIGIT OTP', 'Check Your Email', I.alert(16), tag('EMAIL OTP ONLY'))}
${tabs}${progress}
${S.authErr ? `<div id="su-otp-err" class="err-b" role="alert">${esc(S.authErr)}</div>` : ''}
${S.authNotice ? d('pnl m', esc(S.authNotice)) : ''}
<p class="mu">We sent a 6-digit verification code to <strong>${esc(S.suMaskedEmail || S.suEmail || '')}</strong>.</p>
<div class="row" style="justify-content:space-between;margin:8px 0">
  <span>Expires in: <strong id="su-exp-timer">${expTxt}</strong></span>
  <span>Remaining attempts: <strong id="su-rem-att">${rem} / 5</strong></span>
</div>
<label for="su-otp-0">${lbl('Enter 6-Digit Email OTP')}</label>
<div id="su-otp-group" class="row" style="gap:8px;margin:6px 0">${boxes}</div>
<p id="su-otp-hint" class="mu">You can paste the full 6-digit code into any box.</p>
<div class="row" style="margin-top:12px">
  ${btn('b-pri', 'su_verify', S.authBusy ? 'Verifying...' : 'Verify & Create Account', S.authBusy ? 'disabled' : '')}
  <button id="su-resend-btn" type="button" class="b-sec" data-action="su_resend" ${cdSec > 0 || S.authBusy ? 'disabled' : ''}>${cdSec > 0 ? `Resend code (${cdSec}s)` : 'Resend code'}</button>
  ${bSec('su_edit', 'Edit email or details')}
</div></section>`));
      }
    },

    bindActions(ACTIONS, ctx) {
      const { $, S, api, renderLoginGateway, patchHeader, renderStepper, renderStage, showToast, stopTimer, resetSessionState } = ctx;
      const root = $('root');

      const startOtpTimers = (expSec, cdSec) => {
        stopAuthTimers();
        S.suExpirySec = expSec;
        S.suCooldownSec = cdSec;
        expTimer = setInterval(() => {
          if (S.suExpirySec > 0) {
            S.suExpirySec -= 1;
            const el = $('su-exp-timer');
            if (el) el.textContent = fmtMMSS(S.suExpirySec);
          } else stopAuthTimers();
        }, 1000);
        cdTimer = setInterval(() => {
          if (S.suCooldownSec > 0) {
            S.suCooldownSec -= 1;
            const rb = $('su-resend-btn');
            if (rb) {
              rb.disabled = S.suCooldownSec > 0;
              rb.textContent = S.suCooldownSec > 0 ? `Resend code (${S.suCooldownSec}s)` : 'Resend code';
            }
          } else { clearInterval(cdTimer); cdTimer = null; }
        }, 1000);
      };

      const syncSignupInputs = () => {
        if ($('su-name')) S.suName = $('su-name').value;
        if ($('su-email')) S.suEmail = $('su-email').value;
        if ($('su-pass')) S.suPass = $('su-pass').value;
        if ($('su-cc')) S.suCc = $('su-cc').value;
        if ($('su-phone')) S.suPhone = $('su-phone').value;
        if ($('su-tos')) S.suTos = Boolean($('su-tos').checked);
        if ($('su-mkt')) S.suMkt = Boolean($('su-mkt').checked);
      };

      const patchFieldErr = (field) => {
        validateSignupField(field, S);
        const msg = (S.suErrors || {})[field] || '';
        const inp = $(`su-${field}`);
        const errEl = $(`su-${field}-err`);
        if (inp) inp.setAttribute('aria-invalid', String(Boolean(msg)));
        if (errEl) {
          errEl.textContent = msg;
          errEl.style.display = msg ? 'block' : 'none';
        }
      };

      root.addEventListener('change', (e) => {
        const t = e.target;
        if (t.id === 'su-cc') { S.suCc = t.value; if (S.suPhone) patchFieldErr('phone'); }
        else if (t.id === 'su-tos') { S.suTos = Boolean(t.checked); patchFieldErr('tos'); }
        else if (t.id === 'su-mkt') { S.suMkt = Boolean(t.checked); }
      });

      root.addEventListener('focusout', (e) => {
        const t = e.target;
        if (t.id === 'su-name') { S.suName = t.value; patchFieldErr('name'); }
        else if (t.id === 'su-email') { S.suEmail = t.value; patchFieldErr('email'); }
        else if (t.id === 'su-pass') { S.suPass = t.value; patchFieldErr('pass'); }
        else if (t.id === 'su-phone') { S.suPhone = t.value; patchFieldErr('phone'); }
      });

      root.addEventListener('input', (e) => {
        const t = e.target;
        if (t.id === 'su-name') S.suName = t.value;
        else if (t.id === 'su-email') S.suEmail = t.value;
        else if (t.id === 'su-pass') S.suPass = t.value;
        else if (t.id === 'su-phone') S.suPhone = t.value;
        else if (t.classList?.contains('otp-box')) {
          const idx = Number(t.dataset.otpIdx);
          const clean = (t.value || '').replace(/\D/g, '');
          if (clean.length > 1) {
            clean.slice(0, 6).split('').forEach((d, k) => {
              if (idx + k < 6) {
                S.suOtpDigits[idx + k] = d;
                const b = $(`su-otp-${idx + k}`);
                if (b) b.value = d;
              }
            });
            $(`su-otp-${Math.min(5, idx + clean.length)}`)?.focus();
          } else {
            S.suOtpDigits[idx] = clean;
            t.value = clean;
            if (clean && idx < 5) $(`su-otp-${idx + 1}`)?.focus();
          }
        }
      });

      root.addEventListener('paste', (e) => {
        const t = e.target;
        if (!t.classList?.contains('otp-box')) return;
        const txt = (e.clipboardData?.getData('text') || '').replace(/\D/g, '').slice(0, 6);
        if (!txt) return;
        e.preventDefault();
        S.suOtpDigits = ['', '', '', '', '', ''];
        txt.split('').forEach((d, i) => {
          S.suOtpDigits[i] = d;
          const b = $(`su-otp-${i}`);
          if (b) b.value = d;
        });
        $(`su-otp-${Math.min(5, txt.length - 1)}`)?.focus();
      });

      root.addEventListener('keydown', (e) => {
        const t = e.target;
        if (!t.classList?.contains('otp-box')) return;
        const idx = Number(t.dataset.otpIdx);
        if (e.key === 'Backspace' && !t.value && idx > 0) {
          S.suOtpDigits[idx - 1] = '';
          const prev = $(`su-otp-${idx - 1}`);
          if (prev) { prev.value = ''; prev.focus(); }
        } else if (e.key === 'ArrowLeft' && idx > 0) {
          e.preventDefault(); $(`su-otp-${idx - 1}`)?.focus();
        } else if (e.key === 'ArrowRight' && idx < 5) {
          e.preventDefault(); $(`su-otp-${idx + 1}`)?.focus();
        }
      });

      ACTIONS.am_in = () => { stopAuthTimers(); S.authMode = 'signin'; S.authErr = ''; S.authNotice = ''; S.authPass = ''; S.suPass = ''; renderLoginGateway(); };
      ACTIONS.am_up = () => { stopAuthTimers(); S.authMode = 'signup'; S.authErr = ''; S.authNotice = ''; S.authPass = ''; S.suPass = ''; renderLoginGateway(); };
      ACTIONS.su_tos_view = () => { syncSignupInputs(); S.suPolicyModal = 'tos'; renderLoginGateway(); };
      ACTIONS.su_priv_view = () => { syncSignupInputs(); S.suPolicyModal = 'priv'; renderLoginGateway(); };
      ACTIONS.su_pol_close = () => { S.suPolicyModal = null; renderLoginGateway(); };
      ACTIONS.su_edit = () => { stopAuthTimers(); S.suStep = 1; S.authErr = ''; S.authNotice = ''; renderLoginGateway(); };

      const sendSignupOtp = async () => {
        syncSignupInputs();
        const okName = validateSignupField('name', S);
        const okEmail = validateSignupField('email', S);
        const okPass = validateSignupField('pass', S);
        const okPhone = validateSignupField('phone', S);
        const okTos = validateSignupField('tos', S);
        if (!okName || !okEmail || !okPass || !okPhone || !okTos) {
          S.authErr = 'Please fix the highlighted fields before continuing.';
          renderLoginGateway();
          return;
        }
        const pass = S.suPass || '';
        S.authErr = ''; S.authNotice = ''; S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.signupRequestOtp({
            full_name: (S.suName || '').trim(),
            email: (S.suEmail || '').trim(),
            password: pass,
            country_code: S.suCc || '+91',
            phone_national: (S.suPhone || '').trim(),
            tos_accepted: Boolean(S.suTos),
            marketing_opt_in: Boolean(S.suMkt),
          });
          S.suStep = 2;
          S.suOtpDigits = ['', '', '', '', '', ''];
          S.suMaskedEmail = r.email_masked || S.suEmail;
          S.suRemAttempts = r.remaining_attempts ?? 5;
          S.authNotice = r.dev_otp ? `${r.message} (Dev OTP: ${r.dev_otp})` : r.message;
          startOtpTimers(r.expires_in_seconds || 600, r.cooldown_seconds || 30);
        } catch (e) {
          S.authErr = e.detail || e.message || 'Could not send verification code.';
        } finally {
          S.suPass = '';
          S.authBusy = false; renderLoginGateway();
          if (S.suStep === 2) $('su-otp-0')?.focus();
        }
      };

      ACTIONS.su_send = sendSignupOtp;
      ACTIONS.su_resend = () => {
        if (!S.suPass) {
          S.suStep = 1;
          S.authErr = 'Re-enter your password to resend the verification code.';
          renderLoginGateway();
          return;
        }
        return sendSignupOtp();
      };

      ACTIONS.su_verify = async () => {
        S.suPass = ''; S.authPass = '';
        const otp = (S.suOtpDigits || []).join('');
        if (!/^\d{6}$/.test(otp)) {
          S.authErr = 'Enter all 6 digits of your email verification code.';
          renderLoginGateway();
          return;
        }
        S.authErr = ''; S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.signupVerifyOtp((S.suEmail || '').trim(), otp);
          stopAuthTimers();
          S.authUser = r.user; S.userId = r.user.user_id; S.suStep = 1; S.suOtpDigits = ['', '', '', '', '', '']; S.authNotice = '';
          patchHeader(); renderStepper(); renderStage();
          showToast('Account created and verified!', 'success');
        } catch (e) {
          const msg = e.detail || e.message || 'Invalid verification code.';
          const m = msg.match(/(\d+)\s+attempts remaining/);
          if (m) S.suRemAttempts = Number(m[1]);
          S.authErr = msg;
          S.authBusy = false;
          renderLoginGateway();
        } finally { S.authBusy = false; }
      };

      ACTIONS.lp = async () => {
        const email = ($('auth-email-input')?.value ?? S.authEmail ?? '').trim();
        const pass = ($('auth-pass-input')?.value ?? S.authPass ?? '');
        S.authEmail = email; S.authPass = '';
        S.mktOpt = $('auth-mkt-opt') ? Boolean($('auth-mkt-opt').checked) : Boolean(S.mktOpt);
        S.authErr = ''; S.authNotice = '';
        if (!email || pass.length < 8) { S.authErr = 'Enter your email and password (min 8 characters).'; renderLoginGateway(); return; }
        S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.loginPassword(email, pass, S.mktOpt);
          S.otpStep = 2; S.authNotice = r.dev_otp ? `${r.message} (Dev OTP: ${r.dev_otp})` : r.message;
        } catch (e) { S.authErr = e.detail || e.message || 'Invalid email or password.'; }
        finally { S.authBusy = false; renderLoginGateway(); }
      };
      ACTIONS.ao = async () => {
        const email = ($('auth-email-input')?.value ?? S.authEmail ?? '').trim();
        S.authEmail = email; S.mktOpt = $('auth-mkt-opt') ? Boolean($('auth-mkt-opt').checked) : Boolean(S.mktOpt);
        S.authErr = ''; S.authNotice = '';
        if (!email) { S.authErr = 'Enter a valid email address.'; renderLoginGateway(); return; }
        S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.requestOtp(email, S.mktOpt);
          S.otpStep = 2; S.authNotice = r.dev_otp ? `${r.message} (Dev OTP: ${r.dev_otp})` : r.message;
        } catch (e) { S.authErr = e.detail || e.message || 'Failed to send OTP.'; }
        finally { S.authBusy = false; renderLoginGateway(); }
      };
      ACTIONS.vo = async () => {
        S.authPass = ''; S.suPass = '';
        const otp = ($('auth-otp-input')?.value ?? S.authOtp ?? '').trim();
        S.authOtp = otp; S.authErr = ''; S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.verifyOtp(S.authEmail, otp, Boolean(S.mktOpt));
          S.authUser = r.user; S.userId = r.user.user_id; S.otpStep = 1; S.authOtp = ''; S.authNotice = '';
          patchHeader(); renderStepper(); renderStage();
          showToast('Signed in via Email OTP', 'success');
        } catch (e) { S.authErr = e.detail || e.message || 'Invalid OTP.'; S.authBusy = false; renderLoginGateway(); }
        finally { S.authBusy = false; }
      };
      ACTIONS.ce = () => { S.otpStep = 1; S.authOtp = ''; S.authPass = ''; S.authErr = ''; S.authNotice = ''; renderLoginGateway(); };
      ACTIONS.lo = async () => {
        stopAuthTimers();
        stopTimer?.();
        S.authPass = ''; S.suPass = '';
        try { await api.logout(); } catch (_) {}
        resetSessionState?.();
        patchHeader(); renderStepper(); renderStage(); showToast('Logged out', 'info');
      };
      ACTIONS.da = async () => {
        if (!confirm('Delete your account and revoke all active sessions?')) return;
        try {
          await api.deleteAccount();
        } catch (e) {
          showToast(e?.detail || e?.message || 'Could not delete account.', 'error');
          return;
        }
        stopAuthTimers();
        stopTimer?.();
        S.authPass = ''; S.suPass = '';
        resetSessionState?.();
        patchHeader(); renderStepper(); renderStage(); showToast('Account deleted', 'info');
      };
    }
  };
})();
