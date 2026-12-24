import { useState } from 'react';
import { Play, Sparkles } from 'lucide-react';
import { api } from '../api';

const PRESETS = [
  {
    id: 'del-goi',
    tag: 'Demo Route · ₹35,000',
    title: 'Delhi → Goa (5–9 Feb 2027)',
    desc: '2 adults, culture & relaxed beaches, morning flight, fixed 17:00 Sunset Cruise.',
    text: 'Two adults, Delhi to Goa, 5-9 Feb 2027, INR 35,000 total, prefers culture and relaxed beaches, morning flight preferred, must include 17:00 Dona Paula Sunset Cruise on day 1.',
  },
  {
    id: 'maa-hyd',
    tag: 'Sample Request · ₹30,000',
    title: 'Chennai → Hyderabad (5–7 Feb 2027)',
    desc: 'After 4 pm departure, Sat 11 am engagement, back Sunday night, Charminar, relaxed.',
    text: "Hi, two of us need to get from Chennai to Hyderabad on Friday 5 February 2027. We can't leave before 4 pm because of work. My best friend's engagement is on Saturday at 11 am, so we have to be there for that. Back in Chennai by Sunday night. Train or flight, we don't mind. ₹30,000 for everything, including a hotel, and we'd love to see Charminar and as much else as we can, but keep it relaxed.",
  },
  {
    id: 'blr-mys',
    tag: 'Weekend · ₹15,000',
    title: 'Bengaluru → Mysuru (14–16 Mar 2027)',
    desc: '2 adults, train or bus, palace history & Brindavan Gardens.',
    text: 'Two adults from Bengaluru to Mysuru on 2027-03-14 to 2027-03-16, budget INR 15,000, train or bus, interested in history and gardens.',
  },
];

export default function CreateTripView({ onTripCreated }) {
  const [rawRequest, setRawRequest] = useState(PRESETS[0].text);
  const [selectedId, setSelectedId] = useState(PRESETS[0].id);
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
            Parse a plain-English request into structured constraints, select synthetic inventory, compute deterministic totals, and validate conflicts before approval.
          </p>
        </div>
      </div>

      <div className="card">
        <div className="card-title">
          <Sparkles size={16} /> Sample Scenarios
        </div>
        <div className="preset-grid">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              className={`preset-card ${selectedId === p.id ? 'selected' : ''}`}
              onClick={() => {
                setSelectedId(p.id);
                setRawRequest(p.text);
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                <span className="badge badge-accent">{p.tag}</span>
              </div>
              <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 4 }}>{p.title}</div>
              <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{p.desc}</div>
            </button>
          ))}
        </div>
      </div>

      <form className="card" onSubmit={handlePlan}>
        <label className="field-label" htmlFor="trip-request-input">
          Customer Request (Plain English — treated strictly as untrusted data)
        </label>
        <textarea
          id="trip-request-input"
          className="textarea"
          rows={5}
          value={rawRequest}
          onChange={(e) => {
            setSelectedId('custom');
            setRawRequest(e.target.value);
          }}
        />
        {error && <div className="alert alert-err" style={{ marginTop: 14 }}>{error}</div>}
        <div style={{ marginTop: 16, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 14 }}>
          <button type="submit" className="btn btn-primary" disabled={loading || rawRequest.trim().length < 5}>
            <Play size={15} /> {loading ? 'Planning Itinerary...' : 'Generate Proposed Itinerary (v1)'}
          </button>
          <span style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>
            Creates a proposed draft (`v1`) — nothing is booked or locked until you explicitly approve it.
          </span>
        </div>
      </form>
    </div>
  );
}
