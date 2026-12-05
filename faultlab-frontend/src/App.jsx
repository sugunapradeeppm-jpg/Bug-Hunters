import React, { useEffect, useState, useCallback } from 'react'
import {
  Activity,
  AlertTriangle,
  Cpu,
  Database,
  ExternalLink,
  Flame,
  HardDrive,
  HeartPulse,
  Play,
  RefreshCw,
  RotateCcw,
  Server,
  ShieldAlert,
  Skull,
  Terminal,
  Trash2,
  Zap,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

const API_BASE = import.meta.env.VITE_FAULTLAB_API_URL || 'http://localhost:8001'
const SENTINEL_UI_URL = import.meta.env.VITE_SENTINEL_UI_URL || 'http://localhost:5174'

const STATUS_BADGE_MAP = {
  HEALTHY: 'badge-healthy',
  ONLINE: 'badge-healthy',
  DEGRADED: 'badge-degraded',
  CRITICAL: 'badge-critical',
  DOWN: 'badge-down',
  UNAVAILABLE: 'badge-down',
  RESTARTING: 'badge-restarting',
}

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard')
  const [metrics, setMetrics] = useState(null)
  const [faults, setFaults] = useState([])
  const [logs, setLogs] = useState([])
  const [logFilter, setLogFilter] = useState('ALL')
  const [connected, setConnected] = useState(true)
  const [busyFault, setBusyFault] = useState(null)
  const [backups, setBackups] = useState([])
  const [crashForm, setCrashForm] = useState({
    crash_type: 'fatal_app_crash',
    http_status: 500,
    error_message: 'Unhandled fatal exception crashed the storefront web worker.',
    cpu_spike: '',
    ram_spike: '',
  })
  const [toast, setToast] = useState(null)

  const showToast = (msg, tone = 'info') => {
    setToast({ msg, tone })
    setTimeout(() => setToast(null), 3500)
  }

  const fetchAll = useCallback(async () => {
    try {
      const [mRes, fRes, lRes, bRes] = await Promise.all([
        fetch(`${API_BASE}/metrics`),
        fetch(`${API_BASE}/faults`),
        fetch(`${API_BASE}/logs?limit=120&level=${logFilter}`),
        fetch(`${API_BASE}/backups`),
      ])
      if (!mRes.ok || !fRes.ok || !lRes.ok) throw new Error('FaultLab API error')
      const [mData, fData, lData, bData] = await Promise.all([
        mRes.json(),
        fRes.json(),
        lRes.json(),
        bRes.ok ? bRes.json() : { backups: [] },
      ])
      setMetrics(mData)
      setFaults(fData.faults || [])
      setLogs(lData.logs || [])
      setBackups(bData.backups || [])
      setConnected(true)
    } catch {
      setConnected(false)
    }
  }, [logFilter])

  useEffect(() => {
    fetchAll()
    const timer = setInterval(fetchAll, 1500)
    return () => clearInterval(timer)
  }, [fetchAll])

  const triggerFault = async (key) => {
    setBusyFault(key)
    try {
      const res = await fetch(`${API_BASE}/faults/trigger/${key}`, { method: 'POST' })
      if (!res.ok) throw new Error('Failed to trigger fault')
      showToast(`Simulated fault triggered: ${key}`, 'warn')
      await fetchAll()
    } catch (e) {
      showToast(e.message, 'error')
    } finally {
      setBusyFault(null)
    }
  }

  const resetFault = async (key) => {
    setBusyFault(key)
    try {
      const res = await fetch(`${API_BASE}/faults/reset/${key}`, { method: 'POST' })
      if (!res.ok) throw new Error('Failed to reset fault')
      showToast(`Fault cleared: ${key}`, 'success')
      await fetchAll()
    } catch (e) {
      showToast(e.message, 'error')
    } finally {
      setBusyFault(null)
    }
  }

  const resetAllFaults = async () => {
    setBusyFault('ALL')
    try {
      const res = await fetch(`${API_BASE}/faults/reset-all`, { method: 'POST' })
      if (!res.ok) throw new Error('Failed to reset all faults')
      showToast('All simulated faults cleared — FaultLab restored', 'success')
      await fetchAll()
    } catch (e) {
      showToast(e.message, 'error')
    } finally {
      setBusyFault(null)
    }
  }

  const testApiWork = async () => {
    const start = performance.now()
    try {
      const res = await fetch(`${API_BASE}/api/work`)
      const elapsed = Math.round(performance.now() - start)
      if (!res.ok) {
        showToast(`/api/work returned HTTP ${res.status} in ${elapsed}ms`, 'error')
      } else {
        const data = await res.json()
        showToast(`/api/work HTTP 200 (${data.order_id}) in ${elapsed}ms`, 'success')
      }
      await fetchAll()
    } catch {
      showToast('/api/work request failed (network/service offline)', 'error')
    }
  }

  const triggerCrash = async (overridePayload = null) => {
    setBusyFault('CRASH')
    try {
      const payload = overridePayload || {
        crash_type: crashForm.crash_type || 'custom_website_crash',
        http_status: Number(crashForm.http_status) || 500,
        error_message: crashForm.error_message || 'Simulated website crash',
        cpu_spike: crashForm.cpu_spike ? Number(crashForm.cpu_spike) : null,
        ram_spike: crashForm.ram_spike ? Number(crashForm.ram_spike) : null,
      }
      const res = await fetch(`${API_BASE}/faults/crash`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Crash trigger failed')
      showToast(`Website crashed (${payload.crash_type})! Backup ${data.backup?.backup_id} saved.`, 'error')
      await fetchAll()
    } catch (e) {
      showToast(e.message, 'error')
    } finally {
      setBusyFault(null)
    }
  }

  const restoreBackup = async (backupId) => {
    setBusyFault('BACKUP')
    try {
      const res = await fetch(`${API_BASE}/backups/restore/${backupId}`, { method: 'POST' })
      if (!res.ok) throw new Error('Backup restore failed')
      showToast(`Restored FaultLab cleanly from backup ${backupId}`, 'success')
      await fetchAll()
    } catch (e) {
      showToast(e.message, 'error')
    } finally {
      setBusyFault(null)
    }
  }

  const clearLogs = async () => {
    await fetch(`${API_BASE}/logs/clear`, { method: 'POST' })
    await fetchAll()
    showToast('Log buffer cleared', 'info')
  }

  const cpu = metrics?.cpu_percent ?? 0
  const ram = metrics?.ram_percent ?? 0
  const latency = metrics?.api_response_time_ms ?? 0
  const successRate = metrics?.request_success_rate ?? 100
  const healthStatus = metrics?.health_status ?? 'UNKNOWN'
  const serverStatus = metrics?.server_status ?? 'UNKNOWN'
  const healthScore = metrics?.health_score ?? 0
  const activeCount = metrics?.active_fault_list?.length ?? 0
  const history = metrics?.history ?? []

  return (
    <div className="layout">
      <aside className="sidebar">
        <div>
          <div className="brand">
            <div className="brand-icon">
              <Flame size={20} />
            </div>
            <div>
              <h1>FaultLab</h1>
              <span>Chaos Target App</span>
            </div>
          </div>

          <nav className="nav-list">
            <button
              className={`nav-item ${activeTab === 'dashboard' ? 'active' : ''}`}
              onClick={() => setActiveTab('dashboard')}
            >
              <Activity size={16} />
              System Overview
            </button>
            <button
              className={`nav-item ${activeTab === 'faults' ? 'active' : ''}`}
              onClick={() => setActiveTab('faults')}
            >
              <Zap size={16} />
              Fault Simulator ({activeCount})
            </button>
            <button
              className={`nav-item ${activeTab === 'logs' ? 'active' : ''}`}
              onClick={() => setActiveTab('logs')}
            >
              <Terminal size={16} />
              Error & App Logs
            </button>
          </nav>
        </div>

        <div className="sidebar-footer">
          <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            Backend:{' '}
            <strong style={{ color: connected ? '#34d399' : '#f87171' }}>
              {connected ? 'CONNECTED (:8001)' : 'OFFLINE'}
            </strong>
          </div>
          <a className="external-link" href={SENTINEL_UI_URL} target="_blank" rel="noreferrer">
            <span>Open Project Sentinel</span>
            <ExternalLink size={14} />
          </a>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="topbar-title">
            <h2>FaultLab Target Infrastructure Console</h2>
            <p>
              Controlled failure simulation environment monitored continuously by Project Sentinel.
            </p>
          </div>
          <div className="topbar-actions">
            <span className={`badge ${STATUS_BADGE_MAP[healthStatus] || 'badge-degraded'}`}>
              <HeartPulse size={13} />
              {healthStatus} ({healthScore}/100)
            </span>
            <button className="btn" onClick={testApiWork}>
              <Play size={14} />
              Test /api/work
            </button>
            <button
              className="btn btn-success"
              onClick={resetAllFaults}
              disabled={busyFault === 'ALL' || activeCount === 0}
            >
              <RotateCcw size={14} />
              Reset All Faults ({activeCount})
            </button>
          </div>
        </header>

        {/* KPI Cards */}
        <section className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-header">
              <span>Server Status</span>
              <Server size={16} color="#60a5fa" />
            </div>
            <div className="kpi-value" style={{ fontSize: 22 }}>
              <span className={`badge ${STATUS_BADGE_MAP[serverStatus] || 'badge-degraded'}`}>
                {serverStatus}
              </span>
            </div>
            <div className="kpi-sub">Uptime: {Math.round(metrics?.uptime_seconds ?? 0)}s</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-header">
              <span>CPU Utilization</span>
              <Cpu size={16} color={cpu > 80 ? '#f87171' : '#34d399'} />
            </div>
            <div className="kpi-value" style={{ color: cpu > 80 ? '#f87171' : 'var(--text-primary)' }}>
              {cpu.toFixed(1)}%
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, cpu)}%`,
                  background: cpu > 80 ? '#ef4444' : '#3b82f6',
                }}
              />
            </div>
            <div className="kpi-sub">Host real CPU: {metrics?.real_cpu_percent ?? 0}%</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-header">
              <span>RAM Utilization</span>
              <Database size={16} color={ram > 85 ? '#f87171' : '#8b5cf6'} />
            </div>
            <div className="kpi-value" style={{ color: ram > 85 ? '#f87171' : 'var(--text-primary)' }}>
              {ram.toFixed(1)}%
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, ram)}%`,
                  background: ram > 85 ? '#ef4444' : '#8b5cf6',
                }}
              />
            </div>
            <div className="kpi-sub">
              {Math.round(metrics?.ram_used_mb ?? 0)} / {Math.round(metrics?.ram_total_mb ?? 0)} MB (sim)
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-header">
              <span>API Response Time</span>
              <Activity size={16} color={latency > 800 ? '#fbbf24' : '#06b6d4'} />
            </div>
            <div className="kpi-value" style={{ color: latency > 800 ? '#fbbf24' : 'var(--text-primary)' }}>
              {latency.toFixed(0)} ms
            </div>
            <div className="kpi-sub">P95 latency: {(metrics?.p95_response_time_ms ?? 0).toFixed(0)} ms</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-header">
              <span>Request Success Rate</span>
              <ShieldAlert size={16} color={successRate < 90 ? '#f87171' : '#34d399'} />
            </div>
            <div className="kpi-value" style={{ color: successRate < 90 ? '#f87171' : '#34d399' }}>
              {successRate.toFixed(1)}%
            </div>
            <div className="kpi-sub">
              Total: {metrics?.total_requests ?? 0} | Failed: {metrics?.failed_requests ?? 0}
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-header">
              <span>Application Errors</span>
              <AlertTriangle size={16} color="#fb923c" />
            </div>
            <div className="kpi-value" style={{ color: (metrics?.errors_last_minute ?? 0) > 0 ? '#fb923c' : 'var(--text-primary)' }}>
              {metrics?.error_count ?? 0}
            </div>
            <div className="kpi-sub">Last 60s: {metrics?.errors_last_minute ?? 0} errors</div>
          </div>
        </section>

        {/* Fault Control Deck */}
        {(activeTab === 'dashboard' || activeTab === 'faults') && (
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">
                <Zap size={18} color="#fbbf24" />
                Controlled Fault Injection Controls
              </div>
              <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                All simulations are safe and isolated — zero real host damage.
              </span>
            </div>

            <div className="fault-grid">
              {faults.map((f) => (
                <div key={f.key} className={`fault-card ${f.active ? 'active' : ''}`}>
                  <div>
                    <div className="fault-top">
                      <div>
                        <div className="fault-name">
                          {f.label}{' '}
                          <span
                            className={`badge ${f.tier === 'MILD' ? 'badge-degraded' : 'badge-critical'}`}
                            style={{ marginLeft: 4, fontSize: 10 }}
                          >
                            {f.tier === 'MILD' ? 'MILD · AUTO-HEAL' : 'CRITICAL · ALERT'}
                          </span>
                        </div>
                        <div className="fault-desc">{f.description}</div>
                      </div>
                      <span className={`badge ${f.active ? 'badge-critical' : 'badge-healthy'}`}>
                        {f.active ? 'ACTIVE' : 'NORMAL'}
                      </span>
                    </div>
                  </div>
                  <div className="fault-actions">
                    <button
                      className="btn btn-danger"
                      onClick={() => triggerFault(f.key)}
                      disabled={f.active || busyFault === f.key}
                    >
                      <Flame size={13} />
                      Trigger Fault
                    </button>
                    <button
                      className="btn btn-success"
                      onClick={() => resetFault(f.key)}
                      disabled={!f.active || busyFault === f.key}
                    >
                      <RefreshCw size={13} />
                      Reset
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Website Crash Simulator (Any Crash Type) + Pre-Crash Backups */}
        {(activeTab === 'dashboard' || activeTab === 'faults') && (
          <section className="charts-grid">
            <div className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <div className="panel-title">
                  <Skull size={18} color="#f87171" />
                  Website Crash Simulator (Any Crash Type)
                </div>
                {metrics?.custom_crash && (
                  <span className="badge badge-critical">CRASHED ({metrics.custom_crash.http_status})</span>
                )}
              </div>
              <p style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginBottom: 12 }}>
                Simulate any website crash. FaultLab automatically captures a pre-crash backup before crashing.
              </p>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 14 }}>
                {[
                  { label: '500 Fatal Exception', crash_type: 'fatal_exception_500', http_status: 500, error_message: 'Uncaught RuntimeException in storefront renderer' },
                  { label: '502 Bad Gateway', crash_type: 'bad_gateway_502', http_status: 502, error_message: 'Upstream reverse proxy received invalid response' },
                  { label: '504 Gateway Timeout', crash_type: 'gateway_timeout_504', http_status: 504, error_message: 'Upstream origin server timed out after 30000ms', latency_ms: 3500 },
                  { label: 'OOM Process Crash', crash_type: 'oom_memory_crash', http_status: 503, error_message: 'Node/Python worker terminated due to Out-Of-Memory', ram_spike: 96 },
                  { label: 'DB Corruption Outage', crash_type: 'database_corruption_crash', http_status: 500, error_message: 'Primary SQLite/Postgres WAL corruption detected' },
                ].map((preset) => (
                  <button
                    key={preset.crash_type}
                    className="btn btn-danger"
                    style={{ fontSize: 11.5, padding: '6px 10px' }}
                    onClick={() => triggerCrash(preset)}
                    disabled={busyFault === 'CRASH'}
                  >
                    {preset.label}
                  </button>
                ))}
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 110px', gap: 10, marginBottom: 10 }}>
                <input
                  style={{ background: 'var(--bg-primary)', border: '1px solid var(--border)', color: 'var(--text-primary)', borderRadius: 8, padding: '8px 10px', fontSize: 12.5 }}
                  value={crashForm.crash_type}
                  onChange={(e) => setCrashForm({ ...crashForm, crash_type: e.target.value })}
                  placeholder="Custom crash type (e.g. ssl_handshake_crash)"
                />
                <input
                  type="number"
                  min="400"
                  max="599"
                  style={{ background: 'var(--bg-primary)', border: '1px solid var(--border)', color: 'var(--text-primary)', borderRadius: 8, padding: '8px 10px', fontSize: 12.5 }}
                  value={crashForm.http_status}
                  onChange={(e) => setCrashForm({ ...crashForm, http_status: e.target.value })}
                  placeholder="HTTP 500"
                />
              </div>
              <input
                style={{ width: '100%', background: 'var(--bg-primary)', border: '1px solid var(--border)', color: 'var(--text-primary)', borderRadius: 8, padding: '8px 10px', fontSize: 12.5, marginBottom: 10 }}
                value={crashForm.error_message}
                onChange={(e) => setCrashForm({ ...crashForm, error_message: e.target.value })}
                placeholder="Custom crash error log message..."
              />
              <div style={{ display: 'flex', gap: 10 }}>
                <button
                  className="btn btn-danger"
                  style={{ flex: 1, justifyContent: 'center' }}
                  onClick={() => triggerCrash()}
                  disabled={busyFault === 'CRASH'}
                >
                  <Skull size={14} />
                  Trigger Custom Website Crash
                </button>
                <button
                  className="btn btn-success"
                  onClick={resetAllFaults}
                  disabled={!metrics?.custom_crash}
                >
                  <RotateCcw size={14} />
                  Recover
                </button>
              </div>
            </div>

            <div className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <div className="panel-title">
                  <HardDrive size={18} color="#34d399" />
                  Automatic Pre-Crash Backups ({backups.length})
                </div>
              </div>
              <div style={{ maxHeight: 240, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8 }}>
                {backups.slice(0, 8).map((b) => (
                  <div
                    key={b.backup_id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 10,
                      padding: '8px 12px',
                      borderRadius: 8,
                      background: 'var(--bg-secondary)',
                      border: '1px solid var(--border)',
                      fontSize: 12,
                    }}
                  >
                    <div>
                      <div style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: '#34d399' }}>
                        {b.backup_id}
                      </div>
                      <div style={{ color: 'var(--text-secondary)' }}>
                        {b.trigger_reason} · {new Date(b.created_at).toLocaleTimeString()}
                      </div>
                    </div>
                    <button
                      className="btn btn-success"
                      style={{ padding: '5px 10px', fontSize: 11.5 }}
                      onClick={() => restoreBackup(b.backup_id)}
                      disabled={busyFault === 'BACKUP'}
                    >
                      Restore
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </section>
        )}

        {/* Charts */}
        {activeTab === 'dashboard' && (
          <section className="charts-grid">
            <div className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <div className="panel-title">CPU & RAM Utilization (%)</div>
              </div>
              <div style={{ width: '100%', height: 240 }}>
                <ResponsiveContainer>
                  <AreaChart data={history}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                    <YAxis domain={[0, 100]} stroke="#64748b" fontSize={11} />
                    <Tooltip
                      contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
                    />
                    <Area type="monotone" dataKey="cpu" name="CPU %" stroke="#3b82f6" fill="rgba(59,130,246,0.2)" />
                    <Area type="monotone" dataKey="ram" name="RAM %" stroke="#8b5cf6" fill="rgba(139,92,246,0.2)" />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="panel" style={{ marginBottom: 0 }}>
              <div className="panel-header">
                <div className="panel-title">API Latency (ms) & Success Rate (%)</div>
              </div>
              <div style={{ width: '100%', height: 240 }}>
                <ResponsiveContainer>
                  <LineChart data={history}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                    <YAxis yAxisId="left" stroke="#64748b" fontSize={11} />
                    <YAxis yAxisId="right" orientation="right" domain={[0, 100]} stroke="#64748b" fontSize={11} />
                    <Tooltip
                      contentStyle={{ background: '#0f172a', border: '1px solid #334155', borderRadius: 8 }}
                    />
                    <Line yAxisId="left" type="monotone" dataKey="latency" name="Latency (ms)" stroke="#f59e0b" dot={false} strokeWidth={2} />
                    <Line yAxisId="right" type="monotone" dataKey="success_rate" name="Success %" stroke="#10b981" dot={false} strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </section>
        )}

        {/* Error Logs */}
        {(activeTab === 'dashboard' || activeTab === 'logs') && (
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">
                <Terminal size={17} color="#60a5fa" />
                Live Application & Error Logs ({logs.length})
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                {['ALL', 'CRITICAL', 'ERROR', 'WARN', 'INFO'].map((lvl) => (
                  <button
                    key={lvl}
                    className={`btn ${logFilter === lvl ? 'btn-primary' : ''}`}
                    style={{ padding: '5px 10px', fontSize: 12 }}
                    onClick={() => setLogFilter(lvl)}
                  >
                    {lvl}
                  </button>
                ))}
                <button className="btn" style={{ padding: '5px 10px', fontSize: 12 }} onClick={clearLogs}>
                  <Trash2 size={13} />
                  Clear
                </button>
              </div>
            </div>

            <div className="log-list">
              {logs.length === 0 ? (
                <div style={{ padding: 20, color: 'var(--text-muted)', textAlign: 'center' }}>
                  No log entries matching filter.
                </div>
              ) : (
                logs.map((log) => (
                  <div key={log.id} className="log-row">
                    <span style={{ color: 'var(--text-muted)' }}>
                      {new Date(log.timestamp).toLocaleTimeString()}
                    </span>
                    <span className={`log-level lvl-${log.level}`}>{log.level}</span>
                    <span className="log-source" style={{ color: '#93c5fd' }}>
                      {log.source}
                    </span>
                    <span style={{ color: 'var(--text-primary)' }}>
                      {log.message}
                      {log.details ? (
                        <span style={{ color: 'var(--text-muted)', marginLeft: 8 }}>— {log.details}</span>
                      ) : null}
                    </span>
                  </div>
                ))
              )}
            </div>
          </section>
        )}

        {toast && (
          <div className="toast">
            <strong style={{ marginRight: 6 }}>
              {toast.tone === 'error' ? '⚠' : toast.tone === 'success' ? '✓' : 'ℹ'}
            </strong>
            {toast.msg}
          </div>
        )}
      </main>
    </div>
  )
}
