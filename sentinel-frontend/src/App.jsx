import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  Brain,
  CheckCircle2,
  Cpu,
  Database,
  ExternalLink,
  Eye,
  HeartPulse,
  History,
  Radar,
  RefreshCw,
  Settings,
  Shield,
  ShieldCheck,
  Sliders,
  Terminal,
  Wrench,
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
import IncidentDetailModal from './components/IncidentDetailModal'
import RecoveryApprovalModal from './components/RecoveryApprovalModal'

const API_BASE = import.meta.env.VITE_SENTINEL_API_URL || 'http://localhost:8002'
const FAULTLAB_UI_URL = import.meta.env.VITE_FAULTLAB_UI_URL || 'http://localhost:5173'

export default function App() {
  const [activeTab, setActiveTab] = useState('overview')
  const [dashboard, setDashboard] = useState(null)
  const [incidents, setIncidents] = useState([])
  const [logs, setLogs] = useState([])
  const [logFilter, setLogFilter] = useState('ALL')
  const [incidentFilter, setIncidentFilter] = useState('ALL')
  const [recoveryCatalog, setRecoveryCatalog] = useState([])
  const [recoveryHistory, setRecoveryHistory] = useState([])
  const [settings, setSettings] = useState(null)
  const [aiConfig, setAiConfig] = useState({
    provider: 'auto',
    detectedProvider: 'none',
    model: '',
    baseUrl: '',
    apiKey: '',
    keyConfigured: false,
    keyMasked: '',
  })
  const [showAIKey, setShowAIKey] = useState(false)
  const [savingAIConfig, setSavingAIConfig] = useState(false)
  const [testingAI, setTestingAI] = useState(false)
  const [aiTestResult, setAiTestResult] = useState(null)
  const [predictionLoading, setPredictionLoading] = useState(false)
  const [manualPrediction, setManualPrediction] = useState(null)
  const [selectedIncident, setSelectedIncident] = useState(null)
  const [approvalIncident, setApprovalIncident] = useState(null)
  const [recoveryBusy, setRecoveryBusy] = useState(false)
  const [rerunningAI, setRerunningAI] = useState(false)
  const [toasts, setToasts] = useState([])

  const seenIncidentStatesRef = useRef({})

  const pushToast = useCallback((message, tone = 'info') => {
    const id = `${Date.now()}-${Math.random()}`
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 5000)
  }, [])

  const fetchAll = useCallback(async () => {
    try {
      const [dRes, iRes, lRes, cRes, hRes] = await Promise.all([
        fetch(`${API_BASE}/api/dashboard`),
        fetch(`${API_BASE}/api/incidents`),
        fetch(`${API_BASE}/api/logs?limit=120&level=${logFilter}`),
        fetch(`${API_BASE}/api/recovery/actions`),
        fetch(`${API_BASE}/api/recovery/history`),
      ])
      if (!dRes.ok) return
      const [dData, iData, lData, cData, hData] = await Promise.all([
        dRes.json(),
        iRes.json(),
        lRes.json(),
        cRes.json(),
        hRes.json(),
      ])

      setDashboard(dData)
      const list = iData.incidents || []
      setIncidents(list)
      setLogs(lData.logs || [])
      setRecoveryCatalog(cData.actions || [])
      setRecoveryHistory(hData.history || [])

      // Real-time notifications for new/changed incidents
      const prevMap = seenIncidentStatesRef.current
      const isInitial = Object.keys(prevMap).length === 0
      list.forEach((inc) => {
        const prevStatus = prevMap[inc.id]
        if (!prevStatus && !isInitial) {
          pushToast(`New Incident Detected: ${inc.id} — ${inc.title}`, 'error')
        } else if (prevStatus && prevStatus !== inc.status) {
          if (inc.status === 'AWAITING_APPROVAL') {
            pushToast(`${inc.id} AI Investigation complete — awaiting approval`, 'warn')
          } else if (inc.status === 'RESOLVED') {
            pushToast(`${inc.id} verified & resolved!`, 'success')
          } else if (inc.status === 'VERIFICATION_FAILED') {
            pushToast(`${inc.id} recovery verification failed!`, 'error')
          }
        }
        prevMap[inc.id] = inc.status
      })

      // Refresh open modal incident if selected
      setSelectedIncident((curr) => (curr ? list.find((x) => x.id === curr.id) || curr : null))
    } catch {
      // Backend offline
    }
  }, [logFilter, pushToast])

  const fetchSettings = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/settings`)
      if (res.ok) {
        const data = await res.json()
        setSettings(data.settings)
      }
    } catch {
      // Ignore
    }
  }, [])

  const fetchAIConfig = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/ai/config`)
      if (res.ok) {
        const data = await res.json()
        setAiConfig({
          provider: data.provider || 'auto',
          detectedProvider: data.detected_provider || 'none',
          model: data.model || '',
          baseUrl: data.base_url || '',
          apiKey: '',
          keyConfigured: data.key_configured,
          keyMasked: data.key_masked || '',
        })
      }
    } catch {
      // Ignore
    }
  }, [])

  useEffect(() => {
    fetchAll()
    fetchSettings()
    fetchAIConfig()
    const timer = setInterval(fetchAll, 2000)
    return () => clearInterval(timer)
  }, [fetchAll, fetchSettings, fetchAIConfig])

  const triggerManualPoll = async () => {
    await fetch(`${API_BASE}/api/monitor/poll`, { method: 'POST' })
    await fetchAll()
    pushToast('Manual telemetry poll & anomaly scan completed', 'info')
  }

  const acknowledgeAlert = async (alertId) => {
    await fetch(`${API_BASE}/api/alerts/${alertId}/acknowledge`, { method: 'POST' })
    await fetchAll()
  }

  const restoreCrashBackup = async (backupId) => {
    const res = await fetch(`${API_BASE}/api/backups/${backupId}/restore`, { method: 'POST' })
    if (res.ok) {
      await fetchAll()
      pushToast(`FaultLab restored from pre-crash backup ${backupId}`, 'success')
    } else {
      pushToast('Failed to restore crash backup', 'error')
    }
  }

  const refreshAIPrediction = async () => {
    setPredictionLoading(true)
    try {
      const res = await fetch(`${API_BASE}/api/ai/predict?refresh=true`)
      if (res.ok) {
        const data = await res.json()
        setManualPrediction(data)
        pushToast('AI predictive error forecast updated', 'info')
      }
    } finally {
      setPredictionLoading(false)
    }
  }

  const handleApproveRecovery = async (incidentId, actionName, approvedBy) => {
    setRecoveryBusy(true)
    try {
      const res = await fetch(`${API_BASE}/api/incidents/${incidentId}/approve-recovery`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action_name: actionName, approved_by: approvedBy }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Recovery failed')
      setApprovalIncident(null)
      setSelectedIncident(data)
      await fetchAll()
      if (data.status === 'RESOLVED') {
        pushToast(`${incidentId} recovered and verified healthy!`, 'success')
      } else {
        pushToast(`${incidentId} recovery verification failed — check report`, 'error')
      }
    } catch (e) {
      pushToast(e.message, 'error')
    } finally {
      setRecoveryBusy(false)
    }
  }

  const handleRejectRecovery = async (incidentId, reason, rejectedBy) => {
    setRecoveryBusy(true)
    try {
      const res = await fetch(`${API_BASE}/api/incidents/${incidentId}/reject-recovery`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason, rejected_by: rejectedBy }),
      })
      const data = await res.json()
      setApprovalIncident(null)
      setSelectedIncident(data)
      await fetchAll()
      pushToast(`${incidentId} automated recovery rejected`, 'warn')
    } finally {
      setRecoveryBusy(false)
    }
  }

  const handleRerunAI = async (incidentId) => {
    setRerunningAI(true)
    try {
      const res = await fetch(`${API_BASE}/api/incidents/${incidentId}/investigate`, { method: 'POST' })
      if (res.ok) {
        const updated = await res.json()
        setSelectedIncident(updated)
        await fetchAll()
        pushToast(`${incidentId} AI investigation refreshed`, 'info')
      }
    } finally {
      setRerunningAI(false)
    }
  }

  const saveSettings = async (e) => {
    e.preventDefault()
    const res = await fetch(`${API_BASE}/api/settings`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(settings),
    })
    if (res.ok) {
      const data = await res.json()
      setSettings(data.settings)
      pushToast('Anomaly detection thresholds saved to SQLite', 'success')
    }
  }

  const saveAIConfig = async (e) => {
    e.preventDefault()
    setSavingAIConfig(true)
    setAiTestResult(null)
    try {
      const res = await fetch(`${API_BASE}/api/ai/config`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: aiConfig.provider || 'auto',
          api_key: aiConfig.apiKey || null,
          model: aiConfig.model || null,
          base_url: aiConfig.baseUrl || null,
          clear_key: aiConfig.provider === 'none',
        }),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'Could not save AI configuration')
      setAiConfig({
        provider: data.provider,
        detectedProvider: data.detected_provider,
        model: data.model,
        baseUrl: data.base_url || '',
        apiKey: '',
        keyConfigured: data.key_configured,
        keyMasked: data.key_masked || '',
      })
      await fetchAll()
      pushToast(
        data.enabled
          ? `AI enabled (${data.detected_provider}: ${data.model})`
          : 'AI API key cleared; deterministic fallback is active',
        'success',
      )
    } catch (e) {
      pushToast(e.message, 'error')
    } finally {
      setSavingAIConfig(false)
    }
  }

  const clearAIKey = async () => {
    setSavingAIConfig(true)
    setAiTestResult(null)
    try {
      const res = await fetch(`${API_BASE}/api/ai/config`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: 'none', clear_key: true }),
      })
      const data = await res.json()
      setAiConfig({
        provider: 'none',
        detectedProvider: 'none',
        model: '',
        baseUrl: '',
        apiKey: '',
        keyConfigured: false,
        keyMasked: '',
      })
      await fetchAll()
      pushToast('API key removed; deterministic fallback active', 'info')
    } finally {
      setSavingAIConfig(false)
    }
  }

  const testAIConnection = async () => {
    setTestingAI(true)
    setAiTestResult(null)
    try {
      const res = await fetch(`${API_BASE}/api/ai/test`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: aiConfig.provider || 'auto',
          api_key: aiConfig.apiKey || null,
          model: aiConfig.model || null,
          base_url: aiConfig.baseUrl || null,
        }),
      })
      const data = await res.json()
      setAiTestResult(data)
      pushToast(data.message, data.ok ? 'success' : 'error')
    } catch (e) {
      setAiTestResult({ ok: false, message: e.message })
      pushToast(e.message, 'error')
    } finally {
      setTestingAI(false)
    }
  }

  const m = dashboard?.latest_metrics || {}
  const stats = dashboard?.stats || {}
  const zScores = dashboard?.z_scores || {}
  const chartData = (dashboard?.telemetry_history || []).map((row) => ({
    ...row,
    time: new Date(row.timestamp).toLocaleTimeString([], { hour12: false, minute: '2-digit', second: '2-digit' }),
  }))

  const activeIncidents = incidents.filter((i) => !['RESOLVED', 'REJECTED'].includes(i.status))
  const filteredIncidents =
    incidentFilter === 'ALL' ? incidents : incidents.filter((i) => i.status === incidentFilter)
  const healthStatus = m.health_status || 'UNKNOWN'

  return (
    <div className="layout">
      <aside className="sidebar">
        <div>
          <div className="brand">
            <div className="brand-icon">
              <Shield size={20} />
            </div>
            <div>
              <h1>Project Sentinel</h1>
              <span>Autonomous Ops AI</span>
            </div>
          </div>

          <nav className="nav-list">
            <button
              className={`nav-item ${activeTab === 'overview' ? 'active' : ''}`}
              onClick={() => setActiveTab('overview')}
            >
              <span className="nav-item-left">
                <Activity size={16} />
                Operations Overview
              </span>
            </button>
            <button
              className={`nav-item ${activeTab === 'incidents' ? 'active' : ''}`}
              onClick={() => setActiveTab('incidents')}
            >
              <span className="nav-item-left">
                <AlertOctagon size={16} />
                Incidents & AI RCA
              </span>
              {activeIncidents.length > 0 && <span className="nav-pill">{activeIncidents.length}</span>}
            </button>
            <button
              className={`nav-item ${activeTab === 'recovery' ? 'active' : ''}`}
              onClick={() => setActiveTab('recovery')}
            >
              <span className="nav-item-left">
                <Wrench size={16} />
                Autonomous Recovery
              </span>
            </button>
            <button
              className={`nav-item ${activeTab === 'telemetry' ? 'active' : ''}`}
              onClick={() => setActiveTab('telemetry')}
            >
              <span className="nav-item-left">
                <Terminal size={16} />
                Telemetry & Logs
              </span>
            </button>
            <button
              className={`nav-item ${activeTab === 'settings' ? 'active' : ''}`}
              onClick={() => setActiveTab('settings')}
            >
              <span className="nav-item-left">
                <Sliders size={16} />
                Thresholds & AI Config
              </span>
            </button>
          </nav>
        </div>

        <div className="sidebar-footer">
          <div className="status-box">
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: 'var(--text-secondary)' }}>FaultLab Link:</span>
              <strong style={{ color: dashboard?.faultlab_reachable ? '#34d399' : '#f87171' }}>
                {dashboard?.faultlab_reachable ? 'ONLINE' : 'UNREACHABLE'}
              </strong>
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ color: 'var(--text-secondary)' }}>AI Engine:</span>
              <strong style={{ color: '#a78bfa' }}>
                {dashboard?.ai_mode?.includes('GENERATIVE') ? 'GenAI Active' : 'Fallback Mode'}
              </strong>
            </div>
          </div>
          <a className="external-link" href={FAULTLAB_UI_URL} target="_blank" rel="noreferrer">
            <span>Open FaultLab Console</span>
            <ExternalLink size={14} />
          </a>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="topbar-title">
            <h2>Autonomous Operations Command Center</h2>
            <p>
              Real-time monitoring, statistical anomaly detection, AI root-cause investigation, and verified recovery.
            </p>
          </div>
          <div className="topbar-actions">
            <span className={`badge badge-${healthStatus === 'HEALTHY' ? 'healthy' : healthStatus === 'DEGRADED' ? 'degraded' : 'critical'}`}>
              <HeartPulse size={13} />
              INFRA: {healthStatus} ({m.health_score ?? 0}/100)
            </span>
            <button className="btn" onClick={triggerManualPoll}>
              <RefreshCw size={14} />
              Poll Now
            </button>
          </div>
        </header>

        {/* Critical Attack Alerts */}
        {(dashboard?.critical_alerts || []).length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 16 }}>
            {dashboard.critical_alerts.map((al) => {
              const incObj = incidents.find((i) => i.id === al.incident_id)
              return (
                <div
                  key={al.id}
                  className="alert-banner"
                  style={{
                    marginBottom: 0,
                    background: 'linear-gradient(90deg, rgba(239, 68, 68, 0.24), rgba(153, 27, 27, 0.16))',
                    borderColor: '#ef4444',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <AlertOctagon size={22} color="#f87171" />
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="badge badge-CRITICAL">{al.severity} ALERT</span>
                        <strong style={{ fontSize: 14, color: '#fecaca' }}>{al.title}</strong>
                      </div>
                      <div style={{ fontSize: 12.5, color: '#fee2e2', marginTop: 2 }}>{al.message}</div>
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    {incObj && (
                      <button className="btn btn-emerald" onClick={() => setApprovalIncident(incObj)}>
                        <ShieldCheck size={14} />
                        Approve Recovery
                      </button>
                    )}
                    <button className="btn" onClick={() => acknowledgeAlert(al.id)}>
                      Acknowledge
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Active Incident Banner */}
        {activeIncidents.length > 0 && (
          <div className="alert-banner">
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <AlertTriangle size={22} color="#f87171" />
              <div>
                <strong style={{ fontSize: 14 }}>
                  {activeIncidents.length} Active Incident{activeIncidents.length > 1 ? 's' : ''} Detected
                </strong>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
                  Latest: {activeIncidents[0].id} — {activeIncidents[0].title} ({activeIncidents[0].status})
                </div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn" onClick={() => setSelectedIncident(activeIncidents[0])}>
                <Brain size={14} />
                Inspect AI Diagnosis
              </button>
              <button className="btn btn-emerald" onClick={() => setApprovalIncident(activeIncidents[0])}>
                <ShieldCheck size={14} />
                Approve Recovery
              </button>
            </div>
          </div>
        )}

        {/* OVERVIEW TAB */}
        {activeTab === 'overview' && (
          <>
            <section className="kpi-grid">
              <div className="kpi-card">
                <div className="kpi-header">
                  <span>Infrastructure Health</span>
                  <HeartPulse size={16} color={healthStatus === 'HEALTHY' ? '#34d399' : '#f87171'} />
                </div>
                <div className="kpi-value" style={{ color: healthStatus === 'HEALTHY' ? '#34d399' : '#f87171' }}>
                  {m.health_score ?? 0}%
                </div>
                <div className="kpi-sub">Status: {healthStatus}</div>
              </div>

              <div className="kpi-card">
                <div className="kpi-header">
                  <span>CPU / RAM Usage</span>
                  <Cpu size={16} color="#60a5fa" />
                </div>
                <div className="kpi-value" style={{ fontSize: 21 }}>
                  {(m.cpu_percent ?? 0).toFixed(1)}% / {(m.ram_percent ?? 0).toFixed(1)}%
                </div>
                <div className="kpi-sub">
                  Z-scores: CPU {zScores.cpu ?? 0} | RAM {zScores.ram ?? 0}
                </div>
              </div>

              <div className="kpi-card">
                <div className="kpi-header">
                  <span>API Response Time</span>
                  <Activity size={16} color="#f59e0b" />
                </div>
                <div className="kpi-value">{(m.api_response_time_ms ?? 0).toFixed(0)} ms</div>
                <div className="kpi-sub">Success Rate: {(m.request_success_rate ?? 100).toFixed(1)}%</div>
              </div>

              <div className="kpi-card">
                <div className="kpi-header">
                  <span>Active Incidents</span>
                  <AlertOctagon size={16} color={activeIncidents.length > 0 ? '#f87171' : '#34d399'} />
                </div>
                <div className="kpi-value" style={{ color: activeIncidents.length > 0 ? '#f87171' : '#34d399' }}>
                  {stats.active_incidents ?? 0}
                </div>
                <div className="kpi-sub">Total tracked: {stats.total_incidents ?? 0}</div>
              </div>

              <div className="kpi-card">
                <div className="kpi-header">
                  <span>Error Count</span>
                  <Database size={16} color="#fb923c" />
                </div>
                <div className="kpi-value">{m.error_count ?? 0}</div>
                <div className="kpi-sub">Recent rate: {m.errors_last_minute ?? 0} / min</div>
              </div>

              <div className="kpi-card">
                <div className="kpi-header">
                  <span>Recovery Success Rate</span>
                  <CheckCircle2 size={16} color="#34d399" />
                </div>
                <div className="kpi-value" style={{ color: '#34d399' }}>
                  {(stats.recovery_success_rate ?? 100).toFixed(1)}%
                </div>
                <div className="kpi-sub">Verified actions: {stats.recovery_executions ?? 0}</div>
              </div>
            </section>

            {/* Live Charts */}
            <section className="charts-grid">
              <div className="panel" style={{ marginBottom: 0 }}>
                <div className="panel-header">
                  <div className="panel-title">CPU & RAM Telemetry Stream (%)</div>
                </div>
                <div style={{ width: '100%', height: 250 }}>
                  <ResponsiveContainer>
                    <AreaChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                      <YAxis domain={[0, 100]} stroke="#64748b" fontSize={11} />
                      <Tooltip contentStyle={{ background: '#0b1120', border: '1px solid #334155', borderRadius: 8 }} />
                      <Area type="monotone" dataKey="cpu_percent" name="CPU %" stroke="#3b82f6" fill="rgba(59,130,246,0.2)" />
                      <Area type="monotone" dataKey="ram_percent" name="RAM %" stroke="#8b5cf6" fill="rgba(139,92,246,0.2)" />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="panel" style={{ marginBottom: 0 }}>
                <div className="panel-header">
                  <div className="panel-title">API Latency (ms) & Health Score</div>
                </div>
                <div style={{ width: '100%', height: 250 }}>
                  <ResponsiveContainer>
                    <LineChart data={chartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                      <YAxis yAxisId="left" stroke="#64748b" fontSize={11} />
                      <YAxis yAxisId="right" orientation="right" domain={[0, 100]} stroke="#64748b" fontSize={11} />
                      <Tooltip contentStyle={{ background: '#0b1120', border: '1px solid #334155', borderRadius: 8 }} />
                      <Line yAxisId="left" type="monotone" dataKey="api_response_time_ms" name="Latency (ms)" stroke="#f59e0b" dot={false} strokeWidth={2} />
                      <Line yAxisId="right" type="monotone" dataKey="health_score" name="Health Score" stroke="#10b981" dot={false} strokeWidth={2} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </section>

            {/* AI Predictive Error Forecast */}
            <section className="panel" style={{ borderColor: 'rgba(139, 92, 246, 0.4)' }}>
              <div className="panel-header">
                <div className="panel-title">
                  <Brain size={18} color="#a78bfa" />
                  AI Predictive Error Forecast (What May Happen Next)
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <span className={`badge badge-${(manualPrediction || dashboard?.prediction)?.overall_risk_level === 'LOW' ? 'RESOLVED' : (manualPrediction || dashboard?.prediction)?.overall_risk_level === 'ELEVATED' ? 'MEDIUM' : 'CRITICAL'}`}>
                    RISK: {(manualPrediction || dashboard?.prediction)?.overall_risk_level || 'LOW'}
                  </span>
                  <button className="btn btn-purple" style={{ padding: '5px 11px', fontSize: 12 }} onClick={refreshAIPrediction} disabled={predictionLoading}>
                    <RefreshCw size={13} />
                    {predictionLoading ? 'Forecasting...' : 'Predict Now'}
                  </button>
                </div>
              </div>
              <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 14 }}>
                {(manualPrediction || dashboard?.prediction)?.summary || 'Monitoring live telemetry trends for emerging error patterns.'}
              </p>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 }}>
                {((manualPrediction || dashboard?.prediction)?.predicted_errors || []).map((pred, idx) => (
                  <div
                    key={idx}
                    style={{
                      background: 'var(--bg-secondary)',
                      border: '1px solid var(--border)',
                      borderRadius: 10,
                      padding: 14,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6, gap: 8 }}>
                      <strong style={{ fontSize: 13.5 }}>{pred.error_name}</strong>
                      <span className={`badge ${pred.probability_percent >= 65 ? 'badge-CRITICAL' : pred.probability_percent >= 35 ? 'badge-MEDIUM' : 'badge-RESOLVED'}`}>
                        {pred.probability_percent}%
                      </span>
                    </div>
                    <div style={{ fontSize: 12, color: '#fbbf24', fontFamily: 'var(--font-mono)', marginBottom: 6 }}>
                      ETA: {pred.time_to_impact}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>
                      Signals: {(pred.early_warning_signals || []).join(' · ')}
                    </div>
                    <div style={{ fontSize: 11.5, color: '#34d399', fontFamily: 'var(--font-mono)' }}>
                      Preventive: {pred.preventive_action}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            {/* Recent Incidents Table */}
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <History size={17} color="#60a5fa" />
                  Incident History & Autonomous Response
                </div>
                <button className="btn" onClick={() => setActiveTab('incidents')}>
                  View All Incidents ({incidents.length})
                </button>
              </div>
              <IncidentTable
                incidents={incidents.slice(0, 8)}
                onSelect={setSelectedIncident}
                onApprove={setApprovalIncident}
              />
            </section>
          </>
        )}

        {/* INCIDENTS TAB */}
        {activeTab === 'incidents' && (
          <section className="panel">
            <div className="panel-header">
              <div className="panel-title">
                <AlertOctagon size={18} color="#f87171" />
                Incident Management & AI Investigation
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {['ALL', 'AWAITING_APPROVAL', 'VERIFICATION_FAILED', 'RESOLVED', 'REJECTED'].map((st) => (
                  <button
                    key={st}
                    className={`btn ${incidentFilter === st ? 'btn-primary' : ''}`}
                    style={{ padding: '5px 10px', fontSize: 12 }}
                    onClick={() => setIncidentFilter(st)}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>
            <IncidentTable
              incidents={filteredIncidents}
              onSelect={setSelectedIncident}
              onApprove={setApprovalIncident}
            />
          </section>
        )}

        {/* RECOVERY TAB */}
        {activeTab === 'recovery' && (
          <>
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <ShieldCheck size={18} color="#34d399" />
                  Predefined Safe Recovery Actions Catalog
                </div>
                <span className="badge badge-RESOLVED">ALLOW-LISTED ONLY</span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(290px, 1fr))', gap: 12 }}>
                {recoveryCatalog.map((act) => (
                  <div
                    key={act.action_name}
                    style={{
                      background: 'var(--bg-secondary)',
                      border: '1px solid var(--border)',
                      borderRadius: 10,
                      padding: 14,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                      <strong style={{ fontSize: 13.5 }}>{act.label}</strong>
                      <span className="badge badge-info">{act.risk_level} RISK</span>
                    </div>
                    <p style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginBottom: 8 }}>
                      {act.description}
                    </p>
                    <div style={{ fontFamily: 'var(--font-mono)', fontSize: 11.5, color: '#60a5fa' }}>
                      POST {act.endpoint}
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <Database size={17} color="#34d399" />
                  Pre-Crash & Crash Recovery Backups ({(dashboard?.crash_backups || []).length})
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Backup ID</th>
                      <th>FaultLab Ref</th>
                      <th>Incident</th>
                      <th>Trigger Reason</th>
                      <th>Created</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(dashboard?.crash_backups || []).length === 0 ? (
                      <tr>
                        <td colSpan={7} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                          Backups are captured automatically whenever a crash or critical fault occurs.
                        </td>
                      </tr>
                    ) : (
                      (dashboard?.crash_backups || []).map((b) => (
                        <tr key={b.id}>
                          <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: '#34d399' }}>{b.backup_id}</td>
                          <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{b.faultlab_backup_id || '--'}</td>
                          <td style={{ fontFamily: 'var(--font-mono)', color: '#60a5fa' }}>{b.incident_id || '--'}</td>
                          <td>{b.trigger_reason}</td>
                          <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>
                            {new Date(b.created_at).toLocaleTimeString()}
                          </td>
                          <td>
                            <span className={`badge ${b.restored_at ? 'badge-RESOLVED' : 'badge-info'}`}>
                              {b.restored_at ? 'RESTORED' : 'READY'}
                            </span>
                          </td>
                          <td>
                            <button
                              className="btn btn-emerald"
                              style={{ padding: '5px 10px', fontSize: 12 }}
                              onClick={() => restoreCrashBackup(b.faultlab_backup_id || b.backup_id)}
                            >
                              Restore Now
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <History size={17} color="#60a5fa" />
                  Recovery Execution & Verification Audit Log
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Incident</th>
                      <th>Action</th>
                      <th>Endpoint</th>
                      <th>Execution</th>
                      <th>Verification</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recoveryHistory.length === 0 ? (
                      <tr>
                        <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>
                          No recovery actions executed yet.
                        </td>
                      </tr>
                    ) : (
                      recoveryHistory.map((r) => (
                        <tr key={r.id}>
                          <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>
                            {new Date(r.executed_at).toLocaleString()}
                          </td>
                          <td style={{ fontFamily: 'var(--font-mono)', color: '#60a5fa' }}>{r.incident_id}</td>
                          <td>{r.action_label}</td>
                          <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>{r.endpoint_called}</td>
                          <td>
                            <span className="badge badge-info">{r.execution_status}</span>
                          </td>
                          <td>
                            <span className={`badge badge-${r.verified_status}`}>{r.verified_status}</span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {/* TELEMETRY & LOGS TAB */}
        {activeTab === 'telemetry' && (
          <>
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <Radar size={17} color="#22d3ee" />
                  Statistical Anomaly Detection Radar (Rolling Z-Score)
                </div>
              </div>
              <div className="metric-pair-grid">
                <div className="metric-chip">
                  <div className="metric-chip-label">CPU Z-Score</div>
                  <div className="metric-chip-val">{zScores.cpu ?? 0}</div>
                </div>
                <div className="metric-chip">
                  <div className="metric-chip-label">RAM Z-Score</div>
                  <div className="metric-chip-val">{zScores.ram ?? 0}</div>
                </div>
                <div className="metric-chip">
                  <div className="metric-chip-label">Latency Z-Score</div>
                  <div className="metric-chip-val">{zScores.latency ?? 0}</div>
                </div>
                <div className="metric-chip">
                  <div className="metric-chip-label">Active Faults on Target</div>
                  <div className="metric-chip-val">{m.active_fault_list?.length ?? 0}</div>
                </div>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <Terminal size={17} color="#60a5fa" />
                  Collected FaultLab Logs ({logs.length})
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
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
                </div>
              </div>

              <div className="log-list">
                {logs.length === 0 ? (
                  <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-muted)' }}>
                    No logs received from FaultLab.
                  </div>
                ) : (
                  logs.map((l) => (
                    <div key={l.id} className="log-row">
                      <span style={{ color: 'var(--text-muted)' }}>
                        {new Date(l.timestamp).toLocaleTimeString()}
                      </span>
                      <span className={`log-level lvl-${l.level}`}>{l.level}</span>
                      <span style={{ color: '#93c5fd' }}>{l.source}</span>
                      <span>{l.message}</span>
                    </div>
                  ))
                )}
              </div>
            </section>
          </>
        )}

        {/* SETTINGS TAB */}
        {activeTab === 'settings' && settings && (
          <>
            <section className="panel" style={{ maxWidth: 720, marginBottom: 20 }}>
              <div className="panel-header">
                <div className="panel-title">
                  <Settings size={17} color="#60a5fa" />
                  Anomaly Detection Thresholds & Polling Configuration
                </div>
              </div>
              <form onSubmit={saveSettings} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
              {[
                { key: 'cpu_threshold', label: 'CPU Threshold (%)' },
                { key: 'ram_threshold', label: 'RAM Threshold (%)' },
                { key: 'latency_threshold_ms', label: 'API Latency SLA (ms)' },
                { key: 'success_rate_threshold', label: 'Min Success Rate (%)' },
                { key: 'error_rate_threshold', label: 'Max Errors / Minute' },
                { key: 'zscore_threshold', label: 'Statistical Z-Score Threshold' },
                { key: 'poll_interval_sec', label: 'Monitoring Poll Interval (s)' },
              ].map((field) => (
                <div key={field.key} className="input-group">
                  <label>{field.label}</label>
                  <input
                    type="number"
                    step="0.5"
                    className="input-control"
                    value={settings[field.key] ?? ''}
                    onChange={(e) => setSettings({ ...settings, [field.key]: parseFloat(e.target.value) })}
                  />
                </div>
              ))}
                <div className="input-group" style={{ gridColumn: '1 / -1' }}>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={(settings.auto_remediate_mild ?? 1) >= 0.5}
                      onChange={(e) => setSettings({ ...settings, auto_remediate_mild: e.target.checked ? 1 : 0 })}
                    />
                    <span>
                      Auto-Remediate Mild Attacks (LOW / MEDIUM severity) automatically without manual approval
                    </span>
                  </label>
                </div>
                <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
                  <button type="submit" className="btn btn-primary">
                    Save Thresholds
                  </button>
                </div>
              </form>
            </section>

            <section className="panel" style={{ maxWidth: 720 }}>
              <div className="panel-header">
                <div className="panel-title">
                  <Brain size={17} color="#a78bfa" />
                  Universal AI Provider, API Key & Model (Unrestricted)
                </div>
                <span className={`badge ${aiConfig.detectedProvider !== 'none' ? 'badge-RESOLVED' : 'badge-info'}`}>
                  {aiConfig.detectedProvider !== 'none'
                    ? `ACTIVE: ${aiConfig.detectedProvider.toUpperCase()}`
                    : 'FALLBACK MODE'}
                </span>
              </div>
              <p style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginBottom: 14 }}>
                Insert any API key and any model name (Gemini, OpenAI, Anthropic Claude, OpenRouter, Groq, DeepSeek,
                xAI, Mistral, Ollama, or any custom OpenAI-compatible Base URL). Auto-detect works automatically from
                your key or model.
              </p>
              <form onSubmit={saveAIConfig} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
                <div className="input-group">
                  <label>Provider / Mode</label>
                  <select
                    className="input-control"
                    value={aiConfig.provider}
                    onChange={(e) => {
                      const p = e.target.value
                      const presetDefaults = {
                        auto: { model: aiConfig.model, baseUrl: aiConfig.baseUrl },
                        gemini: { model: 'gemini-2.5-flash', baseUrl: '' },
                        openai: { model: 'gpt-4o-mini', baseUrl: 'https://api.openai.com/v1' },
                        anthropic: { model: 'claude-3-5-sonnet-latest', baseUrl: 'https://api.anthropic.com' },
                        openrouter: { model: 'openai/gpt-4o-mini', baseUrl: 'https://openrouter.ai/api/v1' },
                        groq: { model: 'llama-3.3-70b-versatile', baseUrl: 'https://api.groq.com/openai/v1' },
                        deepseek: { model: 'deepseek-chat', baseUrl: 'https://api.deepseek.com/v1' },
                        xai: { model: 'grok-2-latest', baseUrl: 'https://api.x.ai/v1' },
                        mistral: { model: 'mistral-small-latest', baseUrl: 'https://api.mistral.ai/v1' },
                        ollama: { model: 'llama3.2', baseUrl: 'http://localhost:11434/v1' },
                        custom: { model: aiConfig.model || 'custom-model', baseUrl: aiConfig.baseUrl || '' },
                        none: { model: '', baseUrl: '' },
                      }
                      const next = presetDefaults[p] || { model: '', baseUrl: '' }
                      setAiConfig((current) => ({
                        ...current,
                        provider: p,
                        model: next.model,
                        baseUrl: next.baseUrl,
                      }))
                    }}
                  >
                    <option value="auto">Auto-Detect (Any Key / Model)</option>
                    <option value="gemini">Google Gemini</option>
                    <option value="openai">OpenAI</option>
                    <option value="anthropic">Anthropic Claude</option>
                    <option value="openrouter">OpenRouter (Any Model)</option>
                    <option value="groq">Groq</option>
                    <option value="deepseek">DeepSeek</option>
                    <option value="xai">xAI Grok</option>
                    <option value="mistral">Mistral AI</option>
                    <option value="ollama">Ollama (Local OpenAI-Compat)</option>
                    <option value="custom">Custom OpenAI-Compatible Endpoint</option>
                    <option value="none">Deterministic Fallback (No API Key)</option>
                  </select>
                </div>

                <div className="input-group">
                  <label>Model Name (Any Model ID)</label>
                  <input
                    type="text"
                    className="input-control"
                    value={aiConfig.model}
                    disabled={aiConfig.provider === 'none'}
                    placeholder="e.g. gemini-2.5-flash, gpt-4o, claude-3-7-sonnet-latest, llama-3.3-70b..."
                    onChange={(e) => setAiConfig((current) => ({ ...current, model: e.target.value }))}
                  />
                </div>

                <div className="input-group" style={{ gridColumn: '1 / -1' }}>
                  <label>API Base URL (Optional — auto-resolved if blank)</label>
                  <input
                    type="text"
                    className="input-control"
                    value={aiConfig.baseUrl}
                    disabled={aiConfig.provider === 'none'}
                    placeholder="Leave blank for auto-detect, or enter e.g. https://openrouter.ai/api/v1"
                    onChange={(e) => setAiConfig((current) => ({ ...current, baseUrl: e.target.value }))}
                  />
                </div>

                <div className="input-group" style={{ gridColumn: '1 / -1' }}>
                  <label>API Key {aiConfig.keyConfigured ? `(saved: ${aiConfig.keyMasked})` : '(Optional for local Ollama)'}</label>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <input
                      type={showAIKey ? 'text' : 'password'}
                      className="input-control"
                      style={{ flex: 1 }}
                      value={aiConfig.apiKey}
                      disabled={aiConfig.provider === 'none'}
                      placeholder={aiConfig.keyConfigured ? 'Enter a new key to replace saved key' : 'Paste ANY API key (AIza..., sk-..., sk-ant-..., sk-or-..., gsk_...)'}
                      autoComplete="off"
                      onChange={(e) => setAiConfig((current) => ({ ...current, apiKey: e.target.value }))}
                    />
                    <button
                      type="button"
                      className="btn"
                      disabled={aiConfig.provider === 'none'}
                      onClick={() => setShowAIKey((current) => !current)}
                    >
                      {showAIKey ? 'Hide' : 'Show'}
                    </button>
                  </div>
                </div>

                {aiTestResult && (
                  <div
                    style={{
                      gridColumn: '1 / -1',
                      padding: '10px 12px',
                      borderRadius: 8,
                      fontSize: 12.5,
                      background: aiTestResult.ok ? 'rgba(16, 185, 129, 0.12)' : 'rgba(239, 68, 68, 0.12)',
                      border: `1px solid ${aiTestResult.ok ? 'rgba(16, 185, 129, 0.4)' : 'rgba(239, 68, 68, 0.4)'}`,
                      color: aiTestResult.ok ? '#6ee7b7' : '#fca5a5',
                    }}
                  >
                    {aiTestResult.message}
                  </div>
                )}

                <div style={{ gridColumn: '1 / -1', display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      type="button"
                      className="btn btn-purple"
                      disabled={testingAI || aiConfig.provider === 'none'}
                      onClick={testAIConnection}
                    >
                      {testingAI ? 'Testing...' : 'Test Connection'}
                    </button>
                    {aiConfig.keyConfigured && (
                      <button
                        type="button"
                        className="btn btn-danger"
                        disabled={savingAIConfig}
                        onClick={clearAIKey}
                      >
                        Clear Key
                      </button>
                    )}
                  </div>
                  <button type="submit" className="btn btn-primary" disabled={savingAIConfig}>
                    {savingAIConfig ? 'Saving...' : 'Save AI Configuration'}
                  </button>
                </div>
              </form>
            </section>
          </>
        )}

        {/* Modals */}
        {selectedIncident && (
          <IncidentDetailModal
            incident={selectedIncident}
            onClose={() => setSelectedIncident(null)}
            onOpenApproval={(inc) => setApprovalIncident(inc)}
            onRerunAI={handleRerunAI}
            rerunningAI={rerunningAI}
          />
        )}

        {approvalIncident && (
          <RecoveryApprovalModal
            incident={approvalIncident}
            recoveryCatalog={recoveryCatalog}
            onClose={() => setApprovalIncident(null)}
            onApprove={handleApproveRecovery}
            onReject={handleRejectRecovery}
            busy={recoveryBusy}
          />
        )}

        {/* Toast Stack */}
        <div className="toast-stack">
          {toasts.map((t) => (
            <div key={t.id} className={`toast toast-${t.tone}`}>
              {t.message}
            </div>
          ))}
        </div>
      </main>
    </div>
  )
}

function IncidentTable({ incidents, onSelect, onApprove }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Incident ID</th>
            <th>Detected</th>
            <th>Incident</th>
            <th>Severity</th>
            <th>Status</th>
            <th>Recommended Action</th>
            <th>Verification</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {incidents.length === 0 ? (
            <tr>
              <td colSpan={8} style={{ textAlign: 'center', padding: 24, color: 'var(--text-muted)' }}>
                No incidents recorded yet. Trigger a fault in FaultLab to observe autonomous detection.
              </td>
            </tr>
          ) : (
            incidents.map((inc) => {
              const needsAction = ['AWAITING_APPROVAL', 'VERIFICATION_FAILED', 'DETECTED', 'INVESTIGATING'].includes(
                inc.status
              )
              return (
                <tr key={inc.id}>
                  <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 700, color: '#60a5fa' }}>{inc.id}</td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12, color: 'var(--text-secondary)' }}>
                    {new Date(inc.detected_at).toLocaleTimeString()}
                  </td>
                  <td>
                    <div style={{ fontWeight: 600 }}>{inc.title}</div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{inc.anomaly_type}</div>
                  </td>
                  <td>
                    <span className={`badge badge-${inc.severity}`}>{inc.severity}</span>
                  </td>
                  <td>
                    <span className={`badge badge-${inc.status}`}>{inc.status}</span>
                  </td>
                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: 12 }}>
                    {inc.recommended_action || 'Analyzing...'}
                  </td>
                  <td>
                    {inc.verification_result ? (
                      <span className={`badge badge-${inc.verification_result.status}`}>
                        {inc.verification_result.status}
                      </span>
                    ) : (
                      <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>Pending</span>
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button
                        className="btn"
                        style={{ padding: '5px 10px', fontSize: 12 }}
                        onClick={() => onSelect(inc)}
                      >
                        <Eye size={13} />
                        Inspect
                      </button>
                      {needsAction && (
                        <button
                          className="btn btn-emerald"
                          style={{ padding: '5px 10px', fontSize: 12 }}
                          onClick={() => onApprove(inc)}
                        >
                          <ShieldCheck size={13} />
                          Approve
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })
          )}
        </tbody>
      </table>
    </div>
  )
}
