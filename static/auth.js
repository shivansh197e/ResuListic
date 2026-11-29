/* Email + OTP Login Gateway & DPDP/GDPR Privacy Controls for ResuListic */
(function () {
  window.ResuAuth = {
    attachApi(api) {
      api.authMe = () => api.req('/api/auth/me', {}, 6000);
      api.requestOtp = (email, mkt) => api.post('/api/auth/request-otp', {
        email, marketing_opt_in: Boolean(mkt), consent_accepted: true
      }, 10000);
      api.verifyOtp = (email, otp, mkt) => api.post('/api/auth/verify-otp', {
        email, otp, marketing_opt_in: Boolean(mkt)
      }, 10000);
      api.logout = () => api.post('/api/auth/logout', {}, 6000);
      api.deleteAccount = () => api.req('/api/auth/account', { method: 'DELETE' }, 8000);
    },
    renderLoginGateway({ S, sm, stageHdr, tag, d, esc, lbl, bPri, bSec, I }) {
      const step2 = S.otpStep === 2;
      sm(`<section id="login-gateway" class="pnl w96 stk">${stageHdr('AUTH // EMAIL OTP', 'Sign In to ResuListic', I.alert(16), tag('COOKIE // CSRF'))}
${S.authErr ? d('err-b', esc(S.authErr)) : ''}${S.authNotice ? d('pnl m', esc(S.authNotice)) : ''}
${!step2 ? `<label for="auth-email-input">${lbl('Email Address')}</label>
<input id="auth-email-input" class="inp" type="email" autocomplete="email" placeholder="you@domain.com" value="${esc(S.authEmail || '')}">
<div class="pnl m">${lbl('Privacy Notice (DPDP / GDPR)')}<p class="mu">We collect your email solely for OTP authentication, session security, and assessment delivery. You can withdraw consent and delete your account anytime from the header.</p>
<label class="row"><input id="auth-mkt-opt" type="checkbox" ${S.mktOpt ? 'checked' : ''}><span>Optional: receive product updates (unchecked by default)</span></label></div>
<div class="row">${bPri('ao', S.authBusy ? 'Sending...' : 'Send 6-Digit OTP', S.authBusy ? 'disabled' : '')}</div>`
 : `<p class="mu">Enter the 6-digit code sent to <strong>${esc(S.authEmail || '')}</strong>.</p>
<label for="auth-otp-input">${lbl('6-Digit Verification Code')}</label>
<input id="auth-otp-input" class="inp" type="text" inputmode="numeric" maxlength="6" autocomplete="one-time-code" placeholder="000000" value="${esc(S.authOtp || '')}">
<div class="row">${bPri('vo', S.authBusy ? 'Verifying...' : 'Verify & Enter', S.authBusy ? 'disabled' : '')}${bSec('ao', 'Resend OTP')}${bSec('ce', 'Change Email')}</div>`}
</section>`);
    },
    bindActions(ACTIONS, ctx) {
      const { $, S, api, renderLoginGateway, patchHeader, renderStepper, renderStage, showToast } = ctx;
      ACTIONS.ao = async () => {
        const email = ($('auth-email-input')?.value ?? S.authEmail ?? '').trim();
        S.authEmail = email; S.mktOpt = Boolean($('auth-mkt-opt')?.checked); S.authErr = ''; S.authNotice = '';
        if (!email) { S.authErr = 'Enter a valid email address.'; renderLoginGateway(); return; }
        S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.requestOtp(email, S.mktOpt);
          S.otpStep = 2; S.authNotice = r.dev_otp ? `${r.message} (Dev OTP: ${r.dev_otp})` : r.message;
        } catch (e) { S.authErr = e.detail || e.message || 'Failed to send OTP.'; }
        finally { S.authBusy = false; renderLoginGateway(); }
      };
      ACTIONS.vo = async () => {
        const otp = ($('auth-otp-input')?.value ?? S.authOtp ?? '').trim();
        S.authOtp = otp; S.authErr = ''; S.authBusy = true; renderLoginGateway();
        try {
          const r = await api.verifyOtp(S.authEmail, otp, S.mktOpt);
          S.authUser = r.user; S.userId = r.user.user_id; S.otpStep = 1; S.authOtp = ''; S.authNotice = '';
          patchHeader(); renderStepper(); renderStage();
          showToast('Signed in via Email OTP', 'success');
        } catch (e) { S.authErr = e.detail || e.message || 'Invalid OTP.'; renderLoginGateway(); }
        finally { S.authBusy = false; }
      };
      ACTIONS.ce = () => { S.otpStep = 1; S.authOtp = ''; S.authErr = ''; S.authNotice = ''; renderLoginGateway(); };
      ACTIONS.lo = async () => {
        try { await api.logout(); } catch (_) {}
        S.authUser = null; S.otpStep = 1; patchHeader(); renderStage(); showToast('Logged out', 'info');
      };
      ACTIONS.da = async () => {
        if (!confirm('Delete your account and revoke all active sessions?')) return;
        try { await api.deleteAccount(); } catch (_) {}
        S.authUser = null; S.otpStep = 1; patchHeader(); renderStage(); showToast('Account deleted', 'info');
      };
    }
  };
})();
