import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  Briefcase,
  CheckCircle2,
  Database,
  Eye,
  EyeOff,
  Lock,
  Mail,
  Shield,
  ShieldCheck,
  Sparkles,
  User,
  UserPlus,
  Wrench,
  Zap,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, Modal } from '../components/UI';

const ROLE_OPTIONS = [
  {
    value: 'Admin',
    label: 'Admin',
    subtitle: 'Full system & users',
    icon: Shield,
    activeClass: 'border-violet-400 bg-violet-500/20 text-white shadow-glowPurple',
    iconClass: 'text-violet-300',
  },
  {
    value: 'Maintenance Manager',
    label: 'Maintenance Manager',
    subtitle: 'Ops, ML & schedules',
    icon: Briefcase,
    activeClass: 'border-cyan-400 bg-cyan-500/20 text-white shadow-glowCyan',
    iconClass: 'text-cyan-300',
  },
  {
    value: 'Technician',
    label: 'Technician',
    subtitle: 'Assigned tasks & logs',
    icon: Wrench,
    activeClass: 'border-blue-400 bg-blue-500/20 text-white',
    iconClass: 'text-blue-300',
  },
];

const EMAIL_REGEX = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

function validatePasswordStrength(pw) {
  if (!pw || pw.length < 8) return 'Password must be at least 8 characters long.';
  if (pw.length > 128) return 'Password must not exceed 128 characters.';
  if (pw.trim() !== pw) return 'Password cannot start or end with spaces.';
  if (!/[A-Z]/.test(pw)) return 'Password must include at least one uppercase letter.';
  if (!/[a-z]/.test(pw)) return 'Password must include at least one lowercase letter.';
  if (!/\d/.test(pw)) return 'Password must include at least one number.';
  return '';
}

export default function LoginPage({ initialMode = 'login' }) {
  const { login, register } = useAuth();
  const navigate = useNavigate();

  const [mode, setMode] = useState(initialMode); // 'login' | 'register'
  const [selectedRole, setSelectedRole] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showLoginPw, setShowLoginPw] = useState(false);
  const [error, setError] = useState('');
  const [successMsg, setSuccessMsg] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // Registration state
  const [regName, setRegName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regRole, setRegRole] = useState('');
  const [regPw, setRegPw] = useState('');
  const [regConfirmPw, setRegConfirmPw] = useState('');
  const [showRegPw, setShowRegPw] = useState(false);
  const [showRegConfirmPw, setShowRegConfirmPw] = useState(false);

  // Forgot/Reset Password Modal
  const [resetOpen, setResetOpen] = useState(false);
  const [resetStep, setResetStep] = useState('request'); // request | notice | confirm | done
  const [resetEmail, setResetEmail] = useState('');
  const [resetRole, setResetRole] = useState('');
  const [resetToken, setResetToken] = useState('');
  const [resetNewPw, setResetNewPw] = useState('');
  const [showResetPw, setShowResetPw] = useState(false);
  const [resetMsg, setResetMsg] = useState('');
  const [resetErr, setResetErr] = useState('');
  const [resetLoading, setResetLoading] = useState(false);

  useEffect(() => {
    setMode(initialMode);
    setError('');
  }, [initialMode]);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setError('');
    setSuccessMsg('');
    navigate(nextMode === 'register' ? '/register' : '/login', { replace: true });
  };

  const handleLoginSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');

    if (!selectedRole) {
      setError('Please select your role (Admin, Maintenance Manager, or Technician) before signing in.');
      return;
    }
    const trimmedEmail = email.trim().toLowerCase();
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }
    if (!password) {
      setError('Password is required.');
      return;
    }

    setSubmitting(true);
    try {
      await login(trimmedEmail, password, selectedRole);
      navigate('/', { replace: true });
    } catch (err) {
      setError(err.message || 'Unable to sign in');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegisterSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSuccessMsg('');

    const trimmedName = regName.trim();
    const trimmedEmail = regEmail.trim().toLowerCase();
    if (!regRole) {
      setError('Please select a role (Admin, Maintenance Manager, or Technician) before creating an account.');
      return;
    }
    if (trimmedName.length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    if (!EMAIL_REGEX.test(trimmedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }
    const pwErr = validatePasswordStrength(regPw);
    if (pwErr) {
      setError(pwErr);
      return;
    }
    if (regPw !== regConfirmPw) {
      setError('Password and Confirm Password do not match.');
      return;
    }

    setSubmitting(true);
    try {
      const chosenRole = regRole;
      const res = await register({
        full_name: trimmedName,
        email: trimmedEmail,
        selected_role: chosenRole,
        password: regPw,
        confirm_password: regConfirmPw,
      });
      setRegName('');
      setRegEmail('');
      setRegRole('');
      setRegPw('');
      setRegConfirmPw('');
      setEmail(trimmedEmail);
      setPassword('');
      setSelectedRole(res?.user?.role_name || chosenRole);
      setMode('login');
      navigate('/login', { replace: true });
      setSuccessMsg(res.message || `Account created successfully with the ${chosenRole} role. Please sign in.`);
    } catch (err) {
      setError(err.message || 'Unable to create account');
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgotRequest = async (e) => {
    e.preventDefault();
    setResetErr('');
    setResetMsg('');
    const trimmed = resetEmail.trim().toLowerCase();
    if (!EMAIL_REGEX.test(trimmed)) {
      setResetErr('Please enter a valid registered email address.');
      return;
    }

    setResetLoading(true);
    try {
      const data = await apiRequest('/auth/forgot-password', {
        method: 'POST',
        body: { email: trimmed, ...(resetRole ? { selected_role: resetRole } : {}) },
      });
      setResetMsg(data.message);
      if (data.email_sent) {
        setResetStep('confirm');
      } else if (data.dev_reset_token) {
        setResetToken(data.dev_reset_token);
        setResetStep('confirm');
      } else {
        setResetStep('notice');
      }
    } catch (err) {
      setResetErr(err.message);
    } finally {
      setResetLoading(false);
    }
  };

  const handleForgotConfirm = async (e) => {
    e.preventDefault();
    setResetErr('');
    const pwErr = validatePasswordStrength(resetNewPw);
    if (pwErr) {
      setResetErr(pwErr);
      return;
    }
    setResetLoading(true);
    try {
      const data = await apiRequest('/auth/reset-password', {
        method: 'POST',
        body: { token: resetToken.trim(), new_password: resetNewPw },
      });
      setResetMsg(data.message);
      setResetStep('done');
    } catch (err) {
      setResetErr(err.message);
    } finally {
      setResetLoading(false);
    }
  };

  const openReset = () => {
    setResetOpen(true);
    setResetStep('request');
    setResetEmail(email);
    setResetRole(selectedRole || '');
    setResetToken('');
    setResetNewPw('');
    setShowResetPw(false);
    setResetMsg('');
    setResetErr('');
  };

  return (
    <div className="flex min-h-screen items-center justify-center p-4 sm:p-8">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-3xl border border-navy-700/80 bg-navy-900/90 shadow-2xl lg:grid-cols-12">
        {/* Left Brand Showcase */}
        <div className="relative flex flex-col justify-between overflow-hidden border-b border-navy-700/70 bg-gradient-to-br from-[#12163A] via-[#0F1733] to-[#1D1040] p-8 sm:p-10 lg:col-span-6 lg:border-b-0 lg:border-r">
          <div className="pointer-events-none absolute -left-24 -top-24 h-72 w-72 rounded-full bg-violet-600/25 blur-3xl" />
          <div className="pointer-events-none absolute -bottom-24 -right-24 h-72 w-72 rounded-full bg-cyan-500/15 blur-3xl" />

          <div className="relative z-10">
            <div className="inline-flex items-center gap-2 rounded-full border border-violet-400/35 bg-violet-500/15 px-3 py-1 text-xs font-semibold text-violet-200">
              <Sparkles className="h-3.5 w-3.5" />
              Project ML-10 • Month 2 Mini Project
            </div>

            <div className="mt-6 flex items-center gap-3.5">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-purple-grad shadow-glowPurple">
                <Activity className="h-6 w-6 text-white" />
              </div>
              <div>
                <h1 className="text-2xl font-extrabold tracking-tight text-white">
                  Workshop Machine Failure Forecaster
                </h1>
                <p className="text-xs uppercase tracking-widest text-violet-300">
                  Industrial Predictive Maintenance
                </p>
              </div>
            </div>

            <p className="mt-6 text-sm leading-relaxed text-slate-300">
              Analyze genuine high-frequency accelerometer signals from the NASA IMS Bearing Test-to-Failure dataset.
              Detect abnormal vibration signatures early, rank maintenance priorities, and adapt inspection schedules to live technician capacity.
            </p>
          </div>

          <div className="relative z-10 mt-8 space-y-3">
            {[
              { icon: Database, title: 'Strict Real-Data Provenance', desc: 'Zero synthetic sensors — unavailable fields stored honestly as NULL.' },
              { icon: Zap, title: 'Leakage-Free ML Comparison', desc: 'Isolation Forest, Random Forest, Gradient Boosting & Baseline evaluated across held-out experiments.' },
              { icon: ShieldCheck, title: 'Backend-Enforced RBAC', desc: 'Admin, Maintenance Manager & Technician roles secured with hashed passwords & JWT.' },
            ].map((feat) => (
              <div key={feat.title} className="flex items-start gap-3 rounded-xl border border-navy-700/70 bg-navy-900/55 p-3">
                <feat.icon className="mt-0.5 h-4.5 w-4.5 shrink-0 text-cyan-400" />
                <div>
                  <p className="text-xs font-semibold text-white">{feat.title}</p>
                  <p className="text-xs text-slate-400">{feat.desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Right Auth Panel */}
        <div className="flex flex-col justify-center p-8 sm:p-10 lg:col-span-6">
          {/* Login / Register Mode Switcher */}
          <div className="mb-6 grid grid-cols-2 gap-2 rounded-2xl border border-navy-700/80 bg-navy-950/70 p-1.5">
            <button
              type="button"
              onClick={() => switchMode('login')}
              className={`rounded-xl py-2 text-sm font-semibold transition ${
                mode === 'login' ? 'bg-purple-grad text-white shadow-glowPurple' : 'text-slate-400 hover:text-white'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode('register')}
              className={`inline-flex items-center justify-center gap-1.5 rounded-xl py-2 text-sm font-semibold transition ${
                mode === 'register' ? 'bg-purple-grad text-white shadow-glowPurple' : 'text-slate-400 hover:text-white'
              }`}
            >
              <UserPlus className="h-4 w-4" />
              Create Account
            </button>
          </div>

          {mode === 'login' ? (
            <>
              <h2 className="text-2xl font-bold text-white">Sign in to Command Center</h2>
              <p className="mt-1 text-sm text-slate-400">Select your account role and enter your credentials.</p>

              <form onSubmit={handleLoginSubmit} noValidate className="mt-5 space-y-4">
                {successMsg && (
                  <div className="flex items-start gap-2.5 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-cyan-300" />
                    <span>{successMsg}</span>
                  </div>
                )}
                <ErrorBanner message={error} />

                {/* Role Selection Section */}
                <div>
                  <span className="label-dark">Select Role *</span>
                  <div className="grid grid-cols-3 gap-2.5" role="radiogroup" aria-label="Select Role">
                    {ROLE_OPTIONS.map((opt) => {
                      const Icon = opt.icon;
                      const isSelected = selectedRole === opt.value;
                      return (
                        <button
                          key={opt.value}
                          type="button"
                          role="radio"
                          aria-checked={isSelected}
                          onClick={() => {
                            setSelectedRole(opt.value);
                            if (error) setError('');
                          }}
                          className={`flex flex-col items-center rounded-xl border px-2.5 py-3 text-center transition ${
                            isSelected
                              ? opt.activeClass
                              : 'border-navy-700 bg-navy-900/70 text-slate-300 hover:border-navy-600 hover:bg-navy-800/80 hover:text-white'
                          }`}
                        >
                          <Icon className={`h-4.5 w-4.5 ${isSelected ? 'text-white' : opt.iconClass}`} />
                          <span className="mt-1.5 text-xs font-bold">{opt.label}</span>
                          <span className="mt-0.5 text-[10px] leading-tight text-slate-400">{opt.subtitle}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label htmlFor="login-email" className="label-dark">Email Address</label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="login-email"
                      type="email"
                      autoComplete="email"
                      required
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="input-dark pl-10"
                    />
                  </div>
                </div>

                <div>
                  <div className="mb-1.5 flex items-center justify-between">
                    <label htmlFor="login-password" className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                      Password
                    </label>
                    <button
                      type="button"
                      onClick={openReset}
                      className="text-xs font-semibold text-violet-300 transition hover:text-violet-200"
                    >
                      Forgot password?
                    </button>
                  </div>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="login-password"
                      type={showLoginPw ? 'text' : 'password'}
                      autoComplete="current-password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="input-dark pl-10 pr-10"
                    />
                    <button
                      type="button"
                      onClick={() => setShowLoginPw((v) => !v)}
                      aria-label={showLoginPw ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-2.5 rounded-lg p-0.5 text-slate-400 hover:text-white"
                    >
                      {showLoginPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
                  {submitting ? 'Authenticating...' : 'Sign In'}
                </button>
              </form>

              <p className="mt-6 text-center text-xs text-slate-400">
                New user?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('register')}
                  className="font-semibold text-violet-300 hover:text-violet-200"
                >
                  Create an account
                </button>
              </p>
            </>
          ) : (
            <>
              <h2 className="text-2xl font-bold text-white">Create Account</h2>
              <p className="mt-1 text-sm text-slate-400">
                Select your role and register your account to access the Workshop Machine Failure Forecaster.
              </p>

              <form onSubmit={handleRegisterSubmit} noValidate className="mt-5 space-y-4">
                <ErrorBanner message={error} />

                <div>
                  <span className="label-dark">Select Role *</span>
                  <div className="grid grid-cols-3 gap-2.5" role="radiogroup" aria-label="Select Registration Role">
                    {ROLE_OPTIONS.map((opt) => {
                      const Icon = opt.icon;
                      const isSelected = regRole === opt.value;
                      return (
                        <button
                          key={opt.value}
                          type="button"
                          role="radio"
                          aria-checked={isSelected}
                          onClick={() => {
                            setRegRole(opt.value);
                            if (error) setError('');
                          }}
                          className={`flex flex-col items-center rounded-xl border px-2.5 py-3 text-center transition ${
                            isSelected
                              ? opt.activeClass
                              : 'border-navy-700 bg-navy-900/70 text-slate-300 hover:border-navy-600 hover:bg-navy-800/80 hover:text-white'
                          }`}
                        >
                          <Icon className={`h-4.5 w-4.5 ${isSelected ? 'text-white' : opt.iconClass}`} />
                          <span className="mt-1.5 text-xs font-bold leading-tight">{opt.label}</span>
                          <span className="mt-0.5 text-[10px] leading-tight text-slate-400">{opt.subtitle}</span>
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-400">
                    Choose <strong className="text-white">Admin</strong>, <strong className="text-white">Maintenance Manager</strong>, or <strong className="text-white">Technician</strong>. Technician accounts automatically receive a linked technician profile.
                  </p>
                </div>

                <div>
                  <label htmlFor="reg-name" className="label-dark">Full Name</label>
                  <div className="relative">
                    <User className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="reg-name"
                      type="text"
                      autoComplete="name"
                      required
                      value={regName}
                      onChange={(e) => setRegName(e.target.value)}
                      placeholder="Your full name"
                      className="input-dark pl-10"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="reg-email" className="label-dark">Email Address</label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="reg-email"
                      type="email"
                      autoComplete="email"
                      required
                      value={regEmail}
                      onChange={(e) => setRegEmail(e.target.value)}
                      placeholder="you@example.com"
                      className="input-dark pl-10"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="reg-password" className="label-dark">Password</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="reg-password"
                      type={showRegPw ? 'text' : 'password'}
                      autoComplete="new-password"
                      required
                      value={regPw}
                      onChange={(e) => setRegPw(e.target.value)}
                      placeholder="Min 8 chars, upper, lower & number"
                      className="input-dark pl-10 pr-10"
                    />
                    <button
                      type="button"
                      onClick={() => setShowRegPw((v) => !v)}
                      aria-label={showRegPw ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-2.5 rounded-lg p-0.5 text-slate-400 hover:text-white"
                    >
                      {showRegPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    Must be 8+ characters with uppercase, lowercase, and at least one digit.
                  </p>
                </div>

                <div>
                  <label htmlFor="reg-confirm-password" className="label-dark">Confirm Password</label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-slate-500" />
                    <input
                      id="reg-confirm-password"
                      type={showRegConfirmPw ? 'text' : 'password'}
                      autoComplete="new-password"
                      required
                      value={regConfirmPw}
                      onChange={(e) => setRegConfirmPw(e.target.value)}
                      placeholder="Re-enter password"
                      className="input-dark pl-10 pr-10"
                    />
                    <button
                      type="button"
                      onClick={() => setShowRegConfirmPw((v) => !v)}
                      aria-label={showRegConfirmPw ? 'Hide confirm password' : 'Show confirm password'}
                      className="absolute right-3 top-2.5 rounded-lg p-0.5 text-slate-400 hover:text-white"
                    >
                      {showRegConfirmPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  </div>
                </div>

                <button type="submit" disabled={submitting} className="btn-primary w-full py-3">
                  {submitting ? 'Creating Account...' : 'Create Account'}
                </button>
              </form>

              <p className="mt-6 text-center text-xs text-slate-400">
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('login')}
                  className="font-semibold text-violet-300 hover:text-violet-200"
                >
                  Sign In
                </button>
              </p>
            </>
          )}
        </div>
      </div>

      {/* Forgot Password Workflow Modal */}
      <Modal open={resetOpen} onClose={() => setResetOpen(false)} title="Reset Account Password">
        {resetStep === 'request' && (
          <form onSubmit={handleForgotRequest} className="space-y-4">
            <p className="text-sm text-slate-300">
              Enter your registered email address to request a one-time password reset token (valid for 30 minutes).
            </p>
            <ErrorBanner message={resetErr} />
            <div>
              <label htmlFor="reset-email" className="label-dark">Email Address</label>
              <input
                id="reset-email"
                type="email"
                required
                value={resetEmail}
                onChange={(e) => setResetEmail(e.target.value)}
                className="input-dark"
                placeholder="you@example.com"
              />
            </div>
            <div>
              <label htmlFor="reset-role" className="label-dark">Account Role</label>
              <select
                id="reset-role"
                value={resetRole}
                onChange={(e) => setResetRole(e.target.value)}
                className="input-dark"
              >
                <option value="">Select role (recommended if email has multiple roles)</option>
                <option value="Admin">Admin</option>
                <option value="Maintenance Manager">Maintenance Manager</option>
                <option value="Technician">Technician</option>
              </select>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setResetOpen(false)} className="btn-secondary">Cancel</button>
              <button type="submit" disabled={resetLoading} className="btn-primary">
                {resetLoading ? 'Checking...' : 'Request Reset'}
              </button>
            </div>
          </form>
        )}

        {resetStep === 'notice' && (
          <div className="space-y-4">
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-100">
              {resetMsg}
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setResetOpen(false)} className="btn-secondary">Close</button>
              <button type="button" onClick={() => setResetStep('confirm')} className="btn-primary">
                I Have a Reset Token
              </button>
            </div>
          </div>
        )}

        {resetStep === 'confirm' && (
          <form onSubmit={handleForgotConfirm} className="space-y-4">
            {resetMsg && (
              <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-3 text-xs text-cyan-200">
                {resetMsg}
              </div>
            )}
            <ErrorBanner message={resetErr} />
            <div>
              <label htmlFor="reset-token" className="label-dark">One-Time Reset Token</label>
              <input
                id="reset-token"
                required
                value={resetToken}
                onChange={(e) => setResetToken(e.target.value)}
                className="input-dark font-mono text-xs"
              />
            </div>
            <div>
              <label htmlFor="reset-new-pw" className="label-dark">New Password</label>
              <div className="relative">
                <input
                  id="reset-new-pw"
                  type={showResetPw ? 'text' : 'password'}
                  minLength={8}
                  required
                  value={resetNewPw}
                  onChange={(e) => setResetNewPw(e.target.value)}
                  className="input-dark pr-10"
                  placeholder="Min 8 chars, upper, lower & number"
                />
                <button
                  type="button"
                  onClick={() => setShowResetPw((v) => !v)}
                  aria-label={showResetPw ? 'Hide new password' : 'Show new password'}
                  className="absolute right-3 top-2.5 rounded-lg p-0.5 text-slate-400 hover:text-white"
                >
                  {showResetPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button type="button" onClick={() => setResetOpen(false)} className="btn-secondary">Cancel</button>
              <button type="submit" disabled={resetLoading} className="btn-primary">
                {resetLoading ? 'Updating...' : 'Reset Password'}
              </button>
            </div>
          </form>
        )}

        {resetStep === 'done' && (
          <div className="space-y-4">
            <div className="rounded-xl border border-cyan-500/40 bg-cyan-500/10 p-4 text-sm text-cyan-100">
              {resetMsg}
            </div>
            <div className="flex justify-end">
              <button onClick={() => setResetOpen(false)} className="btn-primary">Back to Sign In</button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
