import { useEffect, useState } from 'react';
import { CheckCircle2, Download, FileText, Filter } from 'lucide-react';
import { apiRequest, downloadReport } from '../api/client';
import { ErrorBanner } from '../components/UI';

const REPORT_TYPES = [
  { key: 'machines', title: 'Machine Health Report', desc: 'Bearing specs, health score, risk level, documented outcomes, and NULL unavailable fields.' },
  { key: 'predictions', title: 'Prediction & Risk Report', desc: 'Historical inference logs, replay mode flags, confidence indicators, and lead time estimates.' },
  { key: 'maintenance', title: 'Maintenance History Report', desc: 'All manually logged inspections, repairs, downtime hours, and health reset events.' },
  { key: 'models', title: 'Model Performance Report', desc: 'Leakage-free LOEO comparison metrics: precision, recall, F1, ROC-AUC, false alarms/day.' },
];

export default function ReportsPage() {
  const [machines, setMachines] = useState([]);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [machineId, setMachineId] = useState('');
  const [busyKey, setBusyKey] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    apiRequest('/machines')
      .then((res) => setMachines(res.machines || []))
      .catch(() => setMachines([]));
  }, []);

  const handleExport = async (type) => {
    const key = `${type}-pdf`;
    setBusyKey(key);
    setError('');
    setNotice('');
    try {
      const filename = await downloadReport(type, { date_from: dateFrom, date_to: dateTo, machine_id: machineId });
      setNotice(`Exported real report: ${filename}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusyKey('');
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold text-white">Reports &amp; Exports</h2>
        <p className="mt-0.5 text-sm text-slate-400">
          Generate professional PDF (ReportLab) reports directly from MySQL with real-data disclaimers.
        </p>
      </div>

      {/* Filters */}
      <div className="card p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-bold text-white">
          <Filter className="h-4 w-4 text-violet-400" /> Report Filters (Optional)
        </h3>
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="rep-machine" className="label-dark">Machine Filter</label>
            <select id="rep-machine" value={machineId} onChange={(e) => setMachineId(e.target.value)} className="input-dark">
              <option value="">All Machines</option>
              {machines.map((m) => <option key={m.id} value={m.id}>{m.machine_code} — {m.name}</option>)}
            </select>
          </div>
          <div>
            <label htmlFor="rep-from" className="label-dark">Date From</label>
            <input id="rep-from" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="input-dark" />
          </div>
          <div>
            <label htmlFor="rep-to" className="label-dark">Date To</label>
            <input id="rep-to" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="input-dark" />
          </div>
        </div>
      </div>

      {notice && (
        <div className="flex items-center gap-2 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-sm text-cyan-200">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          {notice}
        </div>
      )}
      <ErrorBanner message={error} />

      <div className="grid gap-5 md:grid-cols-2">
        {REPORT_TYPES.map((rt) => (
          <div key={rt.key} className="card-hover flex flex-col justify-between p-6">
            <div>
              <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-violet-500/35 bg-violet-500/15 text-violet-300">
                <FileText className="h-5 w-5" />
              </div>
              <h3 className="mt-4 text-lg font-bold text-white">{rt.title}</h3>
              <p className="mt-1 text-sm text-slate-400">{rt.desc}</p>
            </div>

            <div className="mt-6 flex flex-wrap gap-3">
              <button
                onClick={() => handleExport(rt.key)}
                disabled={Boolean(busyKey)}
                className="btn-primary w-full"
              >
                <Download className="h-4 w-4" />
                {busyKey === `${rt.key}-pdf` ? 'Generating PDF...' : 'Export PDF'}
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-navy-700/80 bg-navy-900/70 p-4 text-xs text-slate-400">
        <strong className="text-slate-200">Compliance Note:</strong> Every exported PDF report automatically includes the NASA IMS source attribution, flags unavailable physical measurements as <code className="font-mono">N/A</code>, distinguishes anomaly scores from confirmed failure probabilities, and states that predictive maintenance does not prevent 100% of failures.
      </div>
    </div>
  );
}
