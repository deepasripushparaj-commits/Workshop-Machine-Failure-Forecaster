import { useCallback, useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Bell,
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  Edit3,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  Users,
  Wrench,
} from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, KpiCard, LoadingState, Modal, RiskBadge } from '../components/UI';

const TASK_TYPES = [
  'Bearing Vibration Inspection',
  'Pre-Failure Urgent Check',
  'Post-Alert Verification',
  'Lubrication & Alignment Check',
  'Scheduled Risk Inspection',
  'Manager-Assigned Inspection',
];

const TABS = [
  { key: 'schedules', label: 'Inspection Schedules', icon: CalendarClock },
  { key: 'technicians', label: 'Technicians & Capacity', icon: Users },
  { key: 'history', label: 'Maintenance History', icon: ClipboardList },
  { key: 'alerts', label: 'Smart Alerts', icon: Bell },
];

export default function MaintenancePage() {
  const { hasRole } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const isManagerOrAdmin = hasRole('Admin', 'Maintenance Manager');
  const visibleTabs = isManagerOrAdmin
    ? TABS
    : [
        { key: 'schedules', label: 'Maintenance Tasks', icon: CalendarClock },
        { key: 'history', label: 'Inspection Records', icon: ClipboardList },
      ];
  const requestedTab = searchParams.get('tab') || 'schedules';
  const activeTab = visibleTabs.some((t) => t.key === requestedTab) ? requestedTab : 'schedules';

  const [schedules, setSchedules] = useState([]);
  const [schedNote, setSchedNote] = useState('');
  const [technicians, setTechnicians] = useState([]);
  const [linkableUsers, setLinkableUsers] = useState([]);
  const [records, setRecords] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [machines, setMachines] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [modalErr, setModalErr] = useState('');
  const [notice, setNotice] = useState('');

  // Technician Modal
  const [techModal, setTechModal] = useState(false);
  const [editingTech, setEditingTech] = useState(null);
  const [techForm, setTechForm] = useState({
    employee_code: '', full_name: '', specialty: 'Bearing & Vibration Diagnostics',
    daily_work_hours: 8, inspection_duration_hours: 2, available_days_mask: 'Mon,Tue,Wed,Thu,Fri',
    shift_start: '08:00:00', shift_end: '16:00:00', is_available: true, user_id: '',
  });

  // Schedule Edit/Override Modal
  const [schedModal, setSchedModal] = useState(null);
  const [schedForm, setSchedForm] = useState({
    technician_id: '', priority_level: 'high', scheduling_status: 'scheduled',
    task_type: 'Bearing Vibration Inspection', scheduled_start: '', estimated_hours: 2,
    override_reason: '', technician_notes: '',
  });

  // Assign New Inspection Schedule Modal (Admin / Manager)
  const [assignModal, setAssignModal] = useState(false);
  const [assignForm, setAssignForm] = useState({
    machine_id: '', technician_id: '', task_type: 'Bearing Vibration Inspection', priority_level: 'high',
    scheduled_start: new Date(Date.now() + 3600 * 1000).toISOString().slice(0, 16),
    estimated_hours: 2, override_reason: '', technician_notes: '',
  });

  // Maintenance Record Modal
  const [mrModal, setMrModal] = useState(false);
  const [mrForm, setMrForm] = useState({
    machine_id: '', technician_id: '', maintenance_type: 'inspection', status: 'completed',
    performed_at: new Date().toISOString().slice(0, 16), downtime_hours: '', triggers_health_reset: false,
    findings: '', actions_taken: '',
  });

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const requests = [
        apiRequest('/schedules'),
        apiRequest('/maintenance-records'),
        apiRequest('/machines'),
      ];
      if (isManagerOrAdmin) {
        requests.push(apiRequest('/technicians'));
        requests.push(apiRequest('/alerts'));
        requests.push(apiRequest('/technicians/linkable-users'));
      }
      const [sRes, rRes, mRes, tRes, aRes, uRes] = await Promise.all(requests);
      setSchedules(sRes.schedules || []);
      setSchedNote(sRes.note || '');
      setRecords(rRes.maintenance_records || []);
      setMachines(mRes.machines || []);
      setTechnicians(isManagerOrAdmin ? tRes?.technicians || [] : []);
      setAlerts(isManagerOrAdmin ? aRes?.alerts || [] : []);
      setLinkableUsers(isManagerOrAdmin ? uRes?.users || [] : []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [isManagerOrAdmin]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!loading && searchParams.get('action') === 'new') {
      const qMachine = searchParams.get('machine_id') || '';
      const defaultMachine = qMachine || (machines[0]?.id ? String(machines[0].id) : '');
      setModalErr('');
      setMrForm({
        machine_id: defaultMachine,
        technician_id: '',
        maintenance_type: 'inspection',
        status: 'completed',
        performed_at: new Date().toISOString().slice(0, 16),
        downtime_hours: '',
        triggers_health_reset: false,
        findings: '',
        actions_taken: '',
      });
      setMrModal(true);
    }
  }, [loading, searchParams, machines]);

  const setTab = (key) => {
    setSearchParams({ tab: key });
    setNotice('');
  };

  const totalDailyCap = technicians
    .filter((t) => t.is_available)
    .reduce((acc, t) => acc + Number(t.daily_work_hours || 0), 0);

  const handleRecalculate = async () => {
    setError('');
    setNotice('');
    try {
      const res = await apiRequest('/schedules/recalculate', { method: 'POST', body: { horizon_days: 7 } });
      const rc = res.recalculation;
      setNotice(`Schedule recalculated: ${rc.scheduled_count} assigned, ${rc.unassigned_capacity_count} unassigned (capacity ${rc.total_daily_capacity_hours} hrs/day).`);
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const openNewTech = () => {
    setEditingTech(null);
    setModalErr('');
    setTechForm({
      employee_code: '', full_name: '', specialty: 'Bearing & Vibration Diagnostics',
      daily_work_hours: 8, inspection_duration_hours: 2, available_days_mask: 'Mon,Tue,Wed,Thu,Fri',
      shift_start: '08:00:00', shift_end: '16:00:00', is_available: true, user_id: '',
    });
    setTechModal(true);
  };

  const openEditTech = (t) => {
    setEditingTech(t);
    setModalErr('');
    setTechForm({
      employee_code: t.employee_code,
      full_name: t.full_name,
      specialty: t.specialty || '',
      daily_work_hours: Number(t.daily_work_hours),
      inspection_duration_hours: Number(t.inspection_duration_hours),
      available_days_mask: t.available_days_mask || 'Mon,Tue,Wed,Thu,Fri',
      shift_start: t.shift_start || '08:00:00',
      shift_end: t.shift_end || '16:00:00',
      is_available: Boolean(t.is_available),
      user_id: t.user_id ? String(t.user_id) : '',
    });
    setTechModal(true);
  };

  const saveTech = async (e) => {
    e.preventDefault();
    setError('');
    setModalErr('');
    try {
      const payload = {
        ...techForm,
        user_id: techForm.user_id ? Number(techForm.user_id) : null,
      };
      const res = editingTech
        ? await apiRequest(`/technicians/${editingTech.id}`, { method: 'PUT', body: payload })
        : await apiRequest('/technicians', { method: 'POST', body: payload });
      const rc = res.schedule_recalculation;
      setTechModal(false);
      setNotice(
        rc
          ? `Technician saved & inspection schedule auto-recalculated (${rc.scheduled_count} assigned, ${rc.unassigned_capacity_count} unassigned capacity).`
          : 'Technician profile updated (existing inspection schedules preserved).'
      );
      await loadAll();
    } catch (err) {
      setModalErr(err.message);
    }
  };

  const deleteTech = async (id) => {
    if (!window.confirm('Remove this technician and automatically recalculate inspection schedules?')) return;
    try {
      await apiRequest(`/technicians/${id}`, { method: 'DELETE' });
      setNotice('Technician removed and inspection schedules recalculated.');
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const openSchedEdit = (s) => {
    setModalErr('');
    setSchedModal(s);
    setSchedForm({
      technician_id: s.technician_id || '',
      priority_level: s.priority_level,
      scheduling_status: s.scheduling_status,
      task_type: s.task_type || 'Bearing Vibration Inspection',
      scheduled_start: s.scheduled_start ? s.scheduled_start.slice(0, 16).replace(' ', 'T') : '',
      estimated_hours: Number(s.estimated_hours || 2),
      override_reason: s.override_reason || '',
      technician_notes: s.technician_notes || '',
    });
  };

  const saveSched = async (e) => {
    e.preventDefault();
    setError('');
    setModalErr('');
    try {
      const body = isManagerOrAdmin
        ? {
            ...schedForm,
            technician_id: schedForm.technician_id ? Number(schedForm.technician_id) : null,
            estimated_hours: Number(schedForm.estimated_hours || 2),
            scheduled_start: schedForm.scheduled_start || null,
            is_manager_override: true,
          }
        : {
            scheduling_status: schedForm.scheduling_status,
            technician_notes: schedForm.technician_notes,
          };
      await apiRequest(`/schedules/${schedModal.id}`, { method: 'PATCH', body });
      setSchedModal(null);
      setNotice('Inspection schedule updated.');
      await loadAll();
    } catch (err) {
      setModalErr(err.message);
    }
  };

  const openAssignModal = () => {
    setModalErr('');
    setAssignForm({
      machine_id: machines[0]?.id ? String(machines[0].id) : '',
      technician_id: technicians[0]?.id ? String(technicians[0].id) : '',
      task_type: 'Bearing Vibration Inspection',
      priority_level: 'high',
      scheduled_start: new Date(Date.now() + 3600 * 1000).toISOString().slice(0, 16),
      estimated_hours: 2,
      override_reason: '',
      technician_notes: '',
    });
    setAssignModal(true);
  };

  const saveAssign = async (e) => {
    e.preventDefault();
    setError('');
    setModalErr('');
    try {
      await apiRequest('/schedules', {
        method: 'POST',
        body: {
          ...assignForm,
          machine_id: Number(assignForm.machine_id),
          technician_id: assignForm.technician_id ? Number(assignForm.technician_id) : null,
          estimated_hours: Number(assignForm.estimated_hours || 2),
        },
      });
      setAssignModal(false);
      setNotice('Machine inspection assignment created.');
      await loadAll();
    } catch (err) {
      setModalErr(err.message);
    }
  };

  const quickUpdateTaskStatus = async (s, nextStatus) => {
    setError('');
    setNotice('');
    try {
      await apiRequest(`/schedules/${s.id}`, {
        method: 'PATCH',
        body: { scheduling_status: nextStatus },
      });
      setNotice(
        nextStatus === 'in_progress'
          ? `Inspection for ${s.machine_code} marked In Progress.`
          : `Inspection for ${s.machine_code} marked Completed.`
      );
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const saveMr = async (e) => {
    e.preventDefault();
    setError('');
    setModalErr('');
    try {
      const res = await apiRequest('/maintenance-records', {
        method: 'POST',
        body: {
          ...mrForm,
          machine_id: Number(mrForm.machine_id),
          technician_id: mrForm.technician_id ? Number(mrForm.technician_id) : null,
        },
      });
      setMrModal(false);
      if (searchParams.get('action')) {
        setSearchParams({ tab: 'history' });
      }
      setNotice(
        res.reset_applied
          ? 'Manual maintenance record saved AND health reset applied (machine status reset to unknown pending new sensor readings).'
          : 'Manual maintenance record saved (clearly tagged entry_source=manual_entry).'
      );
      await loadAll();
    } catch (err) {
      setModalErr(err.message);
    }
  };

  const updateAlert = async (id, status) => {
    try {
      await apiRequest(`/alerts/${id}`, { method: 'PATCH', body: { status } });
      await loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  if (loading) return <LoadingState label="Loading maintenance planning workspace..." />;

  const activeAlertsCount = alerts.filter((a) => a.status === 'active').length;
  const unassignedCount = schedules.filter((s) => s.scheduling_status === 'unassigned_capacity').length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-white">
            {isManagerOrAdmin ? 'Maintenance, Technicians & Alerts' : 'Maintenance Tasks & Inspection Records'}
          </h2>
          <p className="mt-0.5 text-sm text-slate-400">
            {isManagerOrAdmin
              ? 'Changing technician working hours or availability automatically recalculates inspection schedules.'
              : 'Update assigned inspection tasks and record completed inspections or lubrication logs.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isManagerOrAdmin && (
            <>
              <button onClick={openAssignModal} className="btn-secondary">
                <Plus className="h-4 w-4" />
                Assign Inspection
              </button>
              <button onClick={handleRecalculate} className="btn-secondary">
                <RefreshCw className="h-4 w-4" />
                Recalculate Schedule
              </button>
            </>
          )}
          <button
            onClick={() => {
              setModalErr('');
              setMrForm({
                machine_id: machines[0]?.id ? String(machines[0].id) : '',
                technician_id: '', maintenance_type: 'inspection', status: 'completed',
                performed_at: new Date().toISOString().slice(0, 16), downtime_hours: '',
                triggers_health_reset: false, findings: '', actions_taken: '',
              });
              setMrModal(true);
            }}
            disabled={!isManagerOrAdmin && machines.length === 0}
            className="btn-primary disabled:opacity-50"
          >
            <Plus className="h-4 w-4" />
            Log Maintenance
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      <div className={`grid gap-4 sm:grid-cols-2 ${isManagerOrAdmin ? 'lg:grid-cols-4' : 'lg:grid-cols-2'}`}>
        {isManagerOrAdmin && (
          <KpiCard title="Daily Tech Capacity" value={`${totalDailyCap.toFixed(1)} hrs`} subtitle={`${technicians.filter((t) => t.is_available).length} available / ${technicians.length} total`} icon={Users} accent="purple" />
        )}
        <KpiCard title={isManagerOrAdmin ? 'Scheduled Inspections' : 'Assigned Tasks'} value={schedules.filter((s) => s.scheduling_status === 'scheduled').length} subtitle={isManagerOrAdmin ? `${unassignedCount} unassigned capacity` : `${schedules.length} total assigned`} icon={CalendarClock} accent="cyan" />
        <KpiCard title={isManagerOrAdmin ? 'Manual Maint Logs' : 'Inspection Records'} value={records.length} subtitle="Tagged manual_entry only" icon={Wrench} accent="blue" />
        {isManagerOrAdmin && (
          <KpiCard title="Active Alerts" value={activeAlertsCount} subtitle={`${alerts.length} total alerts`} icon={Bell} accent={activeAlertsCount > 0 ? 'red' : 'cyan'} />
        )}
      </div>

      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{notice}</span>
        </div>
      )}
      <ErrorBanner message={error} onRetry={loadAll} />

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-navy-700/70 pb-3">
        {visibleTabs.map((t) => {
          const Icon = t.icon;
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition ${
                active ? 'bg-purple-grad text-white shadow-glowPurple' : 'border border-navy-700 bg-navy-800/80 text-slate-300 hover:text-white'
              }`}
            >
              <Icon className="h-4 w-4" />
              {t.label}
              {t.key === 'alerts' && activeAlertsCount > 0 && (
                <span className="rounded-full bg-red-500 px-1.5 py-0.5 text-[10px] font-bold text-white">{activeAlertsCount}</span>
              )}
            </button>
          );
        })}
      </div>

      {/* Tab 1: Inspection Schedules */}
      {activeTab === 'schedules' && (
        <div className="card overflow-hidden">
          <div className="table-scroll">
            <table className="w-full min-w-[820px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Task / Rank</th>
                  <th className="th-dark">Machine</th>
                  <th className="th-dark">Task Type &amp; Priority</th>
                  <th className="th-dark">Technician</th>
                  <th className="th-dark">Window</th>
                  <th className="th-dark">Status</th>
                  <th className="th-dark">Override / Notes</th>
                  <th className="th-dark text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {schedules.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="td-dark py-10 text-center text-sm text-slate-400">
                      {!isManagerOrAdmin
                        ? schedNote || 'No maintenance tasks are currently assigned to your account.'
                        : technicians.length === 0
                        ? 'No technicians registered yet. Add a technician in the Technicians tab to auto-assign inspection schedules.'
                        : 'No inspections currently scheduled. Click Recalculate Schedule after running predictions.'}
                    </td>
                  </tr>
                ) : (
                  schedules.map((s) => (
                    <tr key={s.id} className="hover:bg-navy-800/40">
                      <td className="td-dark">
                        <span className="font-mono text-xs font-bold text-violet-300">#{s.id}</span>
                        <span className="ml-1.5 text-[11px] text-slate-400">P{s.priority_rank}</span>
                      </td>
                      <td className="td-dark">
                        <p className="font-semibold text-white">{s.machine_code}</p>
                        <RiskBadge level={s.risk_level} />
                      </td>
                      <td className="td-dark">
                        <p className="text-xs font-medium text-slate-200">{s.task_type || 'Scheduled Risk Inspection'}</p>
                        <span className="text-[11px] font-bold uppercase text-orange-300">{s.priority_level}</span>
                      </td>
                      <td className="td-dark text-sm text-slate-200">
                        {s.technician_name ? (
                          <div>
                            <p>{s.technician_name}</p>
                            {s.employee_code && <p className="font-mono text-[11px] text-violet-300">{s.employee_code}</p>}
                          </div>
                        ) : (
                          <span className="text-red-300">Unassigned</span>
                        )}
                      </td>
                      <td className="td-dark font-mono text-xs text-slate-300">
                        {s.scheduled_start ? `${s.scheduled_start.slice(0, 16)} (${s.estimated_hours}h)` : 'No capacity'}
                      </td>
                      <td className="td-dark">
                        <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${
                          s.scheduling_status === 'completed' ? 'border-cyan-400/40 bg-cyan-500/15 text-cyan-200'
                          : s.scheduling_status === 'unassigned_capacity' ? 'border-red-400/40 bg-red-500/15 text-red-200'
                          : s.scheduling_status === 'in_progress' ? 'border-purple-400/40 bg-purple-500/15 text-purple-200'
                          : 'border-blue-400/40 bg-blue-500/15 text-blue-200'
                        }`}>
                          {s.scheduling_status.replace('_', ' ')}
                        </span>
                      </td>
                      <td className="td-dark max-w-[200px] truncate text-xs text-slate-400">
                        {s.is_manager_override ? <span className="mr-1 rounded bg-violet-500/20 px-1.5 py-0.5 text-[10px] font-bold text-violet-300">OVERRIDE</span> : null}
                        {s.technician_notes || s.override_reason || '—'}
                      </td>
                      <td className="td-dark text-right">
                        <div className="inline-flex flex-wrap justify-end gap-1.5">
                          {!isManagerOrAdmin && s.scheduling_status === 'scheduled' && (
                            <button
                              type="button"
                              onClick={() => quickUpdateTaskStatus(s, 'in_progress')}
                              className="inline-flex items-center gap-1 rounded-lg border border-purple-400/40 bg-purple-500/15 px-2.5 py-1 text-xs font-semibold text-purple-200 hover:bg-purple-500/25"
                            >
                              <Play className="h-3 w-3" /> Start
                            </button>
                          )}
                          {!isManagerOrAdmin && (s.scheduling_status === 'scheduled' || s.scheduling_status === 'in_progress') && (
                            <button
                              type="button"
                              onClick={() => quickUpdateTaskStatus(s, 'completed')}
                              className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
                            >
                              <CheckCircle2 className="h-3 w-3" /> Complete
                            </button>
                          )}
                          <button onClick={() => openSchedEdit(s)} className="inline-flex items-center gap-1 rounded-lg border border-navy-700 px-2.5 py-1 text-xs font-semibold text-cyan-300 hover:border-cyan-400/50 hover:bg-cyan-500/10">
                            <Edit3 className="h-3.5 w-3.5" /> Update
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 2: Technicians */}
      {activeTab === 'technicians' && (
        <div className="space-y-4">
          {isManagerOrAdmin && (
            <div className="flex justify-end">
              <button onClick={openNewTech} className="btn-primary">
                <Plus className="h-4 w-4" /> Add Technician
              </button>
            </div>
          )}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {technicians.length === 0 ? (
              <div className="card col-span-full py-12 text-center text-sm text-slate-400">
                No technicians configured yet. Add technicians with real working hours to drive automatic inspection scheduling.
              </div>
            ) : (
              technicians.map((t) => (
                <div key={t.id} className="card p-5">
                  <div className="flex items-start justify-between">
                    <div>
                      <p className="font-mono text-xs text-violet-300">{t.employee_code}</p>
                      <h3 className="text-lg font-bold text-white">{t.full_name}</h3>
                      <p className="text-xs text-slate-400">{t.specialty}</p>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold ${t.is_available ? 'border-cyan-400/40 bg-cyan-500/15 text-cyan-300' : 'border-red-400/40 bg-red-500/15 text-red-300'}`}>
                      {t.is_available ? 'Available' : 'Unavailable'}
                    </span>
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-2 rounded-xl bg-navy-900/75 p-3 text-xs">
                    <div><span className="text-slate-400">Daily Cap</span><p className="tabular font-bold text-white">{t.daily_work_hours} hrs/day</p></div>
                    <div><span className="text-slate-400">Insp Duration</span><p className="tabular font-bold text-cyan-300">{t.inspection_duration_hours} hrs</p></div>
                    <div><span className="text-slate-400">Shift</span><p className="font-mono text-slate-200">{String(t.shift_start).slice(0, 5)}–{String(t.shift_end).slice(0, 5)}</p></div>
                    <div><span className="text-slate-400">Active Slots</span><p className="tabular font-bold text-violet-300">{t.active_assignments}</p></div>
                  </div>
                  <p className="mt-2 text-xs text-slate-400">Days: {t.available_days_mask}</p>
                  <p className="mt-1 truncate text-xs text-slate-400">
                    Login Account:{' '}
                    {t.linked_email ? (
                      <span className="font-mono text-cyan-300">{t.linked_email}</span>
                    ) : (
                      <span className="text-amber-300">Not linked</span>
                    )}
                  </p>
                  {isManagerOrAdmin && (
                    <div className="mt-4 flex gap-2 border-t border-navy-700/60 pt-3">
                      <button onClick={() => openEditTech(t)} className="btn-secondary flex-1 py-1.5 text-xs">
                        <Edit3 className="h-3.5 w-3.5" /> Edit Capacity
                      </button>
                      <button onClick={() => deleteTech(t.id)} className="btn-danger py-1.5" aria-label={`Delete ${t.full_name}`}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Maintenance History */}
      {activeTab === 'history' && (
        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-3 text-xs text-slate-400">
            {isManagerOrAdmin
              ? <>All records below are strictly <strong className="text-cyan-300">manual_entry</strong>. NASA IMS does not include historical maintenance logs.</>
              : <>Showing inspection records associated with your technician account (<strong className="text-cyan-300">manual_entry</strong> only).</>}
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[880px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Performed At</th>
                  <th className="th-dark">Machine</th>
                  <th className="th-dark">Type</th>
                  <th className="th-dark">Technician</th>
                  <th className="th-dark">Downtime</th>
                  <th className="th-dark">Health Reset</th>
                  <th className="th-dark">Findings / Actions</th>
                  <th className="th-dark">Source</th>
                </tr>
              </thead>
              <tbody>
                {records.length === 0 ? (
                  <tr><td colSpan={8} className="td-dark py-10 text-center text-sm text-slate-400">No manual maintenance records have been entered yet.</td></tr>
                ) : (
                  records.map((r) => (
                    <tr key={r.id}>
                      <td className="td-dark font-mono text-xs">{r.performed_at}</td>
                      <td className="td-dark font-semibold text-white">{r.machine_code}</td>
                      <td className="td-dark text-xs capitalize">{r.maintenance_type.replace('_', ' ')}</td>
                      <td className="td-dark text-xs text-slate-300">{r.technician_name || '—'}</td>
                      <td className="td-dark tabular text-xs text-slate-300">
                        {r.downtime_hours !== null && r.downtime_hours !== undefined ? `${r.downtime_hours}h` : '—'}
                      </td>
                      <td className="td-dark text-xs">{r.triggers_health_reset ? <span className="rounded bg-cyan-500/20 px-2 py-0.5 text-cyan-200">Yes</span> : 'No'}</td>
                      <td className="td-dark max-w-[260px] truncate text-xs text-slate-300">{r.findings || r.actions_taken || '—'}</td>
                      <td className="td-dark font-mono text-[11px] text-violet-300">{r.entry_source}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 4: Alerts */}
      {activeTab === 'alerts' && (
        <div className="space-y-3">
          {alerts.length === 0 ? (
            <div className="card py-12 text-center text-sm text-slate-400">No smart alerts triggered yet.</div>
          ) : (
            alerts.map((a) => (
              <div key={a.id} className="card flex flex-wrap items-start justify-between gap-4 p-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase ${
                      a.severity === 'critical' ? 'border-red-400/50 bg-red-500/20 text-red-200'
                      : a.severity === 'high' ? 'border-orange-400/50 bg-orange-500/20 text-orange-200'
                      : 'border-blue-400/40 bg-blue-500/15 text-blue-200'
                    }`}>{a.severity}</span>
                    <span className="font-mono text-xs text-cyan-300">{a.machine_code}</span>
                    <span className="text-xs capitalize text-slate-400">Status: {a.status}</span>
                  </div>
                  <p className="mt-1.5 font-semibold text-white">{a.title}</p>
                  <p className="mt-0.5 text-xs text-slate-300">{a.message}</p>
                  <p className="mt-1 text-[11px] text-slate-500">{a.created_at}</p>
                </div>
                {isManagerOrAdmin && a.status === 'active' && (
                  <div className="flex gap-2">
                    <button onClick={() => updateAlert(a.id, 'acknowledged')} className="btn-secondary py-1.5 text-xs">Acknowledge</button>
                    <button onClick={() => updateAlert(a.id, 'resolved')} className="btn-primary py-1.5 text-xs">Resolve</button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {/* Technician Modal */}
      <Modal open={techModal} onClose={() => setTechModal(false)} title={editingTech ? `Edit Capacity: ${editingTech.full_name}` : 'Add Technician'}>
        <form onSubmit={saveTech} className="space-y-4">
          <ErrorBanner message={modalErr} />
          <p className="rounded-xl border border-violet-500/35 bg-violet-500/10 p-3 text-xs text-violet-200">
            Saving changes immediately recalculates upcoming non-overridden inspection schedules based on updated capacity.
          </p>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label-dark">Employee Code *</label>
              <input required disabled={Boolean(editingTech)} className="input-dark" value={techForm.employee_code} onChange={(e) => setTechForm({ ...techForm, employee_code: e.target.value })} placeholder="TECH-01" />
            </div>
            <div>
              <label className="label-dark">Full Name *</label>
              <input required className="input-dark" value={techForm.full_name} onChange={(e) => setTechForm({ ...techForm, full_name: e.target.value })} />
            </div>
            <div>
              <label className="label-dark">Daily Working Hours</label>
              <input type="number" step="0.5" min="0" max="24" required className="input-dark" value={techForm.daily_work_hours} onChange={(e) => setTechForm({ ...techForm, daily_work_hours: Number(e.target.value) })} />
            </div>
            <div>
              <label className="label-dark">Avg Inspection Duration (hrs)</label>
              <input type="number" step="0.5" min="0.5" max="12" required className="input-dark" value={techForm.inspection_duration_hours} onChange={(e) => setTechForm({ ...techForm, inspection_duration_hours: Number(e.target.value) })} />
            </div>
            <div>
              <label className="label-dark">Shift Start</label>
              <input className="input-dark" value={techForm.shift_start} onChange={(e) => setTechForm({ ...techForm, shift_start: e.target.value })} placeholder="08:00:00" />
            </div>
            <div>
              <label className="label-dark">Shift End</label>
              <input className="input-dark" value={techForm.shift_end} onChange={(e) => setTechForm({ ...techForm, shift_end: e.target.value })} placeholder="16:00:00" />
            </div>
          </div>
          <div>
            <label className="label-dark">Linked Login Account (Technician Role)</label>
            <select
              className="input-dark"
              value={techForm.user_id}
              onChange={(e) => setTechForm({ ...techForm, user_id: e.target.value })}
            >
              <option value="">Not linked</option>
              {linkableUsers.map((u) => {
                const linkedElsewhere = u.linked_technician_id && (!editingTech || u.linked_technician_id !== editingTech.id);
                return (
                  <option key={u.id} value={u.id} disabled={Boolean(linkedElsewhere)}>
                    {u.full_name} ({u.email}){linkedElsewhere ? ` — linked to ${u.linked_employee_code}` : ''}
                  </option>
                );
              })}
            </select>
          </div>
          <div>
            <label className="label-dark">Specialty</label>
            <input className="input-dark" value={techForm.specialty} onChange={(e) => setTechForm({ ...techForm, specialty: e.target.value })} />
          </div>
          <div>
            <label className="label-dark">Available Days (comma separated)</label>
            <input className="input-dark" value={techForm.available_days_mask} onChange={(e) => setTechForm({ ...techForm, available_days_mask: e.target.value })} />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-200">
            <input type="checkbox" checked={techForm.is_available} onChange={(e) => setTechForm({ ...techForm, is_available: e.target.checked })} className="h-4 w-4 accent-violet-500" />
            Currently Available for Scheduling
          </label>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setTechModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Save &amp; Recalculate</button>
          </div>
        </form>
      </Modal>

      {/* Assign New Inspection Modal (Manager / Admin) */}
      <Modal open={assignModal} onClose={() => setAssignModal(false)} title="Assign Machine Inspection">
        <form onSubmit={saveAssign} className="space-y-4">
          <ErrorBanner message={modalErr} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label-dark">Machine *</label>
              <select required className="input-dark" value={assignForm.machine_id} onChange={(e) => setAssignForm({ ...assignForm, machine_id: e.target.value })}>
                <option value="">Select machine</option>
                {machines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.machine_code} — {m.name} ({m.risk_level})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label-dark">Assign Technician *</label>
              <select required className="input-dark" value={assignForm.technician_id} onChange={(e) => setAssignForm({ ...assignForm, technician_id: e.target.value })}>
                <option value="">Select technician</option>
                {technicians.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.full_name} ({t.employee_code}){t.linked_email ? ` — ${t.linked_email}` : ''}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label-dark">Task Type</label>
              <select className="input-dark" value={assignForm.task_type} onChange={(e) => setAssignForm({ ...assignForm, task_type: e.target.value })}>
                {TASK_TYPES.map((tt) => <option key={tt} value={tt}>{tt}</option>)}
              </select>
            </div>
            <div>
              <label className="label-dark">Priority Level</label>
              <select className="input-dark" value={assignForm.priority_level} onChange={(e) => setAssignForm({ ...assignForm, priority_level: e.target.value })}>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </div>
            <div>
              <label className="label-dark">Scheduled Start</label>
              <input type="datetime-local" required className="input-dark" value={assignForm.scheduled_start} onChange={(e) => setAssignForm({ ...assignForm, scheduled_start: e.target.value })} />
            </div>
            <div>
              <label className="label-dark">Estimated Hours</label>
              <input type="number" step="0.5" min="0.5" max="12" required className="input-dark" value={assignForm.estimated_hours} onChange={(e) => setAssignForm({ ...assignForm, estimated_hours: e.target.value })} />
            </div>
          </div>
          <div>
            <label className="label-dark">Assignment Notes / Reason (optional)</label>
            <input className="input-dark" value={assignForm.override_reason} onChange={(e) => setAssignForm({ ...assignForm, override_reason: e.target.value })} placeholder="e.g., Inspect inner race vibration rise..." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAssignModal(false)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Create Assignment</button>
          </div>
        </form>
      </Modal>

      {/* Schedule Update / Manager Override Modal */}
      <Modal open={Boolean(schedModal)} onClose={() => setSchedModal(null)} title={`Update Inspection: ${schedModal?.machine_code}`}>
        <form onSubmit={saveSched} className="space-y-4">
          <ErrorBanner message={modalErr} />
          {isManagerOrAdmin && (
            <>
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="label-dark">Assign Technician</label>
                  <select
                    className="input-dark"
                    value={schedForm.technician_id}
                    onChange={(e) => {
                      const nextTech = e.target.value;
                      setSchedForm((prev) => ({
                        ...prev,
                        technician_id: nextTech,
                        scheduling_status: nextTech && prev.scheduling_status === 'unassigned_capacity' ? 'scheduled' : prev.scheduling_status,
                      }));
                    }}
                  >
                    <option value="">Unassigned</option>
                    {technicians.map((t) => <option key={t.id} value={t.id}>{t.full_name} ({t.employee_code})</option>)}
                  </select>
                </div>
                <div>
                  <label className="label-dark">Priority Override</label>
                  <select className="input-dark" value={schedForm.priority_level} onChange={(e) => setSchedForm({ ...schedForm, priority_level: e.target.value })}>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </div>
                <div>
                  <label className="label-dark">Task Type</label>
                  <select className="input-dark" value={schedForm.task_type} onChange={(e) => setSchedForm({ ...schedForm, task_type: e.target.value })}>
                    {TASK_TYPES.map((tt) => <option key={tt} value={tt}>{tt}</option>)}
                  </select>
                </div>
                <div>
                  <label className="label-dark">Scheduled Start</label>
                  <input type="datetime-local" className="input-dark" value={schedForm.scheduled_start} onChange={(e) => setSchedForm({ ...schedForm, scheduled_start: e.target.value })} />
                </div>
              </div>
              <div>
                <label className="label-dark">Manager Override Reason</label>
                <input className="input-dark" value={schedForm.override_reason} onChange={(e) => setSchedForm({ ...schedForm, override_reason: e.target.value })} placeholder="Reason for overriding auto-priority..." />
              </div>
            </>
          )}
          <div>
            <label className="label-dark">Inspection Status</label>
            <select className="input-dark" value={schedForm.scheduling_status} onChange={(e) => setSchedForm({ ...schedForm, scheduling_status: e.target.value })}>
              <option value="scheduled">Scheduled</option>
              <option value="in_progress">In Progress</option>
              <option value="completed">Completed</option>
              {isManagerOrAdmin && <option value="deferred">Deferred</option>}
              {isManagerOrAdmin && <option value="cancelled">Cancelled</option>}
            </select>
          </div>
          <div>
            <label className="label-dark">Inspection Notes</label>
            <textarea rows={3} className="input-dark" value={schedForm.technician_notes} onChange={(e) => setSchedForm({ ...schedForm, technician_notes: e.target.value })} placeholder="Physical inspection observations..." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setSchedModal(null)} className="btn-secondary">Cancel</button>
            <button type="submit" className="btn-primary">Save Update</button>
          </div>
        </form>
      </Modal>

      {/* Manual Maintenance Record Modal */}
      <Modal
        open={mrModal}
        onClose={() => {
          setMrModal(false);
          if (searchParams.get('action')) setSearchParams({ tab: 'history' });
        }}
        title="Log Manual Maintenance Entry"
      >
        <form onSubmit={saveMr} className="space-y-4">
          <ErrorBanner message={modalErr} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label-dark">Machine *</label>
              <select required className="input-dark" value={mrForm.machine_id} onChange={(e) => setMrForm({ ...mrForm, machine_id: e.target.value })}>
                <option value="">Select machine</option>
                {machines.map((m) => <option key={m.id} value={m.id}>{m.machine_code} — {m.name}</option>)}
              </select>
            </div>
            <div>
              <label className="label-dark">Maintenance Type</label>
              <select className="input-dark" value={mrForm.maintenance_type} onChange={(e) => setMrForm({ ...mrForm, maintenance_type: e.target.value })}>
                <option value="inspection">Inspection</option>
                <option value="lubrication">Lubrication</option>
                {isManagerOrAdmin && <option value="preventive">Preventive</option>}
                {isManagerOrAdmin && <option value="corrective">Corrective</option>}
                {isManagerOrAdmin && <option value="bearing_replacement">Bearing Replacement</option>}
                {isManagerOrAdmin && <option value="override">Manager Override</option>}
              </select>
            </div>
            <div>
              <label className="label-dark">Performed At</label>
              <input type="datetime-local" required className="input-dark" value={mrForm.performed_at} onChange={(e) => setMrForm({ ...mrForm, performed_at: e.target.value })} />
            </div>
            <div>
              <label className="label-dark">Downtime Hours (optional)</label>
              <input type="number" step="0.25" min="0" className="input-dark" value={mrForm.downtime_hours} onChange={(e) => setMrForm({ ...mrForm, downtime_hours: e.target.value })} />
            </div>
          </div>
          <div>
            <label className="label-dark">Findings</label>
            <textarea rows={2} className="input-dark" value={mrForm.findings} onChange={(e) => setMrForm({ ...mrForm, findings: e.target.value })} />
          </div>
          <div>
            <label className="label-dark">Actions Taken</label>
            <textarea rows={2} className="input-dark" value={mrForm.actions_taken} onChange={(e) => setMrForm({ ...mrForm, actions_taken: e.target.value })} />
          </div>
          {isManagerOrAdmin && mrForm.maintenance_type === "bearing_replacement" && (
            <label className="flex items-start gap-2 rounded-xl border border-cyan-500/30 bg-cyan-500/10 p-3 text-xs text-cyan-100">
              <input type="checkbox" checked={mrForm.triggers_health_reset} onChange={(e) => setMrForm({ ...mrForm, triggers_health_reset: e.target.checked })} className="mt-0.5 h-4 w-4 accent-cyan-400" />
              <span>
                <strong>Apply Maintenance Health Reset</strong> — use after real bearing replacement/overhaul. Resets health to <code className="font-mono">unknown</code> and resolves active alerts until new post-maintenance sensor data arrives.
              </span>
            </label>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                setMrModal(false);
                if (searchParams.get('action')) setSearchParams({ tab: 'history' });
              }}
              className="btn-secondary"
            >
              Cancel
            </button>
            <button type="submit" className="btn-primary">Save Manual Entry</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
