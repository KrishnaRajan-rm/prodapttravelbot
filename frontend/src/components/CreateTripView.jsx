import { useState } from 'react';
import { Play, Sparkles } from 'lucide-react';
import { api } from '../api';

const PRESETS = [
  {
    label: 'Delhi -> Goa Demo (5–9 Feb 2027, ₹35,000, 17:00 Sunset Cruise)',
    text: 'Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, prefers culture and relaxed beaches, morning flight preferred, must include 17:00 Dona Paula Sunset Cruise on day 1.',
  },
  {
    label: 'Chennai -> Hyderabad Sample (After 4 pm, Sat 11 am Engagement, ₹30,000)',
    text: "Hi, two of us need to get from Chennai to Hyderabad on Friday 5 February 2027. We can't leave before 4 pm because of work. My best friend's engagement is on Saturday at 11 am, so we have to be there for that. Back in Chennai by Sunday night. Train or flight, we don't mind. ₹30,000 for everything, including a hotel, and we'd love to see Charminar and as much else as we can, but keep it relaxed.",
  },
  {
    label: 'Bengaluru -> Mysuru Weekend (14–16 Mar 2027, ₹15,000, Culture)',
    text: 'Two adults from Bengaluru to Mysuru on 2027-03-14 to 2027-03-16, budget INR 15,000, train or bus, interested in history and gardens.',
  },
];

export default function CreateTripView({ onTripCreated }) {
  const [rawRequest, setRawRequest] = useState(PRESETS[0].text);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function handlePlan(e) {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      const res = await api.createTrip(rawRequest);
      onTripCreated(res.trip_id);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">New Trip Request</h1>
          <p className="page-subtitle">
            Parse a plain-English request into constraints, select synthetic inventory, compute deterministic totals, and validate conflicts.
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <Sparkles size={16} /> Sample Scenarios
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {PRESETS.map((p) => (
            <button
              key={p.label}
              type="button"
              className="btn"
              onClick={() => setRawRequest(p.text)}
            >
              {p.label}
            </button>
          ))}
        </div>
      </div>

      <form className="card" onSubmit={handlePlan}>
        <label className="field-label" htmlFor="trip-request-input">
          Customer Request (Plain English — treated strictly as untrusted input)
        </label>
        <textarea
          id="trip-request-input"
          className="textarea"
          rows={5}
          value={rawRequest}
          onChange={(e) => setRawRequest(e.target.value)}
        />
        {error && <div className="alert alert-err" style={{ marginTop: 12 }}>{error}</div>}
        <div style={{ marginTop: 14, display: 'flex', alignItems: 'center', gap: 12 }}>
          <button type="submit" className="btn btn-primary" disabled={loading || rawRequest.trim().length < 5}>
            <Play size={15} /> {loading ? 'Planning Itinerary...' : 'Generate Proposed Itinerary (v1)'}
          </button>
          <span style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
            Nothing is booked or approved until you review and confirm on the Itinerary tab.
          </span>
        </div>
      </form>
    </div>
  );
}
