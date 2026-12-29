import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Clock,
  Info,
  Radio,
  Wrench,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, LoadingState, RiskBadge, formatNullable } from '../components/UI';

const METRICS = [
  { key: 'rms_ac', label: 'AC RMS (DC-centered)', color: '#A855F7' },
  { key: 'kurtosis', label: 'Kurtosis (Pearson)', color: '#F97316' },
  { key: 'crest_factor', label: 'Crest Factor', color: '#22D3EE' },
  { key: 'peak_to_peak', label: 'Peak-to-Peak', color: '#3B82F6' },
  { key: 'spectral_energy', label: 'FFT Spectral Energy', color: '#EF4444' },
  { key: 'bpfo_band_energy', label: 'BPFO Band (~236 Hz)', color: '#EAB308' },
  { key: 'bpfi_band_energy', label: 'BPFI Band (~297 Hz)', color: '#EC4899' },
];

export default function MachineDetailPage() {
  const { id } = useParams();
  const { hasRole } = useAuth();
  const isTechnician = hasRole('Technician');
  const [detail, setDetail] = useState(null);
  const [features, setFeatures] = useState([]);
  const [selectedMetric, setSelectedMetric] = useState('rms_ac');
  const [selectedSensor, setSelectedSensor] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await apiRequest(`/machines/${id}`);
        setDetail(res);
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [id]);

  useEffect(() => {
    const loadFeatures = async () => {
      try {
        const qs = new URLSearchParams({ max_points: '180' });
        if (selectedSensor) qs.set('sensor_id', selectedSensor);
        const res = await apiRequest(`/machines/${id}/features?${qs.toString()}`);
        setFeatures(res.series || []);
      } catch {
        setFeatures([]);
      }
    };
    loadFeatures();
  }, [id, selectedSensor]);

  if (loading) return <LoadingState label="Loading machine telemetry & history..." />;
  if (error || !detail) {
    return (
      <div className="space-y-4">
        <Link to="/machines" className="btn-secondary inline-flex"><ArrowLeft className="h-4 w-4" /> Back to Machines</Link>
        <ErrorBanner message={error || 'Machine not found'} />
      </div>
    );
  }

  const { machine, sensors, stats, latest_features, anomalies, maintenance_records, timeline, dataset_info } = detail;
  const metricMeta = METRICS.find((m) => m.key === selectedMetric) || METRICS[0];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link to="/machines" className="mb-2 inline-flex items-center gap-1.5 text-xs font-semibold text-violet-300 hover:text-violet-200">
            <ArrowLeft className="h-3.5 w-3.5" /> {isTechnician ? 'Back to Assigned Machines' : 'Back to Machines'}
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-2xl font-bold text-white">{machine.machine_code}</h2>
            <RiskBadge level={machine.risk_level} />
            <span className="rounded-lg border border-navy-700 bg-navy-800 px-2.5 py-0.5 text-xs text-slate-300">
              {machine.data_source === 'nasa_ims_real' ? 'NASA IMS Real Data' : 'Manual Registration'}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            {machine.name} • {machine.documented_outcome || 'No documented defect / cold-start asset'}
          </p>
        </div>

        {hasRole('Admin', 'Maintenance Manager') ? (
          <Link to={`/prediction?machine_id=${machine.id}`} className="btn-primary">
            <Activity className="h-4 w-4" />
            Run Prediction
          </Link>
        ) : (
          <Link to={`/maintenance?tab=history&action=new&machine_id=${machine.id}`} className="btn-primary">
            <Wrench className="h-4 w-4" />
            Log Inspection
          </Link>
        )}
      </div>

      {/* Cold-start / missing history notice */}
      {!machine.has_failure_history && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-500/35 bg-amber-500/10 p-4 text-xs text-amber-100">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <p className="font-semibold">Limited Failure History Notice</p>
            <p className="mt-0.5 text-amber-200/85">
              This asset does not have a documented end-of-test defect in the NASA IMS dataset. Any risk scores shown represent vibration anomaly/deviation estimates rather than confirmed failure predictions.
            </p>
          </div>
        </div>
      )}

      {/* Top Spec Cards */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5">
          <h3 className="mb-3 text-sm font-bold uppercase tracking-wider text-violet-300">Health &amp; Risk Summary</h3>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div className="rounded-xl bg-navy-900/75 p-3">
              <p className="text-xs text-slate-400">Est. Health Score</p>
              <p className="tabular mt-1 text-2xl font-bold text-cyan-300">
                {machine.health_score !== null && machine.health_score !== undefined ? `${Number(machine.health_score).toFixed(1)}%` : 'N/A'}
              </p>
              <p className="mt-0.5 text-[10px] text-slate-500">Higher = healthier</p>
            </div>
            <div className="rounded-xl bg-navy-900/75 p-3">
              <p className="text-xs text-slate-400">Anomaly Index</p>
              <p className="tabular mt-1 text-2xl font-bold text-orange-300">
                {machine.anomaly_index !== null && machine.anomaly_index !== undefined ? `${Number(machine.anomaly_index).toFixed(1)}` : 'N/A'}
              </p>
              <p className="mt-0.5 text-[10px] text-slate-500">Higher = more anomalous</p>
            </div>
            <div className="rounded-xl bg-navy-900/75 p-3">
              <p className="text-xs text-slate-400">Snapshots</p>
              <p className="tabular mt-1 font-semibold text-white">{Number(stats?.snapshots || 0).toLocaleString()}</p>
            </div>
            <div className="rounded-xl bg-navy-900/75 p-3">
              <p className="text-xs text-slate-400">Elapsed Span</p>
              <p className="tabular mt-1 font-semibold text-white">{formatNullable(machine.elapsed_experiment_hours, ' hrs')}</p>
            </div>
          </div>
        </div>

        <div className="card p-5">
          <h3 className="mb-3 text-sm font-bold uppercase tracking-wider text-cyan-300">Bearing &amp; Rig Specs</h3>
          <dl className="space-y-2 text-xs">
            {[
              ['Bearing Model', formatNullable(machine.bearing_model)],
              ['Position', formatNullable(machine.bearing_position)],
              ['Nominal Speed (Spec)', formatNullable(machine.nominal_rpm, ' RPM')],
              ['Nominal Radial Load (Spec)', formatNullable(machine.nominal_radial_load_lbs, ' lbs')],
              ['Lubrication', formatNullable(machine.lubrication_type)],
              ['Designed Life', machine.designed_life_revs ? `> ${Number(machine.designed_life_revs).toLocaleString()} revs` : 'N/A'],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between gap-2 border-b border-navy-700/40 pb-1.5">
                <dt className="text-slate-400">{k}</dt>
                <dd className="text-right font-medium text-slate-100">{v}</dd>
              </div>
            ))}
          </dl>
        </div>

        <div className="card p-5">
          <h3 className="mb-3 flex items-center gap-1.5 text-sm font-bold uppercase tracking-wider text-slate-300">
            <Info className="h-4 w-4 text-blue-400" /> Unavailable Fields (NULL)
          </h3>
          <dl className="space-y-2 text-xs">
            {[
              ['Temperature (°C)', machine.temperature_c, 'Not in IMS ASCII files'],
              ['Measured Load (N)', machine.measured_load_n, 'Constant nominal spec only'],
              ['Continuous Op Hours', machine.operating_hours, 'Unrecorded gaps between days'],
              ['Failure Onset Time', machine.explicit_failure_timestamp, 'End-of-test label only'],
            ].map(([k, val, reason]) => (
              <div key={k} className="rounded-lg border border-navy-700/60 bg-navy-900/60 px-3 py-2">
                <div className="flex justify-between">
                  <span className="text-slate-300">{k}</span>
                  <span className="font-mono font-semibold text-slate-400">{val === null || val === undefined ? 'NULL' : val}</span>
                </div>
                <p className="mt-0.5 text-[10px] text-slate-500">{reason}</p>
              </div>
            ))}
          </dl>
        </div>
      </div>

      {/* Vibration History Chart */}
      <div className="card p-5">
        <div className="mb-4 flex flex-wrap items-end justify-between gap-4">
          <div>
            <h3 className="text-base font-bold text-white">Historical Vibration Feature Trend</h3>
            <p className="text-xs text-slate-400">
              {dataset_info ? `Source: ${dataset_info.source_archive} (${dataset_info.first_timestamp} → ${dataset_info.last_timestamp})` : 'Real extracted sensor snapshots'}
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <div>
              <label className="label-dark">Feature</label>
              <select value={selectedMetric} onChange={(e) => setSelectedMetric(e.target.value)} className="input-dark py-1.5 text-xs">
                {METRICS.map((m) => (
                  <option key={m.key} value={m.key}>{m.label}</option>
                ))}
              </select>
            </div>
            {sensors.length > 1 && (
              <div>
                <label className="label-dark">Channel</label>
                <select value={selectedSensor} onChange={(e) => setSelectedSensor(e.target.value)} className="input-dark py-1.5 text-xs">
                  <option value="">Avg (All Channels)</option>
                  {sensors.map((s) => (
                    <option key={s.id} value={s.id}>{s.sensor_code} ({s.axis_label})</option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </div>

        {features.length === 0 ? (
          <p className="py-14 text-center text-sm text-slate-400">No vibration feature readings exist for this machine yet.</p>
        ) : (
          <div className="h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={features} margin={{ top: 8, right: 16, bottom: 8, left: 4 }}>
                <defs>
                  <linearGradient id="featGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor={metricMeta.color} stopOpacity={0.35} />
                    <stop offset="95%" stopColor={metricMeta.color} stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="elapsed_hours" stroke="#94A3B8" tick={{ fontSize: 11 }} />
                <YAxis stroke="#94A3B8" tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0E162E', border: '1px solid #334155', borderRadius: 12, color: '#E2E8F0', fontSize: 12 }} />
                <Area type="monotone" dataKey={selectedMetric} name={metricMeta.label} stroke={metricMeta.color} fill="url(#featGrad)" strokeWidth={2} />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Sensors & Latest Snapshot Features */}
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="flex items-center gap-2 text-base font-bold text-white">
              <Radio className="h-4.5 w-4.5 text-cyan-400" /> Sensors &amp; Latest Measurements
            </h3>
          </div>
          <div className="space-y-3 p-5">
            {sensors.length === 0 ? (
              <p className="text-sm text-slate-400">No sensors linked to this asset.</p>
            ) : (
              sensors.map((s) => {
                const lf = latest_features.find((f) => f.sensor_id === s.id);
                return (
                  <div key={s.id} className="rounded-xl border border-navy-700/70 bg-navy-900/70 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-sm font-bold text-white">{s.sensor_code}</span>
                      <span className="rounded-lg bg-cyan-500/15 px-2 py-0.5 text-[11px] font-semibold text-cyan-300">
                        Ch {s.channel_number} • {s.axis_label} • {s.sampling_rate_hz / 1000} kHz
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{s.sensor_type} • {s.daq_hardware}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">{s.unit_note}</p>
                    {lf && (
                      <div className="mt-3 grid grid-cols-4 gap-2 text-center text-xs">
                        <div className="rounded bg-navy-800 p-2"><span className="text-slate-400">AC RMS</span><p className="tabular font-semibold text-white">{Number(lf.rms_ac).toFixed(4)}</p></div>
                        <div className="rounded bg-navy-800 p-2"><span className="text-slate-400">Kurtosis</span><p className="tabular font-semibold text-orange-300">{Number(lf.kurtosis).toFixed(2)}</p></div>
                        <div className="rounded bg-navy-800 p-2"><span className="text-slate-400">Crest</span><p className="tabular font-semibold text-cyan-300">{Number(lf.crest_factor).toFixed(2)}</p></div>
                        <div className="rounded bg-navy-800 p-2"><span className="text-slate-400">Dom Hz</span><p className="tabular font-semibold text-violet-300">{Number(lf.dominant_freq_hz).toFixed(0)}</p></div>
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Chronological History Timeline */}
        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="flex items-center gap-2 text-base font-bold text-white">
              <Clock className="h-4.5 w-4.5 text-violet-400" /> Machine History Timeline
            </h3>
            <p className="text-xs text-slate-400">Real dataset milestones, anomalies, predictions, and manual maintenance</p>
          </div>
          <div className="max-h-[420px] space-y-3 overflow-y-auto p-5">
            {timeline.length === 0 ? (
              <p className="text-sm text-slate-400">No historical events recorded yet.</p>
            ) : (
              timeline.map((ev, i) => {
                const dotColor = ev.severity === 'critical' ? 'bg-red-500' : ev.severity === 'warning' ? 'bg-orange-400' : 'bg-cyan-400';
                return (
                  <div key={i} className="relative flex gap-3 border-l border-navy-700 pl-4">
                    <span className={`-ml-[21px] mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${dotColor}`} />
                    <div className="min-w-0 pb-2">
                      <p className="text-xs font-mono text-slate-500">{ev.timestamp}</p>
                      <p className="text-sm font-semibold text-white">{ev.title}</p>
                      <p className="text-xs text-slate-400">{ev.description}</p>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>

      {/* Maintenance Records & Anomalies */}
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="flex items-center gap-2 text-base font-bold text-white">
              <Wrench className="h-4 w-4 text-orange-400" /> Maintenance Records (Manual Entry Only)
            </h3>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[480px]">
              <thead><tr className="bg-navy-900/60"><th className="th-dark">Date</th><th className="th-dark">Type</th><th className="th-dark">Status</th><th className="th-dark">Reset</th></tr></thead>
              <tbody>
                {maintenance_records.length === 0 ? (
                  <tr><td colSpan={4} className="td-dark py-8 text-center text-xs text-slate-400">No manual maintenance records entered for this machine. (NASA IMS contains none.)</td></tr>
                ) : (
                  maintenance_records.map((mr) => (
                    <tr key={mr.id}>
                      <td className="td-dark text-xs font-mono">{mr.performed_at}</td>
                      <td className="td-dark text-xs capitalize">{mr.maintenance_type.replace('_', ' ')}</td>
                      <td className="td-dark text-xs capitalize">{mr.status}</td>
                      <td className="td-dark text-xs">{mr.triggers_health_reset ? 'Yes' : 'No'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="text-base font-bold text-white">Detected Anomalies ({anomalies.length})</h3>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[480px]">
              <thead><tr className="bg-navy-900/60"><th className="th-dark">Timestamp</th><th className="th-dark">Sensor</th><th className="th-dark">Severity</th><th className="th-dark">Review</th></tr></thead>
              <tbody>
                {anomalies.length === 0 ? (
                  <tr><td colSpan={4} className="td-dark py-8 text-center text-xs text-slate-400">No anomalies flagged on this machine.</td></tr>
                ) : (
                  anomalies.slice(0, 10).map((a) => (
                    <tr key={a.id}>
                      <td className="td-dark text-xs font-mono">{a.detected_at}</td>
                      <td className="td-dark text-xs">{a.sensor_code}</td>
                      <td className="td-dark tabular text-xs font-bold text-orange-300">{Number(a.normalized_severity).toFixed(1)}/100</td>
                      <td className="td-dark text-xs capitalize text-slate-300">{a.reviewed_status.replace('_', ' ')}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
