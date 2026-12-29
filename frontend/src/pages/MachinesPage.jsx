import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Cpu, Plus, Search } from 'lucide-react';
import { apiRequest } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { EmptyState, ErrorBanner, LoadingState, Modal, RiskBadge } from '../components/UI';

export default function MachinesPage() {
  const { hasRole } = useAuth();
  const isTechnician = hasRole('Technician');
  const [machines, setMachines] = useState([]);
  const [emptyNote, setEmptyNote] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const [riskFilter, setRiskFilter] = useState('all');
  const [expFilter, setExpFilter] = useState('all');

  // Add Machine Modal (Admin only)
  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState({ machine_code: '', name: '', machine_type: 'Workshop Rotating Asset', bearing_model: '', location: '', notes: '' });
  const [saving, setSaving] = useState(false);
  const [formErr, setFormErr] = useState('');

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set('search', search.trim());
      if (riskFilter !== 'all') qs.set('risk_level', riskFilter);
      if (expFilter !== 'all') qs.set('experiment_code', expFilter);
      const res = await apiRequest(`/machines?${qs.toString()}`);
      setMachines(res.machines || []);
      setEmptyNote(res.note || '');
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [search, riskFilter, expFilter]);

  useEffect(() => {
    const id = setTimeout(load, 200);
    return () => clearTimeout(id);
  }, [load]);

  const handleAddMachine = async (e) => {
    e.preventDefault();
    setFormErr('');
    setSaving(true);
    try {
      await apiRequest('/machines', { method: 'POST', body: form });
      setAddOpen(false);
      setForm({ machine_code: '', name: '', machine_type: 'Workshop Rotating Asset', bearing_model: '', location: '', notes: '' });
      await load();
    } catch (err) {
      setFormErr(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-2xl font-bold text-white">
            {isTechnician ? 'Assigned Machines' : 'Machines & Bearing Units'}
          </h2>
          <p className="mt-0.5 text-sm text-slate-400">
            {isTechnician
              ? 'View bearing units currently assigned to your inspection schedule.'
              : 'Browse real NASA IMS bearing test units and manually registered assets.'}
          </p>
        </div>
        {hasRole('Admin') && (
          <button onClick={() => setAddOpen(true)} className="btn-primary">
            <Plus className="h-4 w-4" />
            Register New Machine
          </button>
        )}
      </div>

      {/* Filters */}
      <div className="card grid gap-4 p-4 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <label htmlFor="m-search" className="label-dark">Search</label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-slate-500" />
            <input
              id="m-search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search code, name, or defect outcome..."
              className="input-dark pl-9"
            />
          </div>
        </div>
        <div>
          <label htmlFor="m-risk" className="label-dark">Risk Level</label>
          <select id="m-risk" value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)} className="input-dark">
            <option value="all">All Risk Levels</option>
            <option value="critical">Critical</option>
            <option value="at_risk">At Risk</option>
            <option value="watch">Watch</option>
            <option value="healthy">Healthy</option>
            <option value="unknown">Unknown / No Data</option>
          </select>
        </div>
        <div>
          <label htmlFor="m-exp" className="label-dark">Experiment Set</label>
          <select id="m-exp" value={expFilter} onChange={(e) => setExpFilter(e.target.value)} className="input-dark">
            <option value="all">All Sets</option>
            <option value="Set_1">Set 1 (2003)</option>
            <option value="Set_2">Set 2 (Feb 2004)</option>
            <option value="Set_3">Set 3 (Mar–Apr 2004)</option>
          </select>
        </div>
      </div>

      <ErrorBanner message={error} onRetry={load} />

      {loading ? (
        <LoadingState label="Loading machine inventory..." />
      ) : machines.length === 0 ? (
        <EmptyState
          title={isTechnician ? 'No Assigned Machines' : 'No Matching Machines'}
          description={
            isTechnician
              ? emptyNote || 'No machines are currently assigned to your technician account.'
              : 'Try clearing your search or risk filter, or import the NASA IMS dataset in Settings.'
          }
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {machines.map((m) => (
            <Link
              key={m.id}
              to={`/machines/${m.id}`}
              className="card-hover flex flex-col justify-between p-5"
            >
              <div>
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-violet-500/30 bg-violet-500/15 text-violet-300">
                      <Cpu className="h-5 w-5" />
                    </div>
                    <div>
                      <h3 className="font-bold text-white">{m.machine_code}</h3>
                      <p className="text-xs text-slate-400">{m.experiment_code ? m.experiment_code.replace('_', ' ') : 'Manual Asset'}</p>
                    </div>
                  </div>
                  <RiskBadge level={m.risk_level} />
                </div>

                <p className="mt-3 text-sm font-medium text-slate-200">{m.name}</p>
                <p className="mt-1 text-xs text-slate-400">
                  {m.bearing_model || 'Bearing model unspecified'} • {m.sensor_count} sensor channel{m.sensor_count === 1 ? '' : 's'}
                </p>

                <div className="mt-4 grid grid-cols-3 gap-2 rounded-xl bg-navy-900/75 p-3 text-center text-xs">
                  <div>
                    <p className="text-slate-500">Est. Health</p>
                    <p className="tabular mt-0.5 text-sm font-bold text-cyan-300">
                      {m.health_score !== null && m.health_score !== undefined ? `${Number(m.health_score).toFixed(1)}%` : 'N/A'}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-500">Anomaly Idx</p>
                    <p className="tabular mt-0.5 text-sm font-bold text-orange-300">
                      {m.anomaly_index !== null && m.anomaly_index !== undefined ? `${Number(m.anomaly_index).toFixed(1)}` : 'N/A'}
                    </p>
                  </div>
                  <div>
                    <p className="text-slate-500">Snapshots</p>
                    <p className="tabular mt-0.5 text-sm font-bold text-white">{Number(m.snapshot_count || 0).toLocaleString()}</p>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-navy-700/60 pt-3 text-xs">
                <span className="truncate pr-2 text-slate-400">
                  {m.documented_outcome || (m.data_source === 'manual_registration' ? 'No failure history yet' : 'N/A')}
                </span>
                <span className="shrink-0 font-semibold text-violet-300">Details →</span>
              </div>
            </Link>
          ))}
        </div>
      )}

      {/* Admin Add Machine Modal */}
      <Modal open={addOpen} onClose={() => setAddOpen(false)} title="Register New Machine (No Fake History)">
        <form onSubmit={handleAddMachine} className="space-y-4">
          <p className="rounded-xl border border-blue-500/30 bg-blue-500/10 p-3 text-xs text-blue-200">
            Newly registered machines start with <code className="font-mono">risk_level = unknown</code>, zero failure history, and NULL unavailable measurements — demonstrating honest cold-start handling.
          </p>
          <ErrorBanner message={formErr} />
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="label-dark">Machine Code *</label>
              <input required className="input-dark" value={form.machine_code} onChange={(e) => setForm({ ...form, machine_code: e.target.value })} placeholder="WS-LATHE-01" />
            </div>
            <div>
              <label className="label-dark">Machine Name *</label>
              <input required className="input-dark" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="CNC Spindle Bearing A" />
            </div>
            <div>
              <label className="label-dark">Bearing Model</label>
              <input className="input-dark" value={form.bearing_model} onChange={(e) => setForm({ ...form, bearing_model: e.target.value })} placeholder="Optional" />
            </div>
            <div>
              <label className="label-dark">Location</label>
              <input className="input-dark" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} placeholder="Bay 2" />
            </div>
          </div>
          <div>
            <label className="label-dark">Notes</label>
            <textarea rows={3} className="input-dark" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} placeholder="Describe sensor compatibility or commissioning status..." />
          </div>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setAddOpen(false)} className="btn-secondary">Cancel</button>
            <button type="submit" disabled={saving} className="btn-primary">{saving ? 'Saving...' : 'Create Machine'}</button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
