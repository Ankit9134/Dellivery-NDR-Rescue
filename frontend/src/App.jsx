import axios from 'axios'
import { useState, useEffect, useRef, useCallback } from 'react'
import {
  Truck, TrendingUp, RefreshCw, Inbox, CheckCircle, Clock,
  User, BellOff, Timer, Layers, Search, Package, Building2,
  MapPin, Banknote, AlertCircle, PhoneMissed, XCircle, UserX,
  MessageCircle, Bot, Send, Lock, Check, MessageSquare, Menu, X
} from 'lucide-react'
import './App.css'

const STATUS_ICON = { open: Clock, resolved: CheckCircle, handed: User, opted_out: BellOff }
const REASON_ICON = {
  CUSTOMER_NOT_REACHABLE: PhoneMissed,
  ADDRESS_ISSUE: MapPin,
  COD_NOT_READY: Banknote,
  CUSTOMER_REFUSED: XCircle,
  CUSTOMER_NOT_AVAILABLE: UserX,
}

function timeAgo(iso) {
  if (!iso) return ''
  const diff = (Date.now() - new Date(iso)) / 1000
  if (diff < 60) return `${Math.floor(diff)}s ago`
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  return `${Math.floor(diff / 3600)}h ago`
}
function fmtTime(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
}

// ── Pill ──────────────────────────────────────────────────────────────────────
function Pill({ status }) {
  const Icon = STATUS_ICON[status] || Clock
  const cls = { open: 'pill-open', resolved: 'pill-resolved', handed: 'pill-handed', opted_out: 'pill-opted' }
  return (
    <span className={`pill ${cls[status] || ''}`}>
      <Icon size={10} /> {status}
    </span>
  )
}

// ── Tag ───────────────────────────────────────────────────────────────────────
function Tag({ icon: Icon, children }) {
  return <span className="tag">{Icon && <Icon size={10} />}{children}</span>
}

// ── Metrics ───────────────────────────────────────────────────────────────────
function MetricCard({ val, label, icon: Icon, color }) {
  return (
    <div className={`metric ${color || ''}`}>
      <div className="val">{val ?? '—'}</div>
      <div className="lbl"><Icon size={10} />{label}</div>
    </div>
  )
}

// ── Conv list item ────────────────────────────────────────────────────────────
function ConvItem({ conv, active, onClick }) {
  const ReasonIcon = REASON_ICON[conv.reason_code] || AlertCircle
  return (
    <div className={`conv-item ${active ? 'active' : ''}`} onClick={onClick}>
      <div className="row1">
        <span className="awb"><Package size={12} />{conv.awb}</span>
        <span className="time">{timeAgo(conv.started_at)}</span>
      </div>
      <div className="row2">
        <Pill status={conv.status} />
        <Tag icon={ReasonIcon}>{(conv.reason_code || '').replace(/_/g, ' ')}</Tag>
        {conv.action_taken && <Tag icon={Check}>{conv.action_taken}</Tag>}
      </div>
      <div className="row3">
        <Building2 size={10} />{conv.brand}
        <MapPin size={10} style={{ marginLeft: 4 }} />{conv.city}
        <MessageCircle size={10} style={{ marginLeft: 4 }} />{conv.message_count}
      </div>
    </div>
  )
}

// ── Message bubble ────────────────────────────────────────────────────────────
function Message({ msg }) {
  const isAgent = msg.role === 'assistant'
  return (
    <div className={`msg ${isAgent ? 'agent' : 'user'}`}>
      <div className="role-label">
        {isAgent ? <Bot size={11} /> : <User size={11} />}
        {isAgent ? 'Agent' : 'Customer'}
      </div>
      <div className="bubble">{msg.text}</div>
    </div>
  )
}

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || '' })

// ── Main App ──────────────────────────────────────────────────────────────────
export default function App() {
  const [metrics, setMetrics] = useState({})
  const [convs, setConvs] = useState([])
  const [filter, setFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [activeId, setActiveId] = useState(null)
  const [activeConv, setActiveConv] = useState(null)
  const [inputText, setInputText] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const msgAreaRef = useRef(null)

  const loadMetrics = useCallback(async () => {
    try {
      const { data } = await api.get('/api/metrics')
      setMetrics(data)
    } catch (e) { console.error(e) }
  }, [])

  const loadConvs = useCallback(async () => {
    try {
      const { data } = await api.get('/api/conversations', { params: { status: filter, limit: 10000 } })
      setConvs(data)
    } catch (e) { console.error(e) }
  }, [filter])

  const openConv = useCallback(async (id) => {
    setActiveId(id)
    setSidebarOpen(false)
    try {
      const { data } = await api.get(`/api/conversations/${id}`)
      setActiveConv(data)
    } catch (e) { console.error(e) }
  }, [])

  const sendMsg = async () => {
    const text = inputText.trim()
    if (!text || !activeId) return
    setInputText('')
    try {
      await api.post(`/api/conversations/${activeId}/takeover`, { text })
      await openConv(activeId)
      await loadMetrics()
    } catch (e) { console.error(e) }
  }

  // scroll to bottom on new messages
  useEffect(() => {
    if (msgAreaRef.current) msgAreaRef.current.scrollTop = msgAreaRef.current.scrollHeight
  }, [activeConv?.messages?.length])

  // initial load + auto-refresh
  useEffect(() => {
    loadMetrics(); loadConvs()
    const t = setInterval(() => { loadMetrics(); loadConvs() }, 15000)
    return () => clearInterval(t)
  }, [loadMetrics, loadConvs])

  // reload active conv on list refresh
  useEffect(() => {
    if (activeId) openConv(activeId)
  }, [convs.length]) // eslint-disable-line

  const filtered = convs.filter(c => {
    if (!search) return true
    const q = search.toLowerCase()
    return [c.awb, c.brand, c.city, c.reason_code].some(v => v?.toLowerCase().includes(q))
  })

  const ndr = activeConv?.ndr || {}
  const addr = ndr.address || {}
  const isOpen = activeConv?.status === 'open'

  return (
    <>
      {/* Header */}
      <header>
        <button className="menu-btn" onClick={() => setSidebarOpen(o => !o)}>
          {sidebarOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
        <div className="logo">
          <Truck size={20} color="#00d4aa" />
          <h1>Dellivery NDR Rescue</h1>
        </div>
        <span className="badge">OPS CONSOLE</span>
        <div className="header-right">
          <div className="rescue-rate">
            <TrendingUp size={14} />
            <span>Rescue {metrics.rescue_rate_pct ?? '—'}%</span>
          </div>
          <button className="icon-btn" onClick={() => { loadMetrics(); loadConvs() }}>
            <RefreshCw size={13} /> Refresh
          </button>
        </div>
      </header>

      <div className="layout">
        {/* Sidebar */}
        <div className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
          {/* Metrics */}
          <div className="metrics">
            <MetricCard val={metrics.total}                icon={Inbox}        label="Total"     />
            <MetricCard val={metrics.resolved}             icon={CheckCircle}  label="Resolved"  color="green" />
            <MetricCard val={metrics.open}                 icon={Clock}        label="Open"      color="amber" />
            <MetricCard val={metrics.handed_to_ops}        icon={User}         label="Handed"    color="blue"  />
            <MetricCard val={metrics.opted_out}            icon={BellOff}      label="Opted Out" />
            <MetricCard val={metrics.median_resolve_minutes} icon={Timer}      label="Med. Min"  />
          </div>

          {/* Filters */}
          <div className="filters">
            {[
              { key: 'all',       icon: Layers,       label: 'All'       },
              { key: 'open',      icon: Clock,        label: 'Open'      },
              { key: 'resolved',  icon: CheckCircle,  label: 'Resolved'  },
              { key: 'handed',    icon: User,         label: 'Handed'    },
              { key: 'opted_out', icon: BellOff,      label: 'Opted Out' },
            ].map(({ key, icon: Icon, label }) => (
              <button
                key={key}
                className={`filter-btn ${filter === key ? 'active' : ''}`}
                onClick={() => setFilter(key)}
              >
                <Icon size={11} /> {label}
              </button>
            ))}
          </div>

          {/* Search */}
          <div className="search-wrap">
            <Search size={14} className="search-icon" />
            <input
              type="text"
              placeholder="Search AWB, brand, city…"
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
          </div>

          {/* List */}
          <div className="conv-list">
            {filtered.length === 0
              ? <div className="empty-list">No conversations found</div>
              : filtered.map(c => (
                  <ConvItem
                    key={c.conversation_id}
                    conv={c}
                    active={c.conversation_id === activeId}
                    onClick={() => openConv(c.conversation_id)}
                  />
                ))
            }
          </div>
        </div>

        {/* Main panel */}
        <div className="main">
          {!activeConv ? (
            <div className="empty-state">
              <MessageSquare size={48} color="#d1d5db" />
              <span>Select a conversation to view</span>
            </div>
          ) : (
            <>
              {/* Conv header */}
              <div className="conv-header">
                <div>
                  <div className="title">
                    <Package size={16} color="#6b7280" />
                    {ndr.awb || activeConv.conversation_id}
                    <Pill status={activeConv.status} />
                    {activeConv.action_taken && <Tag icon={CheckCircle}>{activeConv.action_taken}</Tag>}
                  </div>
                  <div className="meta">
                    <span><Building2 size={11} />{ndr.brand || '—'}</span>
                    <span><AlertCircle size={11} />{(ndr.reason_code || '').replace(/_/g, ' ')}</span>
                    <span><MapPin size={11} />{addr.city || '—'}</span>
                    <span><Banknote size={11} />{ndr.payment_mode || '—'}{ndr.cod_amount ? ` ₹${ndr.cod_amount}` : ''}</span>
                    <span><Clock size={11} />{fmtTime(activeConv.started_at)}</span>
                  </div>
                </div>
              </div>

              {/* Messages */}
              <div className="messages" ref={msgAreaRef}>
                {(activeConv.messages || []).map((m, i) => <Message key={i} msg={m} />)}
              </div>

              {/* Input / closed bar */}
              {isOpen ? (
                <div className="input-area">
                  <input
                    value={inputText}
                    onChange={e => setInputText(e.target.value)}
                    onKeyDown={e => e.key === 'Enter' && sendMsg()}
                    placeholder="Reply as ops / simulate customer message…"
                  />
                  <button className="send-btn" onClick={sendMsg}>
                    <Send size={14} /> Send
                  </button>
                </div>
              ) : (
                <div className="closed-bar">
                  <Lock size={14} />
                  Conversation closed — {activeConv.action_taken || activeConv.status}
                  {activeConv.resolved_at ? ` · ${fmtTime(activeConv.resolved_at)}` : ''}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </>
  )
}
