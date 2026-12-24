import { useState } from 'react';
import { CheckCircle2, AlertTriangle, ShieldCheck, ArrowRight } from 'lucide-react';
import { api } from '../api';

function hhmm(val) {
  if (!val) return '';
  return val.includes('T') ? val.split('T')[1].slice(0, 5) : val.slice(0, 5);
}

export default function ItineraryView({ tripData, onRefresh, onNavigate }) {
  const [approving, setApproving] = useState(false);
  const [editReq, setEditReq] = useState('Change just the hotel to Palm Courtyard');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  if (!tripData || !tripData.current_version_data) {
    return (
      <div className="card">
        <p>Select or create a trip to inspect its itinerary, budget, and validation status.</p>
      </div>
    );
  }

  const { trip, current_version_data: ver, explainability } = tripData;
  const budget = ver.budget;
  const validation = ver.validation;

  async function handleApprove() {
    setApproving(true);
    setErr('');
    setMsg('');
    try {
      const res = await api.approveTrip(trip.trip_id);
      setMsg(`Trip explicitly approved as Version v${res.version_number}.`);
      await onRefresh(trip.trip_id);
    } catch (e) {
      setErr(e.message);
    } finally {
      setApproving(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">{trip.title}</h1>
          <p className="page-subtitle">
            <span className="mono">{trip.trip_id}</span> · {trip.origin_city} <ArrowRight size={13} style={{ verticalAlign: 'middle' }} /> {trip.destination_city} · {trip.travellers} traveller(s)
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <span className={`badge ${ver.status === 'approved' ? 'badge-ok' : 'badge-warn'}`}>
            {ver.status} · v{ver.version_number}
          </span>
          {explainability && (
            <button
              type="button"
              className="btn"
              onClick={() => onNavigate('explainability')}
            >
              <ShieldCheck size={15} /> Groundedness: {explainability.groundedness_score_pct}%
            </button>
          )}
          {ver.status === 'proposed' && (
            <button type="button" className="btn btn-primary" onClick={handleApprove} disabled={approving}>
              <CheckCircle2 size={15} /> {approving ? 'Approving...' : 'Approve & Lock Trip'}
            </button>
          )}
        </div>
      </div>

      {msg && <div className="alert alert-ok">{msg}</div>}
      {err && <div className="alert alert-err">{err}</div>}

      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-label">Deterministic Total</div>
          <div className="kpi-val">₹{Number(budget.total_cost_inr).toLocaleString('en-IN')}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Target Budget</div>
          <div className="kpi-val">₹{Number(budget.budget_inr).toLocaleString('en-IN')}</div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">{budget.within_budget ? 'Remaining' : 'Shortfall'}</div>
          <div className="kpi-val" style={{ color: budget.within_budget ? 'var(--ok-text)' : 'var(--warn-text)' }}>
            ₹{Math.abs(Number(budget.remaining_inr)).toLocaleString('en-IN')}
          </div>
        </div>
        <div className="kpi-card">
          <div className="kpi-label">Validation Gate</div>
          <div className="kpi-val" style={{ color: validation.valid ? 'var(--ok-text)' : 'var(--err-text)' }}>
            {validation.valid ? 'PASS' : `${validation.errors.length} ISSUE(S)`}
          </div>
        </div>
      </div>

      {validation.errors?.map((e, i) => (
        <div className="alert alert-err" key={i}><AlertTriangle size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />{e}</div>
      ))}
      {validation.warnings?.map((w, i) => (
        <div className="alert alert-warn" key={i}>{w}</div>
      ))}

      <div className="two-col">
        <div className="card">
          <div className="card-title">Assumptions &amp; Missing Information</div>
          {trip.assumptions?.length ? (
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {trip.assumptions.map((a, i) => <li key={i}>{a}</li>)}
            </ul>
          ) : (
            <div style={{ color: 'var(--text-muted)' }}>No assumptions needed; all key fields specified.</div>
          )}
          {trip.missing_info?.length > 0 && (
            <div style={{ marginTop: 10, fontSize: 12.5, color: 'var(--text-secondary)' }}>
              Missing fields flagged: <span className="mono">{trip.missing_info.join(', ')}</span>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title">Preference-Driven Decisions</div>
          {ver.itinerary?.preference_decisions?.length ? (
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {ver.itinerary.preference_decisions.map((p, i) => <li key={i}>{p}</li>)}
            </ul>
          ) : (
            <div style={{ color: 'var(--text-muted)' }}>Standard schedule selection applied.</div>
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-title">Request Targeted Change Without Rebuilding Whole Trip</div>
        <p style={{ marginTop: 0, color: 'var(--text-secondary)', fontSize: 13 }}>
          Want to tweak just one booking (e.g., switch hotel or flight) while keeping agreed parts intact? Run partial replanning directly from here.
        </p>
        <div style={{ display: 'flex', gap: 10 }}>
          <input
            className="input"
            value={editReq}
            onChange={(e) => setEditReq(e.target.value)}
            placeholder="e.g., Change just the hotel to Palm Courtyard"
          />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onNavigate('disruptions', editReq)}
          >
            Propose Partial Change
          </button>
        </div>
      </div>

      <div className="card">
        <div className="card-title">Day-by-Day Schedule &amp; Dependency Links</div>
        {(ver.itinerary?.days || []).map((day) => (
          <div className="day-block" key={day.date}>
            <div className="day-header">
              <span>{day.date}</span>
              <span>{day.items.length} booking(s)</span>
            </div>
            {day.items.map((item) => (
              <div className="schedule-row" key={item.booking_id}>
                <div className="mono" style={{ fontWeight: 600 }}>
                  {hhmm(item.start_time)} – {hhmm(item.end_time)}
                </div>
                <div>
                  <span className="badge badge-accent">{item.booking_type}</span>
                </div>
                <div>
                  <div style={{ fontWeight: 600 }}>{item.title}</div>
                  <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                    <span className="mono">{item.booking_id}</span> · Catalog: <span className="mono">{item.source_record_id}</span>
                    {item.depends_on?.length > 0 && (
                      <> · Depends on: <span className="mono">{item.depends_on.join(', ')}</span></>
                    )}
                  </div>
                </div>
                <div className="mono" style={{ textAlign: 'right', fontWeight: 600 }}>
                  ₹{Number(item.cost_inr).toLocaleString('en-IN')}
                </div>
                <div style={{ textAlign: 'right' }}>
                  <span className={`badge ${item.status === 'approved' ? 'badge-ok' : 'badge-warn'}`}>
                    {item.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
