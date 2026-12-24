import { useState } from 'react';
import { ShieldCheck, Activity, Download, History } from 'lucide-react';
import { api } from '../api';

export default function ExplainabilityView({ tripData }) {
  const [summaryText, setSummaryText] = useState('');
  const [loadingExp, setLoadingExp] = useState(false);

  if (!tripData?.trip) {
    return <div className="card">Select or create a trip to inspect explainability, groundedness, traces, and export.</div>;
  }

  const { trip, explainability, versions, changes, traces } = tripData;

  async function handleExport() {
    setLoadingExp(true);
    try {
      const md = await api.exportSummary(trip.trip_id);
      setSummaryText(md);
      const blob = new Blob([md], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${trip.trip_id}_summary.md`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setLoadingExp(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Explainability, Groundedness &amp; Audit Trace</h1>
          <p className="page-subtitle">
            Verify every booking against synthetic inventory, inspect decision ownership, audit prompt-injection isolation, and download the simulation summary.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={handleExport} disabled={loadingExp}>
          <Download size={15} /> {loadingExp ? 'Generating...' : 'Download Summary (.md)'}
        </button>
      </div>

      {explainability && (
        <>
          <div className="card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
              <div className="card-title" style={{ margin: 0 }}>
                <ShieldCheck size={16} /> Groundedness Validation Score
              </div>
              <span className={`badge ${explainability.all_grounded ? 'badge-ok' : 'badge-warn'}`}>
                {explainability.groundedness_score_pct}% VERIFIED (v{explainability.version_number})
              </span>
            </div>
            <div className="meter-track" style={{ marginBottom: 14 }}>
              <div
                className={`meter-fill ${explainability.all_grounded ? 'meter-fill-ok' : ''}`}
                style={{ width: `${explainability.groundedness_score_pct}%` }}
              />
            </div>

            <div className="two-col">
              {explainability.checks.map((chk) => (
                <div
                  key={chk.check_id}
                  style={{
                    padding: '10px 12px',
                    border: '1px solid var(--border-hairline)',
                    borderRadius: 6,
                    backgroundColor: 'var(--bg-canvas)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: 13 }}>{chk.label}</strong>
                    <span className={`badge ${chk.passed ? 'badge-ok' : 'badge-err'}`}>
                      {chk.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 4 }}>{chk.evidence}</div>
                </div>
              ))}
            </div>
          </div>

          <div className="card">
            <div className="card-title">Booking-by-Booking Explainability Ledger</div>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th style={{ width: 170 }}>Booking</th>
                    <th style={{ width: 170 }}>Decision Owner</th>
                    <th>Reasoning &amp; Constraints Checked</th>
                    <th style={{ width: 140 }}>Grounding</th>
                  </tr>
                </thead>
                <tbody>
                  {explainability.explainability_ledger.map((row) => (
                    <tr key={row.booking_id}>
                      <td>
                        <div className="mono" style={{ fontWeight: 600 }}>{row.booking_id}</div>
                        <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{row.source_record_id}</div>
                      </td>
                      <td><span className="badge badge-neutral">{row.decision_owner}</span></td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{row.why_selected}</div>
                        <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 4 }}>
                          {row.constraints_checked.join(' · ')}
                        </div>
                      </td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                          <span className={`badge ${row.inventory_grounded ? 'badge-ok' : 'badge-err'}`}>
                            Inventory: {row.inventory_grounded ? 'OK' : 'NO'}
                          </span>
                          <span className={`badge ${row.price_grounded ? 'badge-ok' : 'badge-err'}`}>
                            Price: {row.price_grounded ? 'OK' : 'NO'}
                          </span>
                          <span className={`badge ${row.dependency_valid ? 'badge-ok' : 'badge-err'}`}>
                            Deps: {row.dependency_valid ? 'OK' : 'NO'}
                          </span>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      <div className="two-col">
        <div className="card">
          <div className="card-title"><History size={16} /> Trip Versions</div>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Status</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {(versions || []).map((v) => (
                  <tr key={v.version_number}>
                    <td className="mono">v{v.version_number}</td>
                    <td><span className={`badge ${v.status === 'approved' ? 'badge-ok' : 'badge-warn'}`}>{v.status}</span></td>
                    <td>{v.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-title">Change Proposals &amp; Customer Decisions</div>
          {(changes || []).length === 0 ? (
            <div style={{ color: 'var(--text-muted)' }}>No disruptions recorded for this trip.</div>
          ) : (
            changes.map((ch) => (
              <div key={ch.change_id} style={{ padding: '8px 0', borderBottom: '1px solid var(--border-hairline)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span className="mono" style={{ fontWeight: 600 }}>{ch.change_id}</span>
                  <span className="badge badge-neutral">{ch.status}</span>
                </div>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 3 }}>
                  v{ch.version_before} → {ch.version_after ? `v${ch.version_after}` : 'unchanged'} · {ch.trigger_type}
                </div>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <div className="card-title"><Activity size={16} /> Execution Trace (Steps, Providers, Timing &amp; Tokens)</div>
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Run ID</th>
                <th>Step</th>
                <th>Provider / Model</th>
                <th>Prompt</th>
                <th>Duration</th>
                <th>Retries</th>
                <th>Tokens</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {(traces || []).map((t) => (
                <tr key={t.trace_id}>
                  <td className="mono" style={{ fontSize: 11.5 }}>{t.run_id}</td>
                  <td className="mono">{t.workflow_name}/{t.step_name}</td>
                  <td className="mono" style={{ fontSize: 12 }}>{t.provider} / {t.model}</td>
                  <td className="mono">{t.prompt_version}</td>
                  <td className="mono">{t.duration_ms} ms</td>
                  <td className="mono">{t.retry_count}</td>
                  <td className="mono">{t.total_tokens ?? 'unavailable'}</td>
                  <td>
                    <span className={`badge ${t.status === 'success' ? 'badge-ok' : 'badge-warn'}`}>
                      {t.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {summaryText && (
        <div className="card">
          <div className="card-title">Exported Markdown Summary Preview</div>
          <pre className="mono" style={{ whiteSpace: 'pre-wrap', fontSize: 12, margin: 0 }}>{summaryText}</pre>
        </div>
      )}
    </div>
  );
}
