import React, { useState } from 'react'
import { AlertTriangle, CheckCircle2, Lock, ShieldCheck, X, XCircle } from 'lucide-react'

export default function RecoveryApprovalModal({
  incident,
  recoveryCatalog,
  onClose,
  onApprove,
  onReject,
  busy,
}) {
  const defaultAction = incident?.recommended_action || 'restart_service'
  const [selectedAction, setSelectedAction] = useState(defaultAction)
  const [approver, setApprover] = useState('SRE Operator')
  const [rejectReason, setRejectReason] = useState('')
  const [showRejectBox, setShowRejectBox] = useState(false)

  if (!incident) return null

  const diagnosis = incident.ai_diagnosis
  const hypotheses = diagnosis?.ai_hypotheses
  const confirmed = diagnosis?.confirmed_measurements || incident.before_metrics || {}
  const activeMeta = recoveryCatalog.find((a) => a.action_name === selectedAction) || recoveryCatalog[0]

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" style={{ maxWidth: 760 }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 6 }}>
              <span className="badge badge-AWAITING_APPROVAL">APPROVAL REQUIRED</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: 'var(--text-secondary)' }}>
                {incident.id}
              </span>
              <span className={`badge badge-${incident.severity}`}>{incident.severity}</span>
            </div>
            <h3 style={{ fontSize: 18, fontWeight: 700 }}>{incident.title}</h3>
          </div>
          <button className="btn" onClick={onClose} disabled={busy}>
            <X size={16} />
          </button>
        </div>

        <div
          style={{
            background: 'rgba(16, 185, 129, 0.08)',
            border: '1px solid rgba(16, 185, 129, 0.35)',
            borderRadius: 10,
            padding: '10px 14px',
            marginBottom: 18,
            display: 'flex',
            alignItems: 'center',
            gap: 10,
            fontSize: 12.5,
            color: '#6ee7b7',
          }}
        >
          <Lock size={16} />
          <span>
            <strong>Safety Guardrail Active:</strong> Only predefined, allow-listed recovery actions can be
            executed. Unrestricted AI terminal commands are strictly disabled.
          </span>
        </div>

        {/* Snapshot & Diagnosis Preview */}
        <div className="split-grid" style={{ marginBottom: 18 }}>
          <div className="box-confirmed">
            <div style={{ fontSize: 12, fontWeight: 700, color: '#22d3ee', marginBottom: 8 }}>
              CONFIRMED MEASUREMENTS
            </div>
            <div className="metric-pair-grid">
              <div className="metric-chip">
                <div className="metric-chip-label">CPU</div>
                <div className="metric-chip-val">{confirmed.cpu_percent ?? '--'}%</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">RAM</div>
                <div className="metric-chip-val">{confirmed.ram_percent ?? '--'}%</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">Latency</div>
                <div className="metric-chip-val">{confirmed.api_response_time_ms ?? '--'}ms</div>
              </div>
              <div className="metric-chip">
                <div className="metric-chip-label">Success</div>
                <div className="metric-chip-val">{confirmed.request_success_rate ?? '--'}%</div>
              </div>
            </div>
          </div>

          <div className="box-ai">
            <div style={{ fontSize: 12, fontWeight: 700, color: '#a78bfa', marginBottom: 8 }}>
              AI DIAGNOSIS HYPOTHESIS
            </div>
            <p style={{ fontSize: 13, color: 'var(--text-primary)', marginBottom: 8 }}>
              {hypotheses?.incident_summary || 'AI investigation summary pending.'}
            </p>
            <p style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
              <strong>Root Cause Hypothesis:</strong>{' '}
              {hypotheses?.possible_root_cause || 'Detected anomaly exceeds configured baseline.'}
            </p>
          </div>
        </div>

        {/* Select Safe Action */}
        <div style={{ marginBottom: 16 }}>
          <label style={{ display: 'block', fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
            Select Predefined Recovery Action
          </label>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {recoveryCatalog.map((act) => {
              const isSelected = selectedAction === act.action_name
              const isRecommended = act.action_name === incident.recommended_action
              return (
                <label
                  key={act.action_name}
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    justifyContent: 'space-between',
                    gap: 12,
                    padding: '12px 14px',
                    borderRadius: 10,
                    cursor: 'pointer',
                    background: isSelected ? 'rgba(59, 130, 246, 0.14)' : 'var(--bg-card)',
                    border: isSelected ? '1px solid #3b82f6' : '1px solid var(--border)',
                  }}
                >
                  <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                    <input
                      type="radio"
                      name="recovery_action"
                      checked={isSelected}
                      onChange={() => setSelectedAction(act.action_name)}
                      style={{ marginTop: 4 }}
                    />
                    <div>
                      <div style={{ fontSize: 13.5, fontWeight: 600 }}>
                        {act.label}{' '}
                        {isRecommended && (
                          <span className="badge badge-RESOLVED" style={{ marginLeft: 6 }}>
                            AI RECOMMENDED
                          </span>
                        )}
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>
                        {act.description}
                      </div>
                    </div>
                  </div>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: '#93c5fd' }}>
                    POST {act.endpoint}
                  </span>
                </label>
              )
            })}
          </div>
        </div>

        {/* Execution Preview & Operator */}
        <div
          style={{
            background: 'var(--bg-primary)',
            border: '1px solid var(--border)',
            borderRadius: 8,
            padding: 12,
            marginBottom: 16,
            fontFamily: 'var(--font-mono)',
            fontSize: 12,
          }}
        >
          <div style={{ color: 'var(--text-muted)', marginBottom: 4 }}>EXECUTION PLAN & VERIFICATION:</div>
          <div style={{ color: '#60a5fa' }}>1. POST FaultLab{activeMeta?.endpoint}</div>
          <div style={{ color: '#34d399' }}>2. Verification Engine checks GET /health + /metrics & compares before/after</div>
        </div>

        <div className="input-group" style={{ marginBottom: 18 }}>
          <label>Approving Operator</label>
          <input
            className="input-control"
            value={approver}
            onChange={(e) => setApprover(e.target.value)}
            placeholder="SRE Operator"
          />
        </div>

        {showRejectBox && (
          <div className="input-group" style={{ marginBottom: 16 }}>
            <label>Rejection Reason</label>
            <input
              className="input-control"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              placeholder="Explain why automated recovery is rejected..."
            />
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
          <div>
            {!showRejectBox ? (
              <button className="btn btn-danger" onClick={() => setShowRejectBox(true)} disabled={busy}>
                <XCircle size={15} />
                Reject Recovery
              </button>
            ) : (
              <button
                className="btn btn-danger"
                onClick={() => onReject(incident.id, rejectReason || 'Rejected by operator', approver)}
                disabled={busy}
              >
                <AlertTriangle size={15} />
                Confirm Rejection
              </button>
            )}
          </div>

          <div style={{ display: 'flex', gap: 10 }}>
            <button className="btn" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button
              className="btn btn-emerald"
              onClick={() => onApprove(incident.id, selectedAction, approver)}
              disabled={busy}
            >
              {busy ? (
                <>Executing & Verifying...</>
              ) : (
                <>
                  <ShieldCheck size={16} />
                  Approve & Execute Recovery
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
