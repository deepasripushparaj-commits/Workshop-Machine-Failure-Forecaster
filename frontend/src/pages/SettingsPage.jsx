import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  Database,
  Eye,
  EyeOff,
  Lock,
  Plus,
  RefreshCw,
  ScrollText,
  User,
  Users,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, LoadingState, Modal } from '../components/UI';

export default function SettingsPage() {
  const { user, refreshUser, hasRole } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const isAdmin = hasRole('Admin');
  const isManagerOrAdmin = hasRole('Admin', 'Maintenance Manager');

  const tabs = [
    { key: 'profile', label: 'Profile & Security', icon: User },
    ...(isManagerOrAdmin ? [{ key: 'datasets', label: 'Dataset Information', icon: Database }] : []),
    ...(isAdmin ? [{ key: 'users', label: 'Users & Roles', icon: Users }] : []),
    ...(isAdmin ? [{ key: 'audit', label: 'Audit Logs & System', icon: ScrollText }] : []),
  ];

  const requestedTab = searchParams.get('tab') || 'profile';
  const tab = tabs.some((t) => t.key === requestedTab) ? requestedTab : 'profile';
  const setTab = (key) => setSearchParams({ tab: key });
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  // Profile
  const [profile, setProfile] = useState({
    full_name: user?.full_name || '',
    job_title: user?.job_title || '',
    phone: user?.phone || '',
    notify_email: Boolean(user?.notify_email),
    notify_critical_alerts: Boolean(user?.notify_critical_alerts),
    notify_anomaly_alerts: Boolean(user?.notify_anomaly_alerts),
  });
  const [pwForm, setPwForm] = useState({ current_password: '', new_password: '', confirm_password: '' });

  // Admin & System data
  const [users, setUsers] = useState([]);
  const [roles, setRoles] = useState([]);
  const [datasets, setDatasets] = useState([]);
  const [sysInfo, setSysInfo] = useState(null);
  const [auditLogs, setAuditLogs] = useState([]);
  const [reloadingDs, setReloadingDs] = useState(false);

  // New User Modal
  const [userModal, setUserModal] = useState(false);
  const [userModalErr, setUserModalErr] = useState('');
  const [showNewUserPw, setShowNewUserPw] = useState(false);
  const [newUser, setNewUser] = useState({ full_name: '', email: '', password: '', role_id: '', job_title: '' });

  useEffect(() => {
    if (user) {
      setProfile({
        full_name: user.full_name || '',
        job_title: user.job_title || '',
        phone: user.phone || '',
        notify_email: Boolean(user.notify_email),
        notify_critical_alerts: Boolean(user.notify_critical_alerts),
        notify_anomaly_alerts: Boolean(user.notify_anomaly_alerts),
      });
    }
  }, [user]);

  const loadTabData = async (active) => {
    setError('');
    setLoading(true);
    try {
      if (active === 'datasets' && isManagerOrAdmin) {
        const [dRes, sRes] = await Promise.all([apiRequest('/datasets'), apiRequest('/system/info')]);
        setDatasets(dRes.datasets || []);
        setSysInfo(sRes);
      } else if (active === 'users' && isAdmin) {
        const [uRes, rRes] = await Promise.all([apiRequest('/users'), apiRequest('/roles')]);
        setUsers(uRes.users || []);
        setRoles(rRes.roles || []);
      } else if (active === 'audit' && isAdmin) {
        const [aRes, sRes] = await Promise.all([apiRequest('/audit-logs?limit=80'), apiRequest('/system/info')]);
        setAuditLogs(aRes.audit_logs || []);
        setSysInfo(sRes);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setNotice('');
    setError('');
    if (tab !== 'profile') loadTabData(tab);
  }, [tab, isAdmin, isManagerOrAdmin]);

  const saveProfile = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      await apiRequest('/auth/profile', { method: 'PUT', body: profile });
      await refreshUser();
      setNotice('Profile and notification preferences updated.');
    } catch (err) {
      setError(err.message);
    }
  };

  const changePassword = async (e) => {
    e.preventDefault();
    setError('');
    setNotice('');
    if (pwForm.new_password !== pwForm.confirm_password) {
      setError('New password and confirmation do not match.');
      return;
    }
    try {
      await apiRequest('/auth/change-password', {
        method: 'POST',
        body: { current_password: pwForm.current_password, new_password: pwForm.new_password },
      });
      setPwForm({ current_password: '', new_password: '', confirm_password: '' });
      setNotice('Password changed securely.');
    } catch (err) {
      setError(err.message);
    }
  };

  const createUser = async (e) => {
    e.preventDefault();
    setError('');
    setUserModalErr('');
    try {
      const res = await apiRequest('/users', { method: 'POST', body: { ...newUser, role_id: Number(newUser.role_id) } });
      setUserModal(false);
      setNewUser({ full_name: '', email: '', password: '', role_id: roles[0]?.id || '', job_title: '' });
      setNotice(
        res.technician?.employee_code
          ? `User account created and technician profile ${res.technician.employee_code} linked automatically.`
          : 'User account created.'
      );
      await loadTabData('users');
    } catch (err) {
      setUserModalErr(err.message);
    }
  };

  const toggleUserActive = async (u) => {
    try {
      await apiRequest(`/users/${u.id}`, { method: 'PUT', body: { is_active: !u.is_active } });
      await loadTabData('users');
    } catch (err) {
      setError(err.message);
    }
  };

  const updateUserRole = async (u, role_id) => {
    try {
      await apiRequest(`/users/${u.id}`, { method: 'PUT', body: { role_id: Number(role_id) } });
      setNotice(`Role updated for ${u.email}.`);
      await loadTabData('users');
    } catch (err) {
      setError(err.message);
    }
  };

  const handleReloadDatasets = async () => {
    setReloadingDs(true);
    setError('');
    setNotice('');
    try {
      const res = await apiRequest('/datasets/reload', { method: 'POST' });
      setNotice(res.message);
      await loadTabData('datasets');
    } catch (err) {
      setError(err.message);
    } finally {
      setReloadingDs(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">
          {isManagerOrAdmin ? 'Settings & Administration' : 'Profile & Security'}
        </h2>
        <p className="mt-0.5 text-sm text-slate-400">
          {isManagerOrAdmin
            ? 'Manage your profile, notification preferences, NASA IMS dataset provenance, and role permissions.'
            : 'Manage your account profile, notification preferences, and password.'}
        </p>
      </div>

      <div className="flex flex-wrap gap-2 border-b border-navy-700/70 pb-3">
        {tabs.map((t) => {
          const Icon = t.icon;
          return (
            <button
              key={t.key}
              onClick={() => {
                setTab(t.key);
                setNotice('');
                setError('');
              }}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition ${
                tab === t.key ? 'bg-purple-grad text-white shadow-glowPurple' : 'border border-navy-700 bg-navy-800/80 text-slate-300 hover:text-white'
              }`}
            >
              <Icon className="h-4 w-4" />
              {t.label}
            </button>
          );
        })}
      </div>

      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}
      <ErrorBanner message={error} />

      {/* Tab: Profile & Password */}
      {tab === 'profile' && (
        <div className="grid gap-6 xl:grid-cols-2">
          <form onSubmit={saveProfile} className="card space-y-4 p-6">
            <h3 className="flex items-center gap-2 text-lg font-bold text-white">
              <User className="h-5 w-5 text-violet-400" /> Account Profile &amp; Notifications
            </h3>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="label-dark">Full Name</label>
                <input required className="input-dark" value={profile.full_name} onChange={(e) => setProfile({ ...profile, full_name: e.target.value })} />
              </div>
              <div>
                <label className="label-dark">Job Title</label>
                <input className="input-dark" value={profile.job_title} onChange={(e) => setProfile({ ...profile, job_title: e.target.value })} />
              </div>
              <div>
                <label className="label-dark">Email (read-only)</label>
                <input disabled className="input-dark opacity-70" value={user?.email || ''} />
              </div>
              <div>
                <label className="label-dark">Phone</label>
                <input className="input-dark" value={profile.phone} onChange={(e) => setProfile({ ...profile, phone: e.target.value })} />
              </div>
            </div>
            <div className="space-y-2 rounded-xl border border-navy-700/70 bg-navy-900/60 p-4 text-sm text-slate-200">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Notification Preferences</p>
              <label className="flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-violet-500" checked={profile.notify_email} onChange={(e) => setProfile({ ...profile, notify_email: e.target.checked })} /> Email notifications</label>
              <label className="flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-violet-500" checked={profile.notify_critical_alerts} onChange={(e) => setProfile({ ...profile, notify_critical_alerts: e.target.checked })} /> Critical risk alerts</label>
              <label className="flex items-center gap-2"><input type="checkbox" className="h-4 w-4 accent-violet-500" checked={profile.notify_anomaly_alerts} onChange={(e) => setProfile({ ...profile, notify_anomaly_alerts: e.target.checked })} /> Anomaly detection alerts</label>
            </div>
            <button type="submit" className="btn-primary">Save Profile</button>
          </form>

          <form onSubmit={changePassword} className="card space-y-4 p-6">
            <h3 className="flex items-center gap-2 text-lg font-bold text-white">
              <Lock className="h-5 w-5 text-cyan-400" /> Change Password
            </h3>
            <div>
              <label className="label-dark">Current Password</label>
              <input type="password" required className="input-dark" value={pwForm.current_password} onChange={(e) => setPwForm({ ...pwForm, current_password: e.target.value })} />
            </div>
            <div>
              <label className="label-dark">New Password (min 8 chars)</label>
              <input type="password" required minLength={8} className="input-dark" value={pwForm.new_password} onChange={(e) => setPwForm({ ...pwForm, new_password: e.target.value })} />
            </div>
            <div>
              <label className="label-dark">Confirm New Password</label>
              <input type="password" required minLength={8} className="input-dark" value={pwForm.confirm_password} onChange={(e) => setPwForm({ ...pwForm, confirm_password: e.target.value })} />
            </div>
            <button type="submit" className="btn-primary">Update Password</button>
          </form>
        </div>
      )}

      {/* Tab: Datasets */}
      {tab === 'datasets' && (
        loading ? <LoadingState label="Loading dataset provenance..." /> : (
          <div className="space-y-5">
            {isAdmin && (
              <div className="flex justify-end">
                <button onClick={handleReloadDatasets} disabled={reloadingDs} className="btn-primary">
                  <RefreshCw className={`h-4 w-4 ${reloadingDs ? 'animate-spin' : ''}`} />
                  {reloadingDs ? 'Reloading NASA Data...' : 'Reload Processed CSVs into MySQL'}
                </button>
              </div>
            )}

            {sysInfo && (
              <div className="card grid gap-3 p-5 sm:grid-cols-3 lg:grid-cols-6">
                {Object.entries(sysInfo.counts || {}).map(([k, v]) => (
                  <div key={k} className="rounded-xl bg-navy-900/75 p-3 text-center">
                    <p className="text-[11px] uppercase tracking-wider text-slate-400">{k.replace('_', ' ')}</p>
                    <p className="tabular mt-1 text-xl font-bold text-cyan-300">{Number(v).toLocaleString()}</p>
                  </div>
                ))}
              </div>
            )}

            {datasets.length === 0 ? (
              <div className="card py-12 text-center text-sm text-slate-400">No dataset import records yet.</div>
            ) : (
              datasets.map((ds) => (
                <div key={ds.id} className="card space-y-3 p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h4 className="text-lg font-bold text-white">{ds.dataset_name}</h4>
                      <p className="font-mono text-xs text-violet-300">{ds.source_archive} → {ds.extracted_subdir}</p>
                    </div>
                    <span className="rounded-full border border-cyan-400/40 bg-cyan-500/15 px-3 py-0.5 text-xs font-semibold uppercase text-cyan-200">{ds.status}</span>
                  </div>
                  <div className="grid gap-2 text-xs sm:grid-cols-4">
                    <div className="rounded bg-navy-900/75 p-2.5"><span className="text-slate-400">Files Processed</span><p className="tabular font-bold text-white">{ds.processed_files} / {ds.discovered_files} (README: {ds.expected_files})</p></div>
                    <div className="rounded bg-navy-900/75 p-2.5"><span className="text-slate-400">Shape</span><p className="tabular font-bold text-white">{ds.samples_per_file} × {ds.channels_per_file} ch</p></div>
                    <div className="rounded bg-navy-900/75 p-2.5"><span className="text-slate-400">Sampling Rate</span><p className="tabular font-bold text-cyan-300">{ds.sampling_rate_hz} Hz</p></div>
                    <div className="rounded bg-navy-900/75 p-2.5"><span className="text-slate-400">Span</span><p className="font-mono text-[11px] text-slate-200">{ds.first_timestamp} → {ds.last_timestamp}</p></div>
                  </div>
                  {Array.isArray(ds.discrepancies_json) && ds.discrepancies_json.length > 0 && (
                    <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-100">
                      <p className="mb-1 font-bold text-amber-300">Verified Archive Discrepancies &amp; Notes:</p>
                      <ul className="list-disc space-y-0.5 pl-4">{ds.discrepancies_json.map((d, i) => <li key={i}>{d}</li>)}</ul>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )
      )}

      {/* Tab: Users & Roles (Admin) */}
      {tab === 'users' && isAdmin && (
        loading ? <LoadingState label="Loading users..." /> : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-slate-400">
                Create or authorize Admin &amp; Manager accounts here. Technician accounts automatically link to a technician profile; assign their machines under{' '}
                <Link to="/maintenance?tab=schedules" className="font-semibold text-cyan-300 hover:text-cyan-200">
                  Maintenance → Inspection Schedules
                </Link>.
              </p>
              <button
                onClick={() => {
                  setUserModalErr('');
                  setShowNewUserPw(false);
                  setNewUser({ full_name: '', email: '', password: '', role_id: roles[0]?.id || '', job_title: '' });
                  setUserModal(true);
                }}
                className="btn-primary shrink-0"
              >
                <Plus className="h-4 w-4" /> Create User
              </button>
            </div>
            <div className="card overflow-hidden">
              <div className="table-scroll">
                <table className="w-full min-w-[780px]">
                  <thead><tr className="bg-navy-900/60"><th className="th-dark">Name / Email</th><th className="th-dark">Role</th><th className="th-dark">Tech Profile</th><th className="th-dark">Status</th><th className="th-dark">Last Login</th><th className="th-dark text-right">Action</th></tr></thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.id}>
                        <td className="td-dark"><p className="font-semibold text-white">{u.full_name}</p><p className="text-xs text-slate-400">{u.email}</p></td>
                        <td className="td-dark">
                          <select
                            className="input-dark w-auto py-1 text-xs disabled:opacity-60"
                            disabled={u.id === user?.id}
                            title={u.id === user?.id ? 'You cannot remove the Admin role from your own active account' : 'Change account role'}
                            value={u.role_id}
                            onChange={(e) => updateUserRole(u, e.target.value)}
                          >
                            {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                          </select>
                        </td>
                        <td className="td-dark text-xs">
                          {u.technician_code ? (
                            <div className="flex items-center gap-2">
                              <span className="rounded-md border border-violet-400/40 bg-violet-500/15 px-2 py-0.5 font-mono font-semibold text-violet-200">
                                {u.technician_code}
                              </span>
                              <Link to="/maintenance?tab=schedules" className="text-[11px] font-semibold text-cyan-300 hover:text-cyan-200">
                                Assign
                              </Link>
                            </div>
                          ) : u.role_name === 'Technician' ? (
                            <span className="text-amber-300">Auto-links on login</span>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>
                        <td className="td-dark text-xs">{u.is_active ? <span className="text-cyan-300 font-semibold">Active</span> : <span className="text-red-300 font-semibold">Inactive</span>}</td>
                        <td className="td-dark font-mono text-xs text-slate-400">{u.last_login_at || 'Never'}</td>
                        <td className="td-dark text-right">
                          {u.id !== user?.id && (
                            <button onClick={() => toggleUserActive(u)} className={u.is_active ? 'btn-danger py-1 text-xs' : 'btn-secondary py-1 text-xs'}>
                              {u.is_active ? 'Deactivate' : 'Activate'}
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )
      )}

      {/* Tab: Audit Logs */}
      {tab === 'audit' && isAdmin && (
        loading ? <LoadingState label="Loading audit logs..." /> : (
          <div className="space-y-4">
            {sysInfo && (
              <div className="card p-4 text-xs text-slate-300">
                <strong className="text-white">System:</strong> {sysInfo.database_status} • Model bundle: <span className={sysInfo.model_bundle_loaded ? 'text-cyan-300' : 'text-red-300'}>{sysInfo.model_bundle_loaded ? 'Loaded' : 'Missing'}</span>
              </div>
            )}
            <div className="card overflow-hidden">
              <div className="table-scroll">
                <table className="w-full min-w-[740px]">
                  <thead><tr className="bg-navy-900/60"><th className="th-dark">Time</th><th className="th-dark">User</th><th className="th-dark">Action</th><th className="th-dark">Entity</th><th className="th-dark">IP</th></tr></thead>
                  <tbody>
                    {auditLogs.map((al) => (
                      <tr key={al.id}>
                        <td className="td-dark font-mono text-xs text-slate-400">{al.created_at}</td>
                        <td className="td-dark text-xs text-slate-200">{al.user_email || `User #${al.user_id || 'sys'}`}</td>
                        <td className="td-dark font-mono text-xs text-violet-300">{al.action}</td>
                        <td className="td-dark text-xs text-slate-300">{al.entity_type} {al.entity_id ? `#${al.entity_id}` : ''}</td>
                        <td className="td-dark font-mono text-xs text-slate-500">{al.ip_address || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )
      )}

      <Modal open={userModal} onClose={() => setUserModal(false)} title="Create User Account">
        <form onSubmit={createUser} className="space-y-4">
          <ErrorBanner message={userModalErr} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div><label className="label-dark">Full Name *</label><input required className="input-dark" value={newUser.full_name} onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })} placeholder="Full name" /></div>
            <div><label className="label-dark">Email *</label><input type="email" required className="input-dark" value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} placeholder="user@company.com" /></div>
            <div>
              <label className="label-dark">Password (min 8) *</label>
              <div className="relative">
                <input
                  type={showNewUserPw ? 'text' : 'password'}
                  minLength={8}
                  required
                  className="input-dark pr-10"
                  value={newUser.password}
                  onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                  placeholder="Minimum 8 characters"
                />
                <button
                  type="button"
                  onClick={() => setShowNewUserPw((v) => !v)}
                  aria-label={showNewUserPw ? 'Hide password' : 'Show password'}
                  className="absolute right-3 top-2.5 rounded-lg p-0.5 text-slate-400 hover:text-white"
                >
                  {showNewUserPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <div>
              <label className="label-dark">Role *</label>
              <select required className="input-dark" value={newUser.role_id} onChange={(e) => setNewUser({ ...newUser, role_id: e.target.value })}>
                {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
            </div>
          </div>
          <div><label className="label-dark">Job Title</label><input className="input-dark" value={newUser.job_title} onChange={(e) => setNewUser({ ...newUser, job_title: e.target.value })} /></div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setUserModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Create Account</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
