import { useEffect, useState } from 'react';
import { BarChart3, CheckCircle2, Info, ShieldAlert } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { ErrorBanner, LoadingState, RiskBadge } from '../components/UI';

export default function AnalyticsPage() {
  const { hasRole } = useAuth();
  const canReview = hasRole('Admin', 'Maintenance Manager');

  const [data, setData] = useState(null);
  const [anomalies, setAnomalies] = useState([]);
  const [statusFilter, setStatusFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const [aRes, anRes] = await Promise.all([
        apiRequest('/analytics'),
        apiRequest(`/anomalies?status=${statusFilter}&limit=50`),
      ]);
      setData(aRes);
      setAnomalies(anRes.anomalies || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [statusFilter]);

  const handleReview = async (id, reviewed_status) => {
    try {
      await apiRequest(`/anomalies/${id}/review`, { method: 'PATCH', body: { reviewed_status } });
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  if (loading) return <LoadingState label="Loading ML analytics & evaluation metrics..." />;

  const models = data?.models || [];
  const modelChartData = models.map((m) => ({
    name: m.model_name.replace(' Classifier', '').replace(' (Elapsed Time)', ''),
    Precision: m.precision_score !== null ? Number((m.precision_score * 100).toFixed(1)) : 0,
    Recall: m.recall_score !== null ? Number((m.recall_score * 100).toFixed(1)) : 0,
    F1: m.f1_score !== null ? Number((m.f1_score * 100).toFixed(1)) : 0,
    ROC_AUC: m.roc_auc !== null ? Number((m.roc_auc * 100).toFixed(1)) : 0,
  }));

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">Analytics &amp; ML Model Evaluation</h2>
        <p className="mt-0.5 text-sm text-slate-400">
          Real Leave-One-Experiment-Out evaluation metrics, anomaly distributions, and false-alarm tracking (no random split leakage).
        </p>
      </div>

      <ErrorBanner message={error} onRetry={load} />

      <div className="flex items-start gap-3 rounded-xl border border-indigo-500/35 bg-indigo-500/10 p-4 text-xs text-indigo-100">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-300" />
        <div>
          <p className="font-semibold text-white">Zero-Leakage Evaluation Disclosure</p>
          <p className="mt-0.5 text-indigo-200/85">
            Models are evaluated using held-out experiment cross-validation (Set 1, Set 2, Set 3 separated strictly). Because NASA IMS provides end-of-test defect notes rather than exact defect onset timestamps, supervised classification targets use clearly documented late-stage degradation proxy labels.
          </p>
        </div>
      </div>

      {/* Model Comparison Bar Chart */}
      <div className="card p-5">
        <h3 className="flex items-center gap-2 text-base font-bold text-white">
          <BarChart3 className="h-4.5 w-4.5 text-violet-400" /> Model Comparison (Held-Out Metrics %)
        </h3>
        {modelChartData.length === 0 ? (
          <p className="py-12 text-center text-sm text-slate-400">No trained model metrics stored yet. Run ml/train_models.py to evaluate models.</p>
        ) : (
          <div className="mt-4 h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={modelChartData} margin={{ top: 10, right: 20, bottom: 10, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                <XAxis dataKey="name" stroke="#94A3B8" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} stroke="#94A3B8" tick={{ fontSize: 11 }} />
                <Tooltip contentStyle={{ backgroundColor: '#0E162E', border: '1px solid #334155', borderRadius: 12, color: '#E2E8F0', fontSize: 12 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Precision" fill="#38BDF8" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Recall" fill="#A855F7" radius={[4, 4, 0, 0]} />
                <Bar dataKey="F1" fill="#22D3EE" radius={[4, 4, 0, 0]} />
                <Bar dataKey="ROC_AUC" name="ROC-AUC" fill="#F97316" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </div>

      {/* Model Details & Confusion Matrices */}
      <div className="grid gap-4 lg:grid-cols-2">
        {models.map((m) => {
          const cm = Array.isArray(m.confusion_matrix_json) ? m.confusion_matrix_json : null;
          return (
            <div key={m.id} className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h4 className="font-bold text-white">{m.model_name}</h4>
                  <p className="text-xs text-violet-300">{m.evaluation_scheme}</p>
                </div>
                <span className="rounded-lg border border-navy-700 bg-navy-900 px-2 py-0.5 text-[11px] font-mono text-slate-300">
                  {m.model_type}
                </span>
              </div>

              <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs sm:grid-cols-6">
                {[
                  ['Prec', m.precision_score !== null ? `${(m.precision_score * 100).toFixed(1)}%` : '—'],
                  ['Recall', m.recall_score !== null ? `${(m.recall_score * 100).toFixed(1)}%` : '—'],
                  ['F1', m.f1_score !== null ? `${(m.f1_score * 100).toFixed(1)}%` : '—'],
                  ['ROC-AUC', m.roc_auc !== null ? `${(m.roc_auc * 100).toFixed(1)}%` : '—'],
                  ['FA/Day', m.false_alarms_per_day !== null ? Number(m.false_alarms_per_day).toFixed(2) : '—'],
                  ['Lead (h)', m.mean_lead_time_hours !== null ? Number(m.mean_lead_time_hours).toFixed(1) : '—'],
                ].map(([k, v]) => (
                  <div key={k} className="rounded-lg bg-navy-900/75 p-2">
                    <span className="text-[10px] text-slate-400">{k}</span>
                    <p className="tabular mt-0.5 font-bold text-white">{v}</p>
                  </div>
                ))}
              </div>

              {cm && cm.length === 2 && (
                <div className="mt-4">
                  <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Confusion Matrix (Held-Out Sum)</p>
                  <div className="grid grid-cols-2 gap-2 text-center text-xs">
                    <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-2">
                      <span className="text-slate-400">TN</span>
                      <p className="tabular text-base font-bold text-cyan-200">{Number(cm[0][0]).toLocaleString()}</p>
                    </div>
                    <div className="rounded-lg border border-orange-500/30 bg-orange-500/10 p-2">
                      <span className="text-slate-400">FP (False Alarm)</span>
                      <p className="tabular text-base font-bold text-orange-200">{Number(cm[0][1]).toLocaleString()}</p>
                    </div>
                    <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-2">
                      <span className="text-slate-400">FN (Missed)</span>
                      <p className="tabular text-base font-bold text-red-200">{Number(cm[1][0]).toLocaleString()}</p>
                    </div>
                    <div className="rounded-lg border border-violet-500/30 bg-violet-500/10 p-2">
                      <span className="text-slate-400">TP (Detected)</span>
                      <p className="tabular text-base font-bold text-violet-200">{Number(cm[1][1]).toLocaleString()}</p>
                    </div>
                  </div>
                </div>
              )}

              {m.limitations_text && (
                <p className="mt-3 text-[11px] text-slate-400">
                  <strong className="text-slate-300">Limitations:</strong> {m.limitations_text}
                </p>
              )}
            </div>
          );
        })}
      </div>

      {/* Anomaly Trends & Machine Breakdown */}
      <div className="grid gap-6 xl:grid-cols-12">
        <div className="card p-5 xl:col-span-7">
          <h3 className="text-base font-bold text-white">Daily Anomaly Trend (Real Timestamps)</h3>
          {(data?.anomaly_trends || []).length === 0 ? (
            <p className="py-14 text-center text-sm text-slate-400">No anomaly timeline records yet.</p>
          ) : (
            <div className="mt-4 h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.anomaly_trends}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1E293B" />
                  <XAxis dataKey="day" stroke="#94A3B8" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#94A3B8" tick={{ fontSize: 11 }} />
                  <Tooltip contentStyle={{ backgroundColor: '#0E162E', border: '1px solid #334155', borderRadius: 12, color: '#E2E8F0', fontSize: 12 }} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line type="monotone" dataKey="anomaly_count" name="Anomalies" stroke="#F97316" strokeWidth={2} dot={false} />
                  <Line type="monotone" dataKey="marked_false_alarms" name="Marked False Alarms" stroke="#EF4444" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="card overflow-hidden xl:col-span-5">
          <div className="border-b border-navy-700/70 px-5 py-4">
            <h3 className="text-base font-bold text-white">Anomalies by Bearing Unit</h3>
          </div>
          <div className="max-h-[300px] overflow-y-auto">
            <table className="w-full">
              <thead><tr className="bg-navy-900/60"><th className="th-dark">Machine</th><th className="th-dark">Count</th><th className="th-dark">Max Sev</th><th className="th-dark">Risk</th></tr></thead>
              <tbody>
                {(data?.anomalies_by_machine || []).map((row) => (
                  <tr key={row.machine_code}>
                    <td className="td-dark text-xs font-semibold text-white">{row.machine_code}</td>
                    <td className="td-dark tabular text-xs text-orange-300">{row.anomaly_count}</td>
                    <td className="td-dark tabular text-xs text-slate-200">{row.max_severity ?? '—'}</td>
                    <td className="td-dark"><RiskBadge level={row.risk_level} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Human Anomaly Review Queue (False Alarm Tracking) */}
      <div className="card overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-navy-700/70 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-white">
              <ShieldAlert className="h-4.5 w-4.5 text-orange-400" /> Anomaly Verification &amp; False-Alarm Queue
            </h3>
            <p className="text-xs text-slate-400">Managers can label detected anomalies as confirmed abnormal or false alarms</p>
          </div>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-dark w-auto py-1.5 text-xs">
            <option value="all">All Statuses</option>
            <option value="unreviewed">Unreviewed</option>
            <option value="confirmed_abnormal">Confirmed Abnormal</option>
            <option value="false_alarm">False Alarm</option>
            <option value="maintenance_planned">Maintenance Planned</option>
          </select>
        </div>
        <div className="table-scroll">
          <table className="w-full min-w-[780px]">
            <thead>
              <tr className="bg-navy-900/60">
                <th className="th-dark">Detected At</th>
                <th className="th-dark">Machine / Sensor</th>
                <th className="th-dark">Severity</th>
                <th className="th-dark">Explanation</th>
                <th className="th-dark">Review Status</th>
                {canReview && <th className="th-dark text-right">Action</th>}
              </tr>
            </thead>
            <tbody>
              {anomalies.length === 0 ? (
                <tr><td colSpan={6} className="td-dark py-8 text-center text-sm text-slate-400">No anomalies match this filter.</td></tr>
              ) : (
                anomalies.slice(0, 25).map((a) => (
                  <tr key={a.id}>
                    <td className="td-dark font-mono text-xs">{a.detected_at}</td>
                    <td className="td-dark text-xs"><strong className="text-white">{a.machine_code}</strong><br /><span className="text-slate-400">{a.sensor_code}</span></td>
                    <td className="td-dark tabular text-xs font-bold text-orange-300">{Number(a.normalized_severity).toFixed(1)}/100</td>
                    <td className="td-dark max-w-[260px] truncate text-xs text-slate-300">{a.explanation || 'Abnormal deviation from baseline.'}</td>
                    <td className="td-dark text-xs capitalize text-slate-200">{a.reviewed_status.replace('_', ' ')}</td>
                    {canReview && (
                      <td className="td-dark text-right">
                        <div className="inline-flex gap-1.5">
                          <button onClick={() => handleReview(a.id, 'confirmed_abnormal')} className="rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/20">
                            <CheckCircle2 className="mr-0.5 inline h-3 w-3" /> Confirm
                          </button>
                          <button onClick={() => handleReview(a.id, 'false_alarm')} className="rounded-lg border border-red-500/40 bg-red-500/10 px-2 py-1 text-[11px] font-semibold text-red-200 hover:bg-red-500/20">
                            False Alarm
                          </button>
                        </div>
                      </td>
                    )}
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
