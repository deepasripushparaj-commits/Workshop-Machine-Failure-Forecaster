import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  Clock,
  Cpu,
  Database,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  UserCheck,
  Wrench,
} from 'lucide-react';
import {
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { EmptyState, ErrorBanner, KpiCard, LoadingState, RiskBadge } from '../components/UI';

const LINE_COLORS = ['#EF4444', '#F97316', '#A855F7', '#38BDF8'];

export default function DashboardPage() {
  const { hasRole } = useAuth();
  const isTechnician = hasRole('Technician');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionNotice, setActionNotice] = useState('');
  const [updatingTaskId, setUpdatingTaskId] = useState(null);

  const load = async (silent = false) => {
    if (!silent) setLoading(true);
    setError('');
    try {
      const res = await apiRequest('/dashboard');
      setData(res);
    } catch (err) {
      setError(err.message);
    } finally {
      if (!silent) setLoading(false);
    }
  };

  const handleTaskStatus = async (taskId, nextStatus) => {
    setUpdatingTaskId(taskId);
    setError('');
    setActionNotice('');
    try {
      await apiRequest(`/schedules/${taskId}`, {
        method: 'PATCH',
        body: { scheduling_status: nextStatus },
      });
      await load(true);
      setActionNotice(
        nextStatus === 'in_progress'
          ? 'Task started and marked In Progress.'
          : 'Task marked Completed.'
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setUpdatingTaskId(null);
    }
  };

  useEffect(() => {
    load();
  }, []);

  // Merge multi-machine real RMS series into aligned elapsed-hours points
  const mergedTrends = useMemo(() => {
    if (!data?.vibration_trends?.length) return [];

    const byHour = new Map();

    data.vibration_trends.forEach((s) => {
      s.points.forEach((p) => {
        const key = Number(p.elapsed_hours);

        if (!byHour.has(key)) {
          byHour.set(key, { elapsed_hours: key });
        }

        byHour.get(key)[s.machine_code] = p.rms_ac;
      });
    });

    return Array.from(byHour.values()).sort(
      (a, b) => a.elapsed_hours - b.elapsed_hours
    );
  }, [data]);

  if (loading) {
    return <LoadingState label="Loading live dashboard metrics from MySQL..." />;
  }

  const kpis = data?.kpis || {};
  const pieData = (data?.health_distribution || []).filter((d) => d.value > 0);
  const isTechView = isTechnician || data?.scope === 'technician';

  if (isTechView) {
    const techMachines = data?.assigned_machines || [];
    const techTasks = data?.assigned_tasks || [];
    const techRecords = data?.recent_records || [];
    const needsGuidance = techMachines.length === 0 || techTasks.length === 0;
    const pendingCount = kpis.pending_tasks ?? ((kpis.scheduled_tasks ?? 0) + (kpis.in_progress_tasks ?? 0));

    return (
      <div className="space-y-6">
        {/* A. Technician Overview Header */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-2xl font-bold text-white">Technician Dashboard</h2>
              {data?.technician_profile ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-violet-400/40 bg-violet-500/15 px-3 py-1 text-xs font-semibold text-violet-200">
                  <UserCheck className="h-3.5 w-3.5 text-cyan-300" />
                  <span>{data.technician_profile.full_name}</span>
                  <span className="font-mono text-cyan-300">{data.technician_profile.employee_code}</span>
                </span>
              ) : (
                <span className="inline-flex items-center rounded-full border border-amber-400/40 bg-amber-500/15 px-3 py-1 text-xs font-semibold text-amber-200">
                  Profile Pending Link
                </span>
              )}
            </div>
            <p className="mt-1 text-sm text-slate-400">
              Your assigned machines, inspection schedule tasks, and manual inspection records.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {techMachines.length > 0 && (
              <Link to="/maintenance?tab=history&action=new" className="btn-primary">
                <Plus className="h-4 w-4" />
                Record Inspection
              </Link>
            )}
            <button onClick={() => load(false)} className="btn-secondary">
              <RefreshCw className="h-4 w-4" />
              Refresh
            </button>
          </div>
        </div>

        {actionNotice && (
          <div className="flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{actionNotice}</span>
          </div>
        )}
        <ErrorBanner message={error} onRetry={() => load(false)} />

        {/* Compact Technician Overview KPIs */}
        <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6">
          <KpiCard
            title="Assigned Machines"
            value={kpis.assigned_machines ?? 0}
            subtitle="Units in your schedule"
            icon={Cpu}
            accent="purple"
          />
          <KpiCard
            title="Pending Tasks"
            value={kpis.scheduled_tasks ?? 0}
            subtitle="Scheduled awaiting start"
            icon={CalendarClock}
            accent="cyan"
          />
          <KpiCard
            title="In Progress"
            value={kpis.in_progress_tasks ?? 0}
            subtitle="Active inspections"
            icon={Wrench}
            accent="orange"
          />
          <KpiCard
            title="Completed Tasks"
            value={kpis.completed_tasks ?? 0}
            subtitle="Finished inspections"
            icon={CheckCircle2}
            accent="blue"
          />
          <KpiCard
            title="Overdue Tasks"
            value={kpis.overdue_tasks ?? 0}
            subtitle="Past scheduled window"
            icon={Clock}
            accent={(kpis.overdue_tasks ?? 0) > 0 ? 'red' : 'cyan'}
          />
          <KpiCard
            title="Inspection Records"
            value={kpis.inspection_records ?? 0}
            subtitle="Submitted by your account"
            icon={ClipboardList}
            accent="purple"
          />
        </div>

        {/* E. Useful Technician Onboarding & Workflow Guidance (shown when no assigned machines/tasks) */}
        {needsGuidance && (
          <div className="card space-y-5 border-violet-500/35 p-6">
            <div className="flex flex-wrap items-start justify-between gap-4 border-b border-navy-700/70 pb-4">
              <div>
                <div className="inline-flex items-center gap-2 rounded-full border border-cyan-400/35 bg-cyan-500/15 px-3 py-1 text-xs font-semibold text-cyan-200">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {data?.has_technician_profile
                    ? `Technician Profile Active (${data?.technician_profile?.employee_code})`
                    : 'Technician Account Pending Profile Link'}
                </div>
                <h3 className="mt-3 text-lg font-bold text-white">
                  {data?.has_technician_profile
                    ? 'Your technician profile is active. Waiting for machine assignment.'
                    : 'Technician profile link pending verification.'}
                </h3>
                <p className="mt-1 max-w-3xl text-sm text-slate-300">
                  {data?.has_technician_profile
                    ? 'No synthetic assignments or mock inspection logs are displayed. Follow the workflow steps below once an Admin or Maintenance Manager assigns NASA IMS machines to you.'
                    : 'Please sign out and sign back in, or contact your Admin / Maintenance Manager to verify your technician profile link.'}
                </p>
              </div>
              <Link to="/settings?tab=profile" className="btn-secondary shrink-0 text-xs">
                Open My Profile
              </Link>
            </div>

            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {[
                {
                  step: 'Step 1',
                  title: 'Admin or Manager Assigns Machine',
                  desc: 'An Admin or Maintenance Manager assigns an existing NASA IMS machine and inspection schedule to your technician code.',
                  linkLabel: 'Assigned Machines',
                  to: '/machines',
                },
                {
                  step: 'Step 2',
                  title: 'Assigned Machine Appears Automatically',
                  desc: 'Your Assigned Machines list and Overview counters update automatically with zero manual setup.',
                  linkLabel: 'Refresh Dashboard',
                  to: '/machines',
                },
                {
                  step: 'Step 3',
                  title: 'Open Vibration & Anomaly Details',
                  desc: 'Click View Details on any assigned machine to inspect AC RMS trends, sensor channels, and detected anomalies.',
                  linkLabel: 'Assigned Machines',
                  to: '/machines',
                },
                {
                  step: 'Step 4',
                  title: 'Perform Actual Inspection',
                  desc: 'Carry out the physical bearing/rig check on the assigned equipment.',
                  linkLabel: 'Maintenance Tasks',
                  to: '/maintenance?tab=schedules',
                },
                {
                  step: 'Step 5',
                  title: 'Update Maintenance Task',
                  desc: 'Use Start Task when beginning work and Complete Task once your scheduled inspection finishes.',
                  linkLabel: 'Maintenance Tasks',
                  to: '/maintenance?tab=schedules',
                },
                {
                  step: 'Step 6',
                  title: 'Submit Inspection Findings',
                  desc: 'Record genuine findings, actions taken, and downtime hours under Inspection Records.',
                  linkLabel: 'Inspection Records',
                  to: '/maintenance?tab=history',
                },
              ].map((item) => (
                <div
                  key={item.step}
                  className="flex flex-col justify-between rounded-2xl border border-navy-700/80 bg-navy-900/75 p-4"
                >
                  <div>
                    <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-violet-300">
                      {item.step}
                    </span>
                    <h4 className="mt-1 text-sm font-bold text-white">{item.title}</h4>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{item.desc}</p>
                  </div>
                  <Link
                    to={item.to}
                    className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-cyan-300 hover:text-cyan-200"
                  >
                    {item.linkLabel} <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Scoped Charts Row (only when technician has assigned machines) */}
        {techMachines.length > 0 && (
          <div className="grid gap-6 xl:grid-cols-12">
            <div className="card p-5 xl:col-span-8">
              <div className="mb-4">
                <h3 className="text-base font-bold text-white">
                  AC RMS Vibration Trends (Assigned Machines)
                </h3>
                <p className="text-xs text-slate-400">
                  DC-centered RMS amplitude for machines assigned to your account
                </p>
              </div>

              {mergedTrends.length === 0 ? (
                <div className="py-16 text-center text-sm text-slate-400">
                  No vibration feature series available for your assigned machines.
                </div>
              ) : (
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={mergedTrends}
                      margin={{ top: 8, right: 16, bottom: 8, left: 4 }}
                    >
                      <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                      <XAxis
                        dataKey="elapsed_hours"
                        stroke="#94A3B8"
                        tick={{ fontSize: 11 }}
                        label={{
                          value: 'Elapsed Hours',
                          position: 'insideBottom',
                          offset: -4,
                          fill: '#94A3B8',
                          fontSize: 11,
                        }}
                      />
                      <YAxis stroke="#94A3B8" tick={{ fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E162E',
                          border: '1px solid #334155',
                          borderRadius: 12,
                          color: '#E2E8F0',
                          fontSize: 12,
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                      {(data?.vibration_trends || []).map((s, idx) => (
                        <Line
                          key={s.machine_code}
                          type="monotone"
                          dataKey={s.machine_code}
                          stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                          strokeWidth={2}
                          dot={false}
                          connectNulls
                        />
                      ))}
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="card p-5 xl:col-span-4">
              <h3 className="text-base font-bold text-white">Assigned Machine Status</h3>
              <p className="text-xs text-slate-400">Breakdown of your assigned machines only</p>

              {pieData.length === 0 ? (
                <div className="py-16 text-center text-sm text-slate-400">
                  No status data available.
                </div>
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={pieData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={58}
                        outerRadius={88}
                        paddingAngle={3}
                      >
                        {pieData.map((entry) => (
                          <Cell
                            key={entry.key}
                            fill={entry.color}
                            stroke="#0E162E"
                            strokeWidth={2}
                          />
                        ))}
                      </Pie>
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E162E',
                          border: '1px solid #334155',
                          borderRadius: 12,
                          color: '#E2E8F0',
                          fontSize: 12,
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: 12 }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}

              <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
                {(data?.health_distribution || []).map((item) => (
                  <div
                    key={item.key}
                    className="flex items-center justify-between rounded-lg bg-navy-900/70 px-3 py-1.5"
                  >
                    <span className="flex items-center gap-1.5 text-slate-300">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: item.color }}
                      />
                      {item.name}
                    </span>
                    <span className="tabular font-semibold text-white">{item.value}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* B. Assigned Machines Section */}
        <div className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-navy-700/70 px-5 py-4">
            <div>
              <h3 className="text-base font-bold text-white">Assigned Machines</h3>
              <p className="text-xs text-slate-400">
                Bearing units currently assigned to your inspection schedule
              </p>
            </div>
            <Link to="/machines" className="text-xs font-semibold text-violet-300 hover:text-violet-200">
              View All Assigned →
            </Link>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[900px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Machine ID</th>
                  <th className="th-dark">Bearing ID</th>
                  <th className="th-dark">Experiment Set</th>
                  <th className="th-dark">Anomaly Index</th>
                  <th className="th-dark">Risk Level</th>
                  <th className="th-dark">Latest Snapshot</th>
                  <th className="th-dark">Inspection Status</th>
                  <th className="th-dark text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {techMachines.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="td-dark py-8 text-center text-sm text-slate-400">
                      No machines are currently assigned to your technician account.
                    </td>
                  </tr>
                ) : (
                  techMachines.map((m) => (
                    <tr key={m.id} className="transition hover:bg-navy-800/60">
                      <td className="td-dark">
                        <p className="font-semibold text-white">#{m.id} • {m.machine_code}</p>
                        <p className="max-w-[190px] truncate text-xs text-slate-400">{m.name}</p>
                      </td>
                      <td className="td-dark text-xs text-slate-300">
                        <p className="font-medium text-slate-100">{m.bearing_position || 'Bearing'}</p>
                        <p className="text-[11px] text-slate-400">{m.bearing_model || 'Spec N/A'}</p>
                      </td>
                      <td className="td-dark text-xs text-slate-300">
                        {m.experiment_code ? m.experiment_code.replace('_', ' ') : 'Manual Asset'}
                      </td>
                      <td className="td-dark tabular font-semibold text-orange-300">
                        {m.anomaly_index !== null && m.anomaly_index !== undefined
                          ? `${Number(m.anomaly_index).toFixed(1)} / 100`
                          : 'N/A'}
                      </td>
                      <td className="td-dark">
                        <RiskBadge level={m.risk_level} />
                      </td>
                      <td className="td-dark font-mono text-xs text-slate-300">
                        {m.latest_snapshot_at || m.latest_prediction_at || 'N/A'}
                      </td>
                      <td className="td-dark">
                        <span className="rounded-full border border-blue-400/35 bg-blue-500/15 px-2.5 py-0.5 text-xs font-semibold capitalize text-blue-200">
                          {String(m.inspection_status || 'scheduled').replace('_', ' ')}
                        </span>
                      </td>
                      <td className="td-dark text-right">
                        <Link
                          to={`/machines/${m.id}`}
                          className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/20"
                        >
                          View Details
                        </Link>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* C. Maintenance Tasks Section */}
        <div className="card overflow-hidden">
          <div className="flex items-center justify-between border-b border-navy-700/70 px-5 py-4">
            <div>
              <h3 className="text-base font-bold text-white">Maintenance Tasks</h3>
              <p className="text-xs text-slate-400">
                Real inspection schedules assigned to your technician profile
              </p>
            </div>
            <Link
              to="/maintenance?tab=schedules"
              className="text-xs font-semibold text-violet-300 hover:text-violet-200"
            >
              Manage All Tasks →
            </Link>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[920px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Task ID</th>
                  <th className="th-dark">Machine ID</th>
                  <th className="th-dark">Task Type</th>
                  <th className="th-dark">Priority</th>
                  <th className="th-dark">Scheduled Window</th>
                  <th className="th-dark">Status</th>
                  <th className="th-dark text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {techTasks.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="td-dark py-8 text-center text-sm text-slate-400">
                      No maintenance tasks assigned yet.
                    </td>
                  </tr>
                ) : (
                  techTasks.map((t) => (
                    <tr key={t.id} className="transition hover:bg-navy-800/40">
                      <td className="td-dark font-mono text-xs font-bold text-violet-300">#{t.id}</td>
                      <td className="td-dark">
                        <Link
                          to={`/machines/${t.machine_id}`}
                          className="font-semibold text-white hover:text-violet-300"
                        >
                          #{t.machine_id} • {t.machine_code}
                        </Link>
                      </td>
                      <td className="td-dark text-xs text-slate-300">
                        {t.task_type || (t.is_manager_override ? 'Manager-Assigned Inspection' : 'Scheduled Risk Inspection')}
                      </td>
                      <td className="td-dark text-xs font-bold uppercase text-orange-300">
                        {t.priority_level}
                        {Boolean(t.is_overdue) && (
                          <span className="ml-2 rounded bg-red-500/20 px-1.5 py-0.5 text-[10px] font-bold text-red-300">
                            OVERDUE
                          </span>
                        )}
                      </td>
                      <td className="td-dark font-mono text-xs text-slate-300">
                        {t.scheduled_start
                          ? `${t.scheduled_start.slice(0, 16)}${t.scheduled_end ? ` → ${t.scheduled_end.slice(11, 16)}` : ''} (${t.estimated_hours}h)`
                          : `Unscheduled (${t.estimated_hours}h)`}
                      </td>
                      <td className="td-dark">
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-xs font-semibold capitalize ${
                            t.scheduling_status === 'completed'
                              ? 'border-cyan-400/40 bg-cyan-500/15 text-cyan-200'
                              : t.scheduling_status === 'in_progress'
                              ? 'border-purple-400/40 bg-purple-500/15 text-purple-200'
                              : 'border-blue-400/40 bg-blue-500/15 text-blue-200'
                          }`}
                        >
                          {t.scheduling_status.replace('_', ' ')}
                        </span>
                      </td>
                      <td className="td-dark text-right">
                        <div className="inline-flex flex-wrap justify-end gap-1.5">
                          {t.scheduling_status === 'scheduled' && (
                            <button
                              type="button"
                              disabled={updatingTaskId === t.id}
                              onClick={() => handleTaskStatus(t.id, 'in_progress')}
                              className="inline-flex items-center gap-1 rounded-lg border border-purple-400/40 bg-purple-500/15 px-2.5 py-1 text-xs font-semibold text-purple-200 hover:bg-purple-500/25 disabled:opacity-50"
                            >
                              <Play className="h-3 w-3" /> Start Task
                            </button>
                          )}
                          {(t.scheduling_status === 'scheduled' || t.scheduling_status === 'in_progress') && (
                            <button
                              type="button"
                              disabled={updatingTaskId === t.id}
                              onClick={() => handleTaskStatus(t.id, 'completed')}
                              className="inline-flex items-center gap-1 rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
                            >
                              <CheckCircle2 className="h-3 w-3" /> Complete Task
                            </button>
                          )}
                          <Link
                            to={`/maintenance?tab=history&action=new&machine_id=${t.machine_id}`}
                            className="inline-flex items-center gap-1 rounded-lg border border-navy-700 px-2.5 py-1 text-xs font-semibold text-slate-300 hover:border-violet-400/50 hover:text-white"
                          >
                            Log Findings
                          </Link>
                        </div>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* D. Inspection Records Section */}
        <div className="card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-navy-700/70 px-5 py-4">
            <div>
              <h3 className="text-base font-bold text-white">Inspection Records</h3>
              <p className="text-xs text-slate-400">
                Manual inspection &amp; lubrication entries recorded under your account
              </p>
            </div>
            <div className="flex items-center gap-3">
              {techMachines.length > 0 && (
                <Link
                  to="/maintenance?tab=history&action=new"
                  className="inline-flex items-center gap-1 rounded-lg border border-violet-400/40 bg-violet-500/15 px-3 py-1.5 text-xs font-semibold text-violet-200 hover:bg-violet-500/25"
                >
                  <Plus className="h-3.5 w-3.5" /> Record Inspection
                </Link>
              )}
              <Link
                to="/maintenance?tab=history"
                className="text-xs font-semibold text-violet-300 hover:text-violet-200"
              >
                Open Records →
              </Link>
            </div>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[840px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Date</th>
                  <th className="th-dark">Machine</th>
                  <th className="th-dark">Inspection Type</th>
                  <th className="th-dark">Findings</th>
                  <th className="th-dark">Actions Taken</th>
                  <th className="th-dark">Downtime</th>
                  <th className="th-dark">Health Reset</th>
                </tr>
              </thead>
              <tbody>
                {techRecords.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="td-dark py-8 text-center text-sm text-slate-400">
                      No inspection records logged under your account yet.
                    </td>
                  </tr>
                ) : (
                  techRecords.map((rec) => (
                    <tr key={rec.id} className="transition hover:bg-navy-800/40">
                      <td className="td-dark font-mono text-xs">{rec.performed_at}</td>
                      <td className="td-dark font-semibold text-white">{rec.machine_code}</td>
                      <td className="td-dark text-xs capitalize">{rec.maintenance_type.replace('_', ' ')}</td>
                      <td className="td-dark max-w-[220px] truncate text-xs text-slate-200">{rec.findings || '—'}</td>
                      <td className="td-dark max-w-[200px] truncate text-xs text-slate-300">{rec.actions_taken || '—'}</td>
                      <td className="td-dark tabular text-xs text-slate-300">
                        {rec.downtime_hours !== null && rec.downtime_hours !== undefined ? `${rec.downtime_hours}h` : '—'}
                      </td>
                      <td className="td-dark text-xs">
                        {rec.triggers_health_reset ? (
                          <span className="rounded bg-cyan-500/20 px-2 py-0.5 text-cyan-200">Reset Applied</span>
                        ) : (
                          <span className="text-slate-400">No</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-white">
            Operations Dashboard
          </h2>
          <p className="mt-0.5 text-sm text-slate-400">
            Live machine anomaly monitoring and inspection prioritization
            computed from real NASA IMS vibration features.
          </p>
        </div>

        <button onClick={() => load(false)} className="btn-secondary">
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      <ErrorBanner message={error} onRetry={() => load(false)} />

      {data?.is_empty ? (
        <EmptyState
          title="No Machines Imported Yet"
          description="The MySQL database is currently empty. No fabricated statistics are displayed. Import the real NASA IMS dataset via Settings → Dataset Information (or run ml.db_loader) to populate machines and vibration features."
          action={
            <Link to="/settings" className="btn-primary">
              <Database className="h-4 w-4" />
              Open Dataset Settings
            </Link>
          }
        />
      ) : (
        <>
          {/* KPI Grid */}
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
            <KpiCard
              title="Total Machines"
              value={kpis.total_machines}
              subtitle={`${kpis.imported_datasets} IMS sets loaded`}
              icon={Cpu}
              accent="purple"
            />

            <KpiCard
              title="Low Anomaly"
              value={kpis.healthy_machines}
              subtitle="Lowest anomaly classification"
              icon={CheckCircle2}
              accent="cyan"
            />

            <KpiCard
              title="Moderate / Elevated Anomaly"
              value={(kpis.at_risk_machines || 0) + (kpis.watch_machines || 0)}
              subtitle={`${kpis.at_risk_machines || 0} elevated • ${kpis.watch_machines || 0} watch`}
              icon={AlertTriangle}
              accent="orange"
            />

            <KpiCard
              title="High Anomaly"
              value={kpis.critical_machines}
              subtitle="Priority inspection"
              icon={ShieldAlert}
              accent="red"
            />

            <KpiCard
              title="Active Alerts"
              value={kpis.active_alerts}
              subtitle={`${Number(kpis.total_anomalies || 0).toLocaleString()} anomalies logged`}
              icon={Bell}
              accent="orange"
            />

            <KpiCard
              title="Est. Health Score"
              value={
                kpis.overall_health_score !== null &&
                kpis.overall_health_score !== undefined
                  ? `${kpis.overall_health_score}%`
                  : '—'
              }
              subtitle="Higher = healthier (not failure %)"
              icon={CheckCircle2}
              accent="cyan"
            />

            <KpiCard
              title="Avg Anomaly Index"
              value={
                kpis.avg_anomaly_index !== null &&
                kpis.avg_anomaly_index !== undefined
                  ? `${kpis.avg_anomaly_index}`
                  : '—'
              }
              subtitle={`${kpis.documented_defect_machines || 0} README defects • ${Number(kpis.total_feature_rows || 0).toLocaleString()} snaps`}
              icon={Activity}
              accent="blue"
            />
          </div>

          {/* Charts Row */}
          <div className="grid gap-6 xl:grid-cols-12">
            <div className="card p-5 xl:col-span-8">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-base font-bold text-white">
                    AC RMS Vibration Trends (Highest Anomaly Bearings)
                  </h3>

                  <p className="text-xs text-slate-400">
                    DC-centered RMS amplitude across wall-clock elapsed hours
                    (real NASA IMS sensor snapshots)
                  </p>
                </div>

                <Link
                  to="/analytics"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-violet-300 hover:text-violet-200"
                >
                  Full Analytics <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              {mergedTrends.length === 0 ? (
                <div className="py-16 text-center text-sm text-slate-400">
                  No vibration feature series found yet.
                </div>
              ) : (
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart
                      data={mergedTrends}
                      margin={{ top: 8, right: 16, bottom: 8, left: 4 }}
                    >
                      <CartesianGrid
                        strokeDasharray="3 3"
                        stroke="#1E293B"
                      />

                      <XAxis
                        dataKey="elapsed_hours"
                        stroke="#94A3B8"
                        tick={{ fontSize: 11 }}
                        label={{
                          value: 'Elapsed Hours',
                          position: 'insideBottom',
                          offset: -4,
                          fill: '#94A3B8',
                          fontSize: 11,
                        }}
                      />

                      <YAxis stroke="#94A3B8" tick={{ fontSize: 11 }} />

                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E162E',
                          border: '1px solid #334155',
                          borderRadius: 12,
                          color: '#E2E8F0',
                          fontSize: 12,
                        }}
                      />

                      <Legend wrapperStyle={{ fontSize: 12 }} />

                      {(data?.vibration_trends || []).map((s, idx) => (
                        <Line
                          key={s.machine_code}
                          type="monotone"
                          dataKey={s.machine_code}
                          stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                          strokeWidth={2}
                          dot={false}
                          connectNulls
                        />
                      ))}
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="card p-5 xl:col-span-4">
              <h3 className="text-base font-bold text-white">
                Anomaly Distribution
              </h3>

              <p className="text-xs text-slate-400">
                Breakdown by latest ML anomaly classification
              </p>

              {pieData.length === 0 ? (
                <div className="py-16 text-center text-sm text-slate-400">
                  Run ML predictions to populate status distribution.
                </div>
              ) : (
                <div className="h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={pieData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={58}
                        outerRadius={88}
                        paddingAngle={3}
                      >
                        {pieData.map((entry) => (
                          <Cell
                            key={entry.key}
                            fill={entry.color}
                            stroke="#0E162E"
                            strokeWidth={2}
                          />
                        ))}
                      </Pie>

                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E162E',
                          border: '1px solid #334155',
                          borderRadius: 12,
                          color: '#E2E8F0',
                          fontSize: 12,
                        }}
                      />

                      <Legend wrapperStyle={{ fontSize: 12 }} />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}

              <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
                {(data?.health_distribution || []).map((item) => (
                  <div
                    key={item.key}
                    className="flex items-center justify-between rounded-lg bg-navy-900/70 px-3 py-1.5"
                  >
                    <span className="flex items-center gap-1.5 text-slate-300">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: item.color }}
                      />
                      {item.name}
                    </span>

                    <span className="tabular font-semibold text-white">
                      {item.value}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Bottom Row */}
          <div className="grid gap-6 xl:grid-cols-12">
            <div className="card overflow-hidden xl:col-span-7">
              <div className="flex items-center justify-between border-b border-navy-700/70 px-5 py-4">
                <div>
                  <h3 className="text-base font-bold text-white">
                    Machine Anomaly Ranking
                  </h3>

                  <p className="text-xs text-slate-400">
                    Sorted by highest anomaly severity for inspection prioritization
                  </p>
                </div>

                <Link
                  to="/machines"
                  className="text-xs font-semibold text-violet-300 hover:text-violet-200"
                >
                  View All
                </Link>
              </div>

              <div className="table-scroll">
                <table className="w-full min-w-[600px]">
                  <thead>
                    <tr className="bg-navy-900/60">
                      <th className="th-dark">#</th>
                      <th className="th-dark">Machine</th>
                      <th className="th-dark">Set</th>
                      <th className="th-dark">Est. Health</th>
                      <th className="th-dark">Anomaly Index</th>
                      <th className="th-dark">Status</th>
                      <th className="th-dark">Alerts</th>
                      <th className="th-dark text-right">Action</th>
                    </tr>
                  </thead>

                  <tbody>
                    {(data?.risk_ranking || []).slice(0, 8).map((m, idx) => (
                      <tr
                        key={m.id}
                        className="transition hover:bg-navy-800/60"
                      >
                        <td className="td-dark tabular text-xs text-slate-400">
                          {idx + 1}
                        </td>

                        <td className="td-dark">
                          <p className="font-semibold text-white">
                            {m.machine_code}
                          </p>

                          <p className="max-w-[200px] truncate text-xs text-slate-400">
                            {m.has_failure_history ? (
                              <span className="text-amber-300">{m.documented_outcome}</span>
                            ) : (
                              m.documented_outcome || m.name
                            )}
                          </p>
                        </td>

                        <td className="td-dark text-xs text-slate-300">
                          {m.experiment_code || 'Manual'}
                        </td>

                        <td className="td-dark tabular font-semibold text-cyan-300">
                          {m.health_score !== null &&
                          m.health_score !== undefined
                            ? `${Number(m.health_score).toFixed(1)}%`
                            : 'N/A'}
                        </td>

                        <td className="td-dark">
                          <div className="flex items-center gap-2">
                            <span className="tabular font-semibold text-white">
                              {m.anomaly_index !== null &&
                              m.anomaly_index !== undefined
                                ? `${Number(m.anomaly_index).toFixed(1)}`
                                : 'N/A'}
                            </span>

                            {m.anomaly_index !== null &&
                              m.anomaly_index !== undefined && (
                                <div className="h-1.5 w-14 overflow-hidden rounded-full bg-navy-700">
                                  <div
                                    className="h-full rounded-full"
                                    style={{
                                      width: `${Math.max(
                                        4,
                                        Math.min(100, Number(m.anomaly_index))
                                      )}%`,
                                      backgroundColor:
                                        m.risk_level === 'critical'
                                          ? '#EF4444'
                                          : m.risk_level === 'at_risk'
                                            ? '#F97316'
                                            : m.risk_level === 'watch'
                                              ? '#3B82F6'
                                              : '#22D3EE',
                                    }}
                                  />
                                </div>
                              )}
                          </div>
                        </td>

                        <td className="td-dark">
                          <RiskBadge level={m.risk_level} />
                        </td>

                        <td className="td-dark tabular text-xs font-semibold text-orange-300">
                          {m.active_alerts}
                        </td>

                        <td className="td-dark text-right">
                          <Link
                            to={`/machines/${m.id}`}
                            className="text-xs font-semibold text-cyan-300 hover:text-cyan-200"
                          >
                            Inspect →
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="card overflow-hidden xl:col-span-5">
              <div className="flex items-center justify-between border-b border-navy-700/70 px-5 py-4">
                <div>
                  <h3 className="text-base font-bold text-white">
                    Recent Prediction Activity
                  </h3>

                  <p className="text-xs text-slate-400">
                    Latest real inference &amp; replay runs
                  </p>
                </div>

                <Link
                  to="/prediction"
                  className="text-xs font-semibold text-violet-300 hover:text-violet-200"
                >
                  Run New
                </Link>
              </div>

              <div className="divide-y divide-navy-700/50">
                {(data?.recent_predictions || []).length === 0 ? (
                  <p className="px-5 py-12 text-center text-sm text-slate-400">
                    No predictions recorded yet.
                  </p>
                ) : (
                  data.recent_predictions.slice(0, 7).map((p) => (
                    <div
                      key={p.id}
                      className="flex items-center justify-between gap-3 px-5 py-3.5 transition hover:bg-navy-800/40"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <Link
                            to={`/machines/${p.machine_id}`}
                            className="font-semibold text-white hover:text-violet-300"
                          >
                            {p.machine_code}
                          </Link>

                          {p.is_replay_mode ? (
                            <span className="rounded bg-indigo-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-indigo-300">
                              REPLAY
                            </span>
                          ) : null}
                        </div>

                        <p className="truncate text-xs text-slate-400">
                          {p.model_name} •{' '}
                          {p.output_kind === 'anomaly_risk_estimate'
                            ? 'Anomaly Risk'
                            : p.output_kind === 'proxy_degradation_probability'
                              ? 'Proxy Prob'
                              : 'Baseline'}
                        </p>

                        <p className="text-[11px] text-slate-500">
                          Snapshot: {p.snapshot_timestamp}
                        </p>
                      </div>

                      <div className="shrink-0 text-right">
                        <RiskBadge level={p.risk_level} />

                        <p className="tabular mt-1 text-xs text-slate-300">
                          Anomaly Score:{' '}
                          <strong className="text-white">
                            {Number(p.risk_score).toFixed(1)}
                          </strong>
                          /100
                        </p>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
