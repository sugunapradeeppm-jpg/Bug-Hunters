import React from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Brain,
  CheckCircle2,
  Clock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react'

export default function IncidentDetailModal({
  incident,
  onClose,
  onOpenApproval,
  onRerunAI,
  rerunningAI,
}) {
  if (!incident) return null

  const diagnosis = incident.ai_diagnosis
  const confirmed = diagnosis?.confirmed_measurements || incident.before_metrics || {}
  const hypotheses = diagnosis?.ai_hypotheses
  const verification = incident.verification_result
  const comparison = verification?.comparison
  const timeline = incident.timeline || []

  const canRecover = ['AWAITING_APPROVAL', 'VERIFICATION_FAILED', 'DETECTED', 'INVESTIGATING'].includes(
    incident.status
  )

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, fontWeight: 700, color: '#60a5fa' }}>
                {incident.id}
              </span>
              <span className={`badge badge-${incident.status}`}>{incident.status}</span>
              <span className={`badge badge-${incident.severity}`}>{incident.severity}</span>
              <span className="badge badge-info">{incident.anomaly_type}</span>
            </div>
            <h3 style={{ fontSize: 19, fontWeight: 700 }}>{incident.title}</h3>
            <p style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 4 }}>
              Detected: {new Date(incident.detected_at).toLocaleString()}
              {incident.resolved_at ? ` • Resolved: ${new Date(incident.resolved_at).toLocaleString()}` : ''}
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            {canRecover && (
              <button className="btn btn-emerald" onClick={() => onOpenApproval(incident)}>
                <ShieldCheck size={15} />
                Review & Approve Recovery
              </button>
            )}
            <button className="btn" onClick={onClose}>
              <X size={16} />
            </button>
          </div>
        </div>

        {/* Verification Failed Warning */}
        {incident.status === 'VERIFICATION_FAILED' && (
          <div
            style={{
              background: 'rgba(239, 68, 68, 0.14)',
              border: '1px solid rgba(239, 68, 68, 0.5)',
              borderRadius: 10,
              padding: '12px 16px',
              marginBottom: 18,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 12,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#fca5a5', fontSize: 13 }}>
              <AlertTriangle size={18} color="#f87171" />
              <div>
                <strong>Recovery Verification Failed:</strong>{' '}
                {verification?.summary || 'FaultLab did not return to a healthy state. Try Restart Service.'}
              </div>
            </div>
            <button className="btn btn-danger" onClick={() => onOpenApproval(incident)}>
              Retry Recovery
            </button>
          </div>
        )}

        {/* Confirmed Measurements vs AI Hypotheses */}
        <div className="split-grid">
          <div className="box-confirmed">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
              <span style={{ fontSize: 12, fontWeight: 700, color: '#22d3ee', letterSpacing: '0.05em' }}>
                CONFIRMED MEASUREMENTS & LOGS (FACTUAL)
              </span>
              <span className="badge badge-info">VERIFIED TELEMETRY</span>
            </div>

            <div className="metric-pair-grid" style={{ marginBottom: 12 }}>
              <div className="metric-chip">
                <div className="metric-chip-label">CPU Usage</div>
                <div className="metric-chip-val">{confirmed.cpu_percent ?? '--'}%</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">RAM Usage</div>
                <div className="metric-chip-val">{confirmed.ram_percent ?? '--'}%</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">API Latency</div>
                <div className="metric-chip-val">{confirmed.api_response_time_ms ?? '--'}ms</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">Success Rate</div>
                <div className="metric-chip-val">{confirmed.request_success_rate ?? '--'}%</div>
              </div>
            </div>

            {incident.error_info?.triggers?.length > 0 && (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', fontWeight: 600, marginBottom: 4 }}>
                  Detection Triggers:
                </div>
                {incident.error_info.triggers.map((t, i) => (
                  <div key={i} style={{ fontSize: 12, fontFamily: 'var(--font-mono)', color: '#67e8f9' }}>
                    • {t}
                  </div>
                ))}
              </div>
            )}

            <div>
              <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', fontWeight: 600, marginBottom: 4 }}>
                Captured Error Logs:
              </div>
              <div
                style={{
                  background: 'var(--bg-primary)',
                  border: '1px solid var(--border)',
                  borderRadius: 6,
                  padding: 8,
                  maxHeight: 130,
                  overflowY: 'auto',
                  fontFamily: 'var(--font-mono)',
                  fontSize: 11,
                }}
              >
                {(confirmed.observed_logs || incident.error_info?.sample_logs || []).length === 0 ? (
                  <div style={{ color: 'var(--text-muted)' }}>No error logs captured at detection time.</div>
                ) : (
                  (confirmed.observed_logs || incident.error_info?.sample_logs || []).map((l, idx) => (
                    <div key={idx} style={{ marginBottom: 4, color: '#cbd5e1' }}>
                      <span style={{ color: '#fb923c' }}>[{l.level}]</span> {l.source}: {l.message}
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="box-ai">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, gap: 8 }}>
              <span style={{ fontSize: 12, fontWeight: 700, color: '#c4b5fd', letterSpacing: '0.05em', display: 'flex', alignItems: 'center', gap: 6 }}>
                <Brain size={15} />
                AI-GENERATED HYPOTHESES & RCA
              </span>
              <button
                className="btn btn-purple"
                style={{ padding: '4px 9px', fontSize: 11.5 }}
                onClick={() => onRerunAI(incident.id)}
                disabled={rerunningAI}
              >
                <RefreshCw size={12} />
                {rerunningAI ? 'Analyzing...' : 'Re-run AI'}
              </button>
            </div>

            {!diagnosis ? (
              <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                AI investigation is currently processing telemetry and logs...
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontSize: 13 }}>
                <div style={{ fontSize: 11.5, color: '#a78bfa', fontFamily: 'var(--font-mono)' }}>
                  Engine: {diagnosis.diagnosis_source}
                </div>
                {diagnosis.ai_fallback_reason && (
                  <div style={{ fontSize: 11.5, color: '#fbbf24' }}>{diagnosis.ai_fallback_reason}</div>
                )}
                <div>
                  <strong style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Summary:</strong>
                  <div>{hypotheses?.incident_summary}</div>
                </div>
                <div>
                  <strong style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Possible Root Cause (Hypothesis):</strong>
                  <div>{hypotheses?.possible_root_cause}</div>
                </div>
                <div>
                  <strong style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Supporting Evidence:</strong>
                  <ul style={{ paddingLeft: 18, marginTop: 2, color: '#cbd5e1', fontSize: 12.5 }}>
                    {(hypotheses?.supporting_evidence || []).map((ev, i) => (
                      <li key={i}>{ev}</li>
                    ))}
                  </ul>
                </div>
                <div>
                  <strong style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Recommended Safe Action:</strong>{' '}
                  <span className="badge badge-AWAITING_APPROVAL" style={{ marginLeft: 4 }}>
                    {hypotheses?.recommended_recovery_action}
                  </span>
                </div>
                <div>
                  <strong style={{ color: 'var(--text-secondary)', fontSize: 12 }}>Verification Criteria:</strong>
                  <ul style={{ paddingLeft: 18, marginTop: 2, color: '#cbd5e1', fontSize: 12.5 }}>
                    {(hypotheses?.verification_criteria || []).map((vc, i) => (
                      <li key={i}>{vc}</li>
                    ))}
                  </ul>
                </div>
                {hypotheses?.predicted_next_errors?.length > 0 && (
                  <div>
                    <strong style={{ color: '#fbbf24', fontSize: 12 }}>
                      AI Prediction — Cascading Errors Likely Next:
                    </strong>
                    <ul style={{ paddingLeft: 18, marginTop: 2, color: '#fde68a', fontSize: 12.5 }}>
                      {hypotheses.predicted_next_errors.map((pe, i) => (
                        <li key={i}>{pe}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Before & After Comparison + Verification Results */}
        {verification && (
          <div className="panel" style={{ background: 'var(--bg-card)', marginBottom: 18 }}>
            <div className="panel-header" style={{ marginBottom: 12 }}>
              <div className="panel-title">
                {verification.verified ? (
                  <CheckCircle2 size={18} color="#34d399" />
                ) : (
                  <XCircle size={18} color="#f87171" />
                )}
                Recovery Verification Report ({verification.status})
              </div>
              <span className={`badge ${verification.verified ? 'badge-VERIFIED' : 'badge-FAILED'}`}>
                {verification.status}
              </span>
            </div>

            {comparison && (
              <div className="metric-pair-grid" style={{ marginBottom: 14 }}>
                {[
                  { key: 'cpu_percent', label: 'CPU %', unit: '%' },
                  { key: 'ram_percent', label: 'RAM %', unit: '%' },
                  { key: 'api_response_time_ms', label: 'Latency', unit: 'ms' },
                  { key: 'request_success_rate', label: 'Success Rate', unit: '%' },
                  { key: 'health_score', label: 'Health Score', unit: '/100' },
                ].map((item) => {
                  const row = comparison[item.key] || {}
                  return (
                    <div key={item.key} className="metric-chip">
                      <div className="metric-chip-label">{item.label}</div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, fontFamily: 'var(--font-mono)', fontSize: 13 }}>
                        <span style={{ color: '#94a3b8' }}>{row.before ?? '--'}{item.unit}</span>
                        <ArrowRight size={12} color="#64748b" />
                        <span style={{ color: '#34d399', fontWeight: 700 }}>{row.after ?? '--'}{item.unit}</span>
                      </div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                        Delta: {row.delta > 0 ? `+${row.delta}` : row.delta}{item.unit}
                      </div>
                    </div>
                  )
                })}
              </div>
            )}

            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
              {(verification.checks || []).map((c, idx) => (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    padding: '8px 12px',
                    borderRadius: 8,
                    background: 'var(--bg-primary)',
                    border: '1px solid var(--border)',
                    fontSize: 12.5,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    {c.passed ? <CheckCircle2 size={14} color="#34d399" /> : <XCircle size={14} color="#f87171" />}
                    <span>{c.name}</span>
                  </div>
                  <span style={{ fontFamily: 'var(--font-mono)', color: c.passed ? '#34d399' : '#f87171' }}>
                    {c.observed}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Complete Incident Timeline */}
        <div className="panel" style={{ background: 'var(--bg-card)', marginBottom: 0 }}>
          <div className="panel-header" style={{ marginBottom: 12 }}>
            <div className="panel-title">
              <Clock size={16} color="#60a5fa" />
              Complete Incident Timeline ({timeline.length} events)
            </div>
          </div>
          <div className="timeline">
            {timeline.map((ev) => (
              <div key={ev.id} className="timeline-item">
                <div className="timeline-dot" />
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 13 }}>{ev.title}</strong>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11.5, color: 'var(--text-muted)' }}>
                    {new Date(ev.timestamp).toLocaleTimeString()}
                  </span>
                </div>
                {ev.details && (
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 2 }}>{ev.details}</div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
