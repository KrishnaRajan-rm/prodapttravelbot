import { useEffect, useState } from 'react';
import { Compass, Calendar, GitBranch, BookOpen, ShieldCheck, PlusCircle } from 'lucide-react';
import { api } from './api';
import CreateTripView from './components/CreateTripView';
import ItineraryView from './components/ItineraryView';
import DisruptionView from './components/DisruptionView';
import SupplierTermsView from './components/SupplierTermsView';
import ExplainabilityView from './components/ExplainabilityView';

const NAV_ITEMS = [
  { id: 'create', label: 'Create Trip', icon: PlusCircle },
  { id: 'itinerary', label: 'Itinerary & Budget', icon: Calendar },
  { id: 'disruptions', label: 'Disruptions & Replan', icon: GitBranch },
  { id: 'rag', label: 'Supplier Terms Q&A', icon: BookOpen },
  { id: 'explainability', label: 'Explainability & Trace', icon: ShieldCheck },
];

export default function App() {
  const [tab, setTab] = useState('create');
  const [prefillDisruption, setPrefillDisruption] = useState('');
  const [health, setHealth] = useState(null);
  const [trips, setTrips] = useState([]);
  const [activeTripId, setActiveTripId] = useState('');
  const [tripData, setTripData] = useState(null);

  async function refreshTrips(selectId = null) {
    try {
      const [h, list] = await Promise.all([api.health(), api.listTrips()]);
      setHealth(h);
      setTrips(list.trips || []);
      const target = selectId || activeTripId || list.trips?.[0]?.trip_id || '';
      if (target) {
        setActiveTripId(target);
        const detail = await api.getTrip(target);
        setTripData(detail);
      }
    } catch {
      // Backend might be starting
    }
  }

  useEffect(() => {
    refreshTrips();
  }, []);

  async function handleSelectTrip(id) {
    setActiveTripId(id);
    if (id) {
      const detail = await api.getTrip(id);
      setTripData(detail);
    }
  }

  async function handleTripCreated(newId) {
    await refreshTrips(newId);
    setTab('itinerary');
  }

  function handleNavigate(nextTab, payload = '') {
    if (nextTab === 'disruptions' && payload) {
      setPrefillDisruption(payload);
    }
    setTab(nextTab);
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-eyebrow">Local Prototype</div>
          <h2 className="brand-title" style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Compass size={18} /> Wayfinder Desk
          </h2>
        </div>

        <div>
          <div className="sidebar-section-label">Workspace</div>
          <div className="nav-list">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`nav-btn ${tab === item.id ? 'active' : ''}`}
                  onClick={() => setTab(item.id)}
                >
                  <Icon size={16} />
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <div className="sidebar-section-label">Active Trip</div>
          <select
            className="trip-picker"
            value={activeTripId}
            onChange={(e) => handleSelectTrip(e.target.value)}
          >
            {trips.length === 0 ? (
              <option value="">No trips created yet</option>
            ) : (
              trips.map((t) => (
                <option key={t.trip_id} value={t.trip_id}>
                  {t.trip_id} — {t.origin_city} → {t.destination_city} (v{t.current_version})
                </option>
              ))
            )}
          </select>
        </div>

        <div className="sidebar-card">
          <div className="sidebar-section-label" style={{ marginBottom: 6 }}>Runtime Status</div>
          <div className="sidebar-kv">
            <span>API</span>
            <span className="mono">{health ? 'ONLINE' : 'CONNECTING'}</span>
          </div>
          <div className="sidebar-kv">
            <span>Primary Model</span>
            <span className="mono">{health?.primary_model || 'gemini-3.5-flash-lite'}</span>
          </div>
          <div className="sidebar-kv">
            <span>LLM Mode</span>
            <span className="mono">
              {health?.gemini_configured || health?.openrouter_configured ? 'LIVE + FALLBACK' : 'DETERMINISTIC'}
            </span>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
            Multi-Agent Trip Planning, Partial Replanning &amp; Grounded Policy Verification
          </div>
          <div className="sim-banner">SIMULATION — NOT A REAL BOOKING</div>
        </header>

        <div className="content">
          {tab === 'create' && <CreateTripView onTripCreated={handleTripCreated} />}
          {tab === 'itinerary' && (
            <ItineraryView tripData={tripData} onRefresh={handleSelectTrip} onNavigate={handleNavigate} />
          )}
          {tab === 'disruptions' && (
            <DisruptionView tripData={tripData} onRefresh={handleSelectTrip} prefillMessage={prefillDisruption} />
          )}
          {tab === 'rag' && <SupplierTermsView />}
          {tab === 'explainability' && <ExplainabilityView tripData={tripData} />}
        </div>
      </main>
    </div>
  );
}
