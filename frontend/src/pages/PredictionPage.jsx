import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Clock,
  GitCompare,
  History,
  Info,
  Play,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, LoadingState, RiskBadge } from '../components/UI';

const MODEL_OPTIONS = [
  { value: 'anomaly_isolation_forest', label: 'Isolation Forest (Anomaly Detection)', desc: 'Unsupervised — outputs anomaly risk score (NOT failure probability).' },
  { value: 'supervised_rf', label: 'Random Forest Classifier', desc: 'Supervised on proxy late-stage degradation labels (calibrated prob).' },
  { value: 'supervised_gb', label: 'Gradient Boosting Classifier', desc: 'Supervised boosting on proxy degradation labels.' },
  { value: 'baseline', label: 'Elapsed-Time Baseline', desc: 'Naive usage-age baseline (ignores actual vibration signals).' },
];

export default function PredictionPage() {
  const { hasRole } = useAuth();
  const [searchParams] = useSearchParams();
  const canRun = hasRole('Admin', 'Maintenance Manager');

  const [machines, setMachines] = useState([]);
  const [machineId, setMachineId] = useState(searchParams.get('machine_id') || '');
  const [modelType, setModelType] = useState('anomaly_isolation_forest');
  const [snapshots, setSnapshots] = useState([]);
  const [replayMode, setReplayMode] = useState(false);
  const [asOfTs, setAsOfTs] = useState('');

  const [result, setResult] = useState(null);
  const [comparisons, setComparisons] = useState([]);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const loadInit = async () => {
      setLoading(true);
      try {
        const [mRes, pRes] = await Promise.all([apiRequest('/machines'), apiRequest('/predictions?limit=20')]);
        const list = mRes.machines || [];
        setMachines(list);
        setHistory(pRes.predictions || []);
        if (!machineId && list.length > 0) setMachineId(String(list[0].id));
      } catch (err) {
        setError(err.message);
      } finally {
        setLoading(false);
      }
    };
    loadInit();
  }, []);

  useEffect(() => {
    if (!machineId) return;
    apiRequest(`/machines/${machineId}/snapshots`)
      .then((res) => {
        const snaps = res.snapshots || [];
        setSnapshots(snaps);
        if (snaps.length > 0) setAsOfTs(snaps[snaps.length - 1].recorded_at);
        else setAsOfTs('');
      })
      .catch(() => setSnapshots([]));
  }, [machineId]);

  const handleRun = async () => {
    if (!machineId) return;
    setError('');
    setRunning(true);
    try {
      const body = {
        machine_id: Number(machineId),
        model_type: modelType,
        persist: true,
        ...(replayMode && asOfTs ? { as_of_timestamp: asOfTs } : {}),
      };
      const res = await apiRequest('/predictions/run', { method: 'POST', body });
      setResult(res.prediction);
      const pRes = await apiRequest('/predictions?limit=20');
      setHistory(pRes.predictions || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setRunning(false);
    }
  };

  const handleCompare = async () => {
    if (!machineId) return;
    setError('');
    setComparing(true);
    try {
      const body = {
        machine_id: Number(machineId),
        ...(replayMode && asOfTs ? { as_of_timestamp: asOfTs } : {}),
      };
      const res = await apiRequest('/predictions/compare-models', { method: 'POST', body });
      setComparisons(res.comparisons || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setComparing(false);
    }
  };

  if (loading) return <LoadingState label="Loading prediction workspace..." />;

  const selectedMachine = machines.find((m) => String(m.id) === String(machineId));
  const factorChartData = (result?.contributing_factors || []).map((f) => ({
    feature: f.feature.replace(/_/g, ' '),
    z_score: f.z_score,
    abs_z: Math.abs(f.z_score),
    explanation: f.explanation,
  }));

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">ML Failure Risk &amp; Anomaly Prediction</h2>
        <p className="mt-0.5 text-sm text-slate-400">
          Execute real-time inference or leakage-free offline historical replay across trained NASA IMS models.
        </p>
      </div>

      {!canRun && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-4 text-sm text-amber-200">
          Read-only view: Running new predictions requires <strong>Admin</strong> or <strong>Maintenance Manager</strong> permissions.
        </div>
      )}

      <ErrorBanner message={error} />

      {/* Control Panel */}
      <div className="card p-5">
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="lg:col-span-4">
            <label htmlFor="pred-machine" className="label-dark">Target Machine</label>
            <select
              id="pred-machine"
              value={machineId}
              onChange={(e) => {
                setMachineId(e.target.value);
                setResult(null);
                setComparisons([]);
              }}
              className="input-dark"
            >
              {machines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.machine_code} — {m.name} ({m.snapshot_count || 0} snaps)
                </option>
              ))}
            </select>
            {selectedMachine && (
              <p className="mt-1.5 text-xs text-slate-400">
                Outcome: {selectedMachine.documented_outcome || 'No documented defect / cold-start'}
              </p>
            )}
          </div>

          <div className="lg:col-span-4">
            <label htmlFor="pred-model" className="label-dark">ML Approach</label>
            <select id="pred-model" value={modelType} onChange={(e) => setModelType(e.target.value)} className="input-dark">
              {MODEL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
            <p className="mt-1.5 text-xs text-slate-400">
              {MODEL_OPTIONS.find((o) => o.value === modelType)?.desc}
            </p>
          </div>

          <div className="flex flex-col justify-between lg:col-span-4">
            <div>
              <label className="mb-1.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <input
                  type="checkbox"
                  checked={replayMode}
                  onChange={(e) => setReplayMode(e.target.checked)}
                  className="h-4 w-4 rounded accent-violet-500"
                />
                <History className="h-3.5 w-3.5 text-violet-400" />
                Offline Historical Replay Mode
              </label>
              {replayMode ? (
                <select
                  value={asOfTs}
                  onChange={(e) => setAsOfTs(e.target.value)}
                  disabled={snapshots.length === 0}
                  className="input-dark text-xs font-mono"
                >
                  {snapshots.length === 0 && <option value="">No snapshots available</option>}
                  {snapshots.map((s) => (
                    <option key={s.recorded_at} value={s.recorded_at}>
                      {s.recorded_at} ({s.elapsed_hours} hrs)
                    </option>
                  ))}
                </select>
              ) : (
                <p className="rounded-xl border border-navy-700/70 bg-navy-900/60 px-3 py-2.5 text-xs text-slate-400">
                  Scoring latest real snapshot available for this machine.
                </p>
              )}
            </div>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap gap-3 border-t border-navy-700/60 pt-4">
          <button onClick={handleRun} disabled={!canRun || running || !machineId} className="btn-primary">
            <Play className="h-4 w-4" />
            {running ? 'Analyzing Vibration Features...' : 'Run Prediction'}
          </button>
          <button onClick={handleCompare} disabled={!canRun || comparing || !machineId} className="btn-secondary">
            <GitCompare className="h-4 w-4" />
            {comparing ? 'Comparing Models...' : 'Compare All 4 Models'}
          </button>
        </div>
      </div>

      {/* Single Prediction Output */}
      {result && (
        <div className="space-y-5">
          {/* Warnings */}
          {result.warnings?.length > 0 && (
            <div className="space-y-2 rounded-2xl border border-amber-500/35 bg-amber-500/10 p-4 text-xs text-amber-100">
              <div className="flex items-center gap-2 font-bold text-amber-300">
                <AlertTriangle className="h-4 w-4" /> Methodological Warnings &amp; Data Limitations
              </div>
              <ul className="list-disc space-y-1 pl-5">
                {result.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Result Metric Cards */}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <div className="card p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Risk Level &amp; Score</p>
              <div className="mt-2 flex items-center justify-between">
                <p className="tabular text-3xl font-extrabold text-white">
                  {result.risk_score !== null && result.risk_score !== undefined ? `${result.risk_score.toFixed(1)}` : 'N/A'}
                  <span className="text-base font-normal text-slate-400">/100</span>
                </p>
                <RiskBadge level={result.risk_level} />
              </div>
              <p className="mt-2 text-xs text-slate-400">
                Output: <strong className="text-violet-300">{result.output_kind.replace(/_/g, ' ')}</strong>
              </p>
            </div>

            <div className="card p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Model Confidence (Data Quality)</p>
              <div className="mt-2 flex items-baseline gap-2">
                <p className="tabular text-3xl font-extrabold text-cyan-300">
                  {Math.round((result.model_confidence || 0) * 100)}%
                </p>
                <span className="rounded bg-cyan-500/15 px-2 py-0.5 text-xs font-semibold capitalize text-cyan-200">
                  {result.confidence_label.replace('_', ' ')}
                </span>
              </div>
              <p className="mt-2 text-[11px] text-slate-400">
                Distinct from failure probability — reflects snapshot count, margin, and label proxy uncertainty.
              </p>
            </div>

            <div className="card p-5">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Calibrated Failure Probability</p>
              <p className="tabular mt-2 text-3xl font-extrabold text-violet-300">
                {result.calibrated_probability !== null && result.calibrated_probability !== undefined
                  ? `${(result.calibrated_probability * 100).toFixed(1)}%`
                  : 'N/A'}
              </p>
              <p className="mt-2 text-[11px] text-slate-400">
                {result.calibrated_probability === null
                  ? 'Withheld: anomaly/baseline scores are not failure probabilities.'
                  : 'Proxy late-stage degradation probability (not guaranteed failure).'}
              </p>
            </div>

            <div className="card p-5">
              <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
                <Clock className="h-3.5 w-3.5 text-orange-400" /> Estimated Lead Time
              </p>
              <p className="tabular mt-2 text-3xl font-extrabold text-orange-300">
                {result.estimated_lead_time_hours !== null && result.estimated_lead_time_hours !== undefined
                  ? `${result.estimated_lead_time_hours} hrs`
                  : 'Withheld'}
              </p>
              <p className="mt-2 text-[11px] text-slate-400">{result.lead_time_note}</p>
            </div>
          </div>

          {/* Explainable Feature Contributions */}
          <div className="grid gap-6 xl:grid-cols-12">
            <div className="card p-5 xl:col-span-7">
              <h3 className="flex items-center gap-2 text-base font-bold text-white">
                <Sparkles className="h-4.5 w-4.5 text-violet-400" /> Top Contributing Vibration Factors (Baseline Z-Scores)
              </h3>
              <p className="mt-0.5 text-xs text-slate-400">
                Computed directly from this machine&apos;s snapshot vs its early healthy baseline ({result.snapshots_analyzed} snapshots analyzed).
              </p>
              {factorChartData.length === 0 ? (
                <p className="py-12 text-center text-sm text-slate-400">No baseline feature deviations available.</p>
              ) : (
                <div className="mt-4 h-64 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={factorChartData} layout="vertical" margin={{ left: 30, right: 20, top: 8, bottom: 8 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                      <XAxis type="number" stroke="#94A3B8" tick={{ fontSize: 11 }} />
                      <YAxis dataKey="feature" type="category" width={135} stroke="#94A3B8" tick={{ fontSize: 11 }} />
                      <Tooltip contentStyle={{ backgroundColor: '#0E162E', border: '1px solid #334155', borderRadius: 12, color: '#E2E8F0', fontSize: 12 }} />
                      <Bar dataKey="z_score" name="Std Dev Shift (z)" radius={[0, 6, 6, 0]}>
                        {factorChartData.map((entry, idx) => (
                          <Cell key={idx} fill={entry.z_score >= 0 ? '#F97316' : '#38BDF8'} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            <div className="card overflow-hidden xl:col-span-5">
              <div className="border-b border-navy-700/70 px-5 py-4">
                <h3 className="flex items-center gap-2 text-base font-bold text-white">
                  <Info className="h-4 w-4 text-cyan-400" /> Human-Readable Explanation
                </h3>
              </div>
              <div className="divide-y divide-navy-700/50 p-2">
                {(result.contributing_factors || []).length === 0 ? (
                  <p className="p-6 text-sm text-slate-400">Insufficient baseline data to explain deviations.</p>
                ) : (
                  result.contributing_factors.map((f, i) => (
                    <div key={i} className="px-3 py-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-white">{f.feature}</span>
                        <span className={`font-semibold ${f.z_score >= 0 ? 'text-orange-300' : 'text-cyan-300'}`}>
                          {f.z_score >= 0 ? '+' : ''}{f.z_score} σ
                        </span>
                      </div>
                      <p className="mt-0.5 text-slate-400">{f.explanation}</p>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Side-by-Side 4-Model Comparison */}
      {comparisons.length > 0 && (
        <div className="card overflow-hidden">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="flex items-center gap-2 text-base font-bold text-white">
              <GitCompare className="h-4.5 w-4.5 text-violet-400" /> Side-by-Side Model Comparison ({selectedMachine?.machine_code})
            </h3>
            <p className="text-xs text-slate-400">All 4 models evaluated on the exact same snapshot timestamp</p>
          </div>
          <div className="table-scroll">
            <table className="w-full min-w-[720px]">
              <thead>
                <tr className="bg-navy-900/60">
                  <th className="th-dark">Model</th>
                  <th className="th-dark">Output Type</th>
                  <th className="th-dark">Risk Score</th>
                  <th className="th-dark">Status</th>
                  <th className="th-dark">Proxy Prob</th>
                  <th className="th-dark">Model Conf</th>
                  <th className="th-dark">Lead Time</th>
                </tr>
              </thead>
              <tbody>
                {comparisons.map((c, idx) => (
                  <tr key={idx}>
                    <td className="td-dark font-semibold text-white">{c.model_name || c.model_type}</td>
                    <td className="td-dark text-xs text-slate-300">{c.error ? c.error : (c.output_kind || '').replace(/_/g, ' ')}</td>
                    <td className="td-dark tabular font-bold text-white">{c.risk_score !== null && c.risk_score !== undefined ? `${c.risk_score}/100` : 'N/A'}</td>
                    <td className="td-dark">{c.risk_level ? <RiskBadge level={c.risk_level} /> : '—'}</td>
                    <td className="td-dark tabular text-xs text-violet-300">{c.calibrated_probability !== null && c.calibrated_probability !== undefined ? `${(c.calibrated_probability * 100).toFixed(1)}%` : 'N/A'}</td>
                    <td className="td-dark tabular text-xs text-cyan-300">{c.model_confidence !== undefined ? `${Math.round(c.model_confidence * 100)}%` : '—'}</td>
                    <td className="td-dark text-xs text-slate-300">{c.estimated_lead_time_hours !== null && c.estimated_lead_time_hours !== undefined ? `${c.estimated_lead_time_hours} hrs` : 'Withheld'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Historical Predictions Log */}
      <div className="card overflow-hidden">
        <div className="border-b border-navy-700/70 px-5 py-4">
          <h3 className="flex items-center gap-2 text-base font-bold text-white">
            <ShieldAlert className="h-4 w-4 text-cyan-400" /> Recent Stored Predictions
          </h3>
        </div>
        <div className="table-scroll">
          <table className="w-full min-w-[740px]">
            <thead>
              <tr className="bg-navy-900/60">
                <th className="th-dark">Machine</th>
                <th className="th-dark">Model</th>
                <th className="th-dark">Snapshot</th>
                <th className="th-dark">Mode</th>
                <th className="th-dark">Risk</th>
                <th className="th-dark">Confidence</th>
                <th className="th-dark">Status</th>
              </tr>
            </thead>
            <tbody>
              {history.length === 0 ? (
                <tr><td colSpan={7} className="td-dark py-8 text-center text-sm text-slate-400">No predictions saved yet.</td></tr>
              ) : (
                history.map((p) => (
                  <tr key={p.id}>
                    <td className="td-dark font-semibold text-white">{p.machine_code}</td>
                    <td className="td-dark text-xs text-slate-300">{p.model_name}</td>
                    <td className="td-dark font-mono text-xs text-slate-400">{p.snapshot_timestamp}</td>
                    <td className="td-dark text-xs">
                      {p.is_replay_mode ? <span className="rounded bg-indigo-500/20 px-2 py-0.5 text-indigo-300">Replay</span> : <span className="text-slate-400">Live</span>}
                      {p.maintenance_reset_applied ? <span className="ml-1 rounded bg-cyan-500/20 px-1.5 py-0.5 text-cyan-300">Reset</span> : null}
                    </td>
                    <td className="td-dark tabular font-semibold text-white">{Number(p.risk_score).toFixed(1)}/100</td>
                    <td className="td-dark tabular text-xs text-cyan-300">{p.model_confidence ? `${Math.round(Number(p.model_confidence) * 100)}%` : '—'}</td>
                    <td className="td-dark"><RiskBadge level={p.risk_level} /></td>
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
