import { useQuery } from '@tanstack/react-query'
import { Ship, Package, ClipboardCheck, Truck, TrendingUp, TrendingDown, ArrowUpRight, Clock, CheckCircle, AlertCircle, XCircle, AlertTriangle } from 'lucide-react'
import { AreaChart, Area, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'

// ─── Tokens ───────────────────────────────────────────────────────────────────
const T = {
  card:    { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10, boxShadow: '0 1px 3px rgba(0,0,0,0.06)' },
  label:   { fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.07em' },
  h2:      { fontSize: 14, fontWeight: 600, color: '#0F172A' },
  body:    { fontSize: 13, color: '#475569' },
  muted:   { fontSize: 12, color: '#94A3B8' },
}

// ─── Status badge ─────────────────────────────────────────────────────────────
const BADGE = {
  EXPECTED:     { bg: '#EFF6FF', color: '#1D4ED8', label: 'Expected' },
  AT_ANCHORAGE: { bg: '#FEF3C7', color: '#92400E', label: 'At Anchorage' },
  BERTHED:      { bg: '#ECFDF5', color: '#065F46', label: 'Berthed' },
  DEPARTED:     { bg: '#F8FAFC', color: '#475569', label: 'Departed' },
  CLEARED:      { bg: '#ECFDF5', color: '#065F46', label: 'Cleared' },
  PENDING:      { bg: '#F8FAFC', color: '#475569', label: 'Pending' },
  HELD:         { bg: '#FFF1F2', color: '#9F1239', label: 'Held' },
  INSPECTION:   { bg: '#FEF3C7', color: '#92400E', label: 'Inspection' },
}

function Badge({ status }) {
  const b = BADGE[status] ?? { bg: '#F1F5F9', color: '#64748B', label: status }
  return (
    <span style={{ background: b.bg, color: b.color, fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 20, whiteSpace: 'nowrap' }}>
      {b.label}
    </span>
  )
}

// ─── Data ─────────────────────────────────────────────────────────────────────
const STATS = { vessels: 7, containers: 2841, pending: 63, gate: 412 }

const VESSELS = [
  { id: 'V001', name: 'MSC FATIMA',       imo: '9876543', eta: '2026-05-29T08:00:00+03:00', berth: 'B-12', agent: 'Al-Zamil Shipping',  status: 'EXPECTED' },
  { id: 'V002', name: 'MAERSK JEDDAH',    imo: '9654321', eta: '2026-05-29T11:30:00+03:00', berth: 'B-07', agent: 'Bahri Agency',        status: 'AT_ANCHORAGE' },
  { id: 'V003', name: 'EVER STRENGTH',    imo: '9321456', eta: '2026-05-29T06:00:00+03:00', berth: 'B-03', agent: 'Red Sea Gateway',     status: 'BERTHED' },
  { id: 'V004', name: 'CMA CGM GULF',     imo: '9112233', eta: '2026-05-28T22:00:00+03:00', berth: 'B-01', agent: 'SISCO Agency',        status: 'DEPARTED' },
  { id: 'V005', name: 'HAPAG EXPRESS',    imo: '9445566', eta: '2026-05-29T15:00:00+03:00', berth: 'B-09', agent: 'Al-Zamil Shipping',   status: 'EXPECTED' },
  { id: 'V006', name: 'ONE MAGNIFICENCE', imo: '9778899', eta: '2026-05-29T18:30:00+03:00', berth: 'B-15', agent: 'Sea Bridge Agency',   status: 'EXPECTED' },
]

const MANIFESTS = [
  { id: 'M-2026-4821', vessel: 'EVER STRENGTH',    teu: 312, status: 'CLEARED' },
  { id: 'M-2026-4820', vessel: 'CMA CGM GULF',     teu: 189, status: 'PENDING' },
  { id: 'M-2026-4819', vessel: 'MSC FATIMA',        teu: 427, status: 'INSPECTION' },
  { id: 'M-2026-4818', vessel: 'MAERSK JEDDAH',    teu: 256, status: 'HELD' },
  { id: 'M-2026-4817', vessel: 'HAPAG EXPRESS',    teu: 198, status: 'CLEARED' },
  { id: 'M-2026-4816', vessel: 'EVER STRENGTH',    teu:  88, status: 'PENDING' },
  { id: 'M-2026-4815', vessel: 'ONE MAGNIFICENCE', teu: 534, status: 'CLEARED' },
]

const THROUGHPUT = [
  {h:'00',v:18},{h:'02',v:9},{h:'04',v:6},{h:'06',v:21},
  {h:'08',v:48},{h:'10',v:67},{h:'12',v:52},{h:'14',v:71},
  {h:'16',v:63},{h:'18',v:44},{h:'20',v:29},{h:'22',v:14},
]
const CONTAINER_7D = [
  {d:'Mon',in:320,out:290},{d:'Tue',in:380,out:340},{d:'Wed',in:290,out:310},
  {d:'Thu',in:420,out:380},{d:'Fri',in:350,out:360},{d:'Sat',in:480,out:420},{d:'Sun',in:412,out:395},
]

const ACTIVITY = [
  { Icon: CheckCircle, color: '#10B981', time: '14:32', msg: 'M-2026-4821 customs cleared — EVER STRENGTH (312 TEU)' },
  { Icon: AlertCircle, color: '#F59E0B', time: '14:18', msg: 'MAERSK JEDDAH arrived at anchorage — ETA berth 16:00 AST' },
  { Icon: XCircle,     color: '#EF4444', time: '13:55', msg: 'M-2026-4818 HELD — ZATCA inspection required' },
  { Icon: Ship,        color: '#3B82F6', time: '13:41', msg: 'CMA CGM GULF departed berth B-01' },
  { Icon: CheckCircle, color: '#10B981', time: '13:22', msg: 'Gate milestone: 400 trucks processed today' },
  { Icon: AlertTriangle,color:'#F59E0B',time: '12:50', msg: 'Pending customs clearance exceeded 50 threshold — 63 queued' },
]

const ETA_FMT = new Intl.DateTimeFormat('en-SA', { timeZone: 'Asia/Riyadh', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
const fmtEta = iso => ETA_FMT.format(new Date(iso))

// ─── KPI card ─────────────────────────────────────────────────────────────────
function KpiCard({ label, value, icon: Icon, iconColor, iconBg, trend, trendLabel, alert }) {
  const up = trend >= 0
  return (
    <div style={{ ...T.card, padding: '20px' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between' }}>
        <div>
          <p style={T.label}>{label}</p>
          <p style={{ fontSize: 32, fontWeight: 800, color: alert ? '#DC2626' : '#0F172A', marginTop: 6, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
            {value?.toLocaleString() ?? '—'}
          </p>
          {trend !== undefined && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginTop: 8 }}>
              {up ? <TrendingUp style={{ width: 12, height: 12, color: '#10B981' }} /> : <TrendingDown style={{ width: 12, height: 12, color: '#EF4444' }} />}
              <span style={{ fontSize: 11, fontWeight: 600, color: up ? '#10B981' : '#EF4444' }}>{Math.abs(trend)}%</span>
              <span style={{ fontSize: 11, color: '#94A3B8' }}>{trendLabel}</span>
            </div>
          )}
        </div>
        <div style={{ width: 40, height: 40, background: iconBg, borderRadius: 10, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <Icon style={{ width: 18, height: 18, color: iconColor }} />
        </div>
      </div>
    </div>
  )
}

// ─── Custom tooltip ───────────────────────────────────────────────────────────
const Tip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{ background: '#1E293B', border: '1px solid #334155', borderRadius: 6, padding: '8px 12px', fontSize: 12 }}>
      <p style={{ color: '#94A3B8', marginBottom: 4 }}>{label}</p>
      {payload.map(p => <p key={p.dataKey} style={{ color: '#F0F6FF', fontWeight: 600 }}>{p.name ?? p.dataKey}: {p.value}</p>)}
    </div>
  )
}

// ─── Dashboard ────────────────────────────────────────────────────────────────
export default function Dashboard() {
  useQuery({ queryKey: ['_ping'], queryFn: async () => null, initialData: null })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>

      {/* Page header */}
      <div>
        <h1 style={{ fontSize: 22, fontWeight: 700, color: '#0F172A', letterSpacing: '-0.025em' }}>Operations Dashboard</h1>
        <p style={{ fontSize: 13, color: '#64748B', marginTop: 4 }}>King Abdulaziz Port, Dammam · Live · Auto-refresh every 60 s</p>
      </div>

      {/* KPI row */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 16 }}>
        <KpiCard label="Vessels Expected Today" value={STATS.vessels}    icon={Ship}          iconColor="#3B82F6" iconBg="#EFF6FF" trend={0}    trendLabel="vs yesterday" />
        <KpiCard label="Containers at Port"     value={STATS.containers} icon={Package}       iconColor="#10B981" iconBg="#ECFDF5" trend={4.2}  trendLabel="vs yesterday" />
        <KpiCard label="Pending Customs"        value={STATS.pending}    icon={ClipboardCheck} iconColor="#F59E0B" iconBg="#FEF9C3" alert={true} />
        <KpiCard label="Gate Throughput Today"  value={STATS.gate}       icon={Truck}         iconColor="#8B5CF6" iconBg="#F5F3FF" trend={8.4}  trendLabel="vs yesterday" />
      </div>

      {/* Charts row */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div style={{ ...T.card, padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
            <div>
              <p style={T.h2}>Gate Throughput</p>
              <p style={T.muted}>Trucks per 2-hour window · Today</p>
            </div>
            <span style={{ fontSize: 28, fontWeight: 800, color: '#0F172A' }}>412</span>
          </div>
          <ResponsiveContainer width="100%" height={140}>
            <AreaChart data={THROUGHPUT} margin={{ top: 0, right: 0, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id="g1" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#3B82F6" stopOpacity={0.15}/>
                  <stop offset="95%" stopColor="#3B82F6" stopOpacity={0}/>
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis dataKey="h" tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} tickFormatter={h=>`${h}:00`} />
              <YAxis tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
              <Tooltip content={<Tip />} />
              <Area type="monotone" dataKey="v" name="Trucks" stroke="#3B82F6" strokeWidth={2} fill="url(#g1)" dot={false} activeDot={{ r: 4, fill: '#3B82F6', stroke: '#fff', strokeWidth: 2 }} />
            </AreaChart>
          </ResponsiveContainer>
        </div>

        <div style={{ ...T.card, padding: '20px' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 20 }}>
            <div>
              <p style={T.h2}>Container Movement</p>
              <p style={T.muted}>Port intake vs release · 7 days</p>
            </div>
            <div style={{ display: 'flex', gap: 16, fontSize: 11, fontWeight: 600 }}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: '#3B82F6', borderRadius: 2 }} />In</span>
              <span style={{ display: 'flex', alignItems: 'center', gap: 6 }}><span style={{ width: 8, height: 8, background: '#10B981', borderRadius: 2 }} />Out</span>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={140}>
            <BarChart data={CONTAINER_7D} margin={{ top: 0, right: 0, bottom: 0, left: -20 }} barGap={3}>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis dataKey="d" tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
              <YAxis tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
              <Tooltip content={<Tip />} />
              <Bar dataKey="in"  name="In"  fill="#3B82F6" radius={[3,3,0,0]} maxBarSize={16} />
              <Bar dataKey="out" name="Out" fill="#10B981" radius={[3,3,0,0]} maxBarSize={16} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      {/* Vessel table + right column */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 340px', gap: 16 }}>

        {/* Vessel table */}
        <div style={{ ...T.card, overflow: 'hidden' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '16px 20px', borderBottom: '1px solid #F1F5F9' }}>
            <div>
              <p style={T.h2}>Upcoming Vessels</p>
              <p style={T.muted}>Live AIS · auto-refresh 60 s</p>
            </div>
            <a href="/port" style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12, fontWeight: 600, color: '#3B82F6', textDecoration: 'none' }}>
              View all <ArrowUpRight style={{ width: 12, height: 12 }} />
            </a>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ background: '#FAFAFA' }}>
                  {['Vessel','IMO','ETA (AST)','Berth','Agent','Status'].map(h => (
                    <th key={h} style={{ padding: '10px 16px', textAlign: 'left', fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.06em', whiteSpace: 'nowrap', borderBottom: '1px solid #F1F5F9' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {VESSELS.map((v, i) => (
                  <tr key={v.id} style={{ borderBottom: i < VESSELS.length-1 ? '1px solid #F8FAFC' : 'none', cursor: 'pointer', transition: 'background 0.1s' }}
                    onMouseEnter={e => e.currentTarget.style.background='#FAFAFA'}
                    onMouseLeave={e => e.currentTarget.style.background='transparent'}
                  >
                    <td style={{ padding: '12px 16px', fontWeight: 600, color: '#0F172A', whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <div style={{ width: 6, height: 6, borderRadius: '50%', background: v.status==='BERTHED'?'#10B981':v.status==='AT_ANCHORAGE'?'#F59E0B':v.status==='DEPARTED'?'#94A3B8':'#3B82F6', flexShrink: 0 }} />
                        {v.name}
                      </div>
                    </td>
                    <td style={{ padding: '12px 16px', fontFamily: 'monospace', fontSize: 12, color: '#64748B' }}>{v.imo}</td>
                    <td style={{ padding: '12px 16px', color: '#374151', fontWeight: 500, whiteSpace: 'nowrap' }}>{fmtEta(v.eta)}</td>
                    <td style={{ padding: '12px 16px', fontFamily: 'monospace', fontWeight: 700, color: '#374151' }}>{v.berth}</td>
                    <td style={{ padding: '12px 16px', color: '#64748B', fontSize: 12, whiteSpace: 'nowrap' }}>{v.agent}</td>
                    <td style={{ padding: '12px 16px' }}><Badge status={v.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right: manifests + activity */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>

          {/* Manifests */}
          <div style={{ ...T.card, overflow: 'hidden' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '14px 16px', borderBottom: '1px solid #F1F5F9' }}>
              <p style={T.h2}>Recent Manifests</p>
              <a href="/port" style={{ fontSize: 11, fontWeight: 600, color: '#3B82F6', textDecoration: 'none' }}>View all →</a>
            </div>
            <div>
              {MANIFESTS.map((m, i) => (
                <div key={m.id} style={{ padding: '10px 16px', borderBottom: i < MANIFESTS.length-1 ? '1px solid #F8FAFC' : 'none', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer', transition: 'background 0.1s' }}
                  onMouseEnter={e => e.currentTarget.style.background='#FAFAFA'}
                  onMouseLeave={e => e.currentTarget.style.background='transparent'}
                >
                  <div>
                    <p style={{ fontSize: 12, fontFamily: 'monospace', fontWeight: 600, color: '#0F172A' }}>{m.id}</p>
                    <p style={{ fontSize: 11, color: '#94A3B8', marginTop: 2 }}>{m.vessel} · {m.teu.toLocaleString()} TEU</p>
                  </div>
                  <Badge status={m.status} />
                </div>
              ))}
            </div>
          </div>

          {/* Activity */}
          <div style={{ ...T.card, padding: '16px', flex: 1 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
              <p style={T.h2}>Activity Feed</p>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11, fontWeight: 600, color: '#10B981' }}>
                <div style={{ width: 6, height: 6, borderRadius: '50%', background: '#10B981' }} className="animate-pulse-slow" />
                Live
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
              {ACTIVITY.map(({ Icon, color, time, msg }, i) => (
                <div key={i} style={{ display: 'flex', gap: 10, alignItems: 'flex-start', padding: '8px 0', borderBottom: i < ACTIVITY.length-1 ? '1px solid #F8FAFC' : 'none' }}>
                  <Icon style={{ width: 13, height: 13, color, flexShrink: 0, marginTop: 1 }} />
                  <span style={{ fontFamily: 'monospace', fontSize: 10, color: '#94A3B8', flexShrink: 0, marginTop: 1 }}>{time}</span>
                  <p style={{ fontSize: 11, color: '#475569', lineHeight: 1.4 }}>{msg}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
