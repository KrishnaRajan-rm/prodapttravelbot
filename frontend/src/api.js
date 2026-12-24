const BASE = '';

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const msg = (data && data.detail) || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data;
}

export const api = {
  health: () => request('/api/health'),
  verifyProvider: () => request('/api/provider/verify'),
  listTrips: () => request('/api/trips'),
  createTrip: (rawRequest) =>
    request('/api/trips', {
      method: 'POST',
      body: JSON.stringify({ raw_request: rawRequest }),
    }),
  getTrip: (tripId) => request(`/api/trips/${tripId}`),
  approveTrip: (tripId, note = 'Customer approved initial itinerary') =>
    request(`/api/trips/${tripId}/approve`, {
      method: 'POST',
      body: JSON.stringify({ customer_note: note }),
    }),
  submitDisruption: (tripId, message) =>
    request(`/api/trips/${tripId}/disruptions`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    }),
  decideChanges: (tripId, changeId, selectedOption, itemDecisions, customerNote = '') =>
    request(`/api/trips/${tripId}/changes/${changeId}/decide`, {
      method: 'POST',
      body: JSON.stringify({
        selected_option: selectedOption,
        item_decisions: itemDecisions,
        customer_note: customerNote,
      }),
    }),
  exportSummary: async (tripId) => {
    const res = await fetch(`/api/trips/${tripId}/export`);
    if (!res.ok) throw new Error('Export failed');
    return res.text();
  },
  ragAsk: (question, method = 'hybrid') =>
    request('/api/rag/ask', {
      method: 'POST',
      body: JSON.stringify({ question, method }),
    }),
  ragBenchmark: () => request('/api/rag/benchmark', { method: 'POST' }),
  traces: (tripId) => request(tripId ? `/api/traces?trip_id=${tripId}` : '/api/traces'),
};
