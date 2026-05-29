import { useState } from 'react'
import { Ship, Package, Truck, ClipboardCheck, Search, AlertTriangle, Clock } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'

// ─── Tokens ───────────────────────────────────────────────────────────────────
const T = {
  card:  { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10, boxShadow: '0 1px 3px rgba(0,0,0,0.06)' },
  h2:    { fontSize: 14, fontWeight: 600, color: '#0F172A' },
  label: { fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.07em' },
  muted: { fontSize: 12, color: '#94A3B8' },
}

// ─── Status config ─────────────────────────────────────────────────────────────
const VS = {
  EXPECTED:     { label: 'Expected',     bg: '#EFF6FF', color: '#1D4ED8', dot: '#3B82F6' },
  AT_ANCHORAGE: { label: 'At Anchorage', bg: '#FEF3C7', color: '#92400E', dot: '#F59E0B' },
  BERTHED:      { label: 'Berthed',      bg: '#ECFDF5', color: '#065F46', dot: '#10B981' },
  DEPARTED:     { label: 'Departed',     bg: '#F8FAFC', color: '#475569', dot: '#94A3B8' },
}
const CS = {
  PENDING:    { label: 'Pending',    bg: '#F8FAFC', color: '#475569' },
  CLEARED:    { label: 'Cleared',    bg: '#ECFDF5', color: '#065F46' },
  HELD:       { label: 'Held',       bg: '#FFF1F2', color: '#9F1239' },
  INSPECTION: { label: 'Inspection', bg: '#FEF3C7', color: '#92400E' },
}

function Badge({ cfg }) {
  if (!cfg) return null
  return <span style={{ background: cfg.bg, color: cfg.color, fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 20, whiteSpace: 'nowrap' }}>{cfg.label}</span>
}

const TH = ({ children }) => (
  <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.06em', whiteSpace: 'nowrap', background: '#FAFAFA', borderBottom: '1px solid #F1F5F9' }}>{children}</th>
)
const TD = ({ children, mono }) => (
  <td style={{ padding: '12px 16px', fontSize: 13, color: '#374151', ...(mono ? { fontFamily: 'monospace', fontSize: 12 } : {}) }}>{children}</td>
)

// ─── Data ─────────────────────────────────────────────────────────────────────
const VESSELS = [
  { id:'V001', name:'MSC FATIMA',       imo:'9876543', flag:'PA', type:'Container', loa:366, beam:51, draft:14.2, eta:'2026-05-29T08:00:00+03:00', berth:'B-12', agent:'Al-Zamil Shipping', teu:12000, status:'EXPECTED' },
  { id:'V002', name:'MAERSK JEDDAH',    imo:'9654321', flag:'DK', type:'Container', loa:399, beam:59, draft:15.5, eta:'2026-05-29T11:30:00+03:00', berth:'B-07', agent:'Bahri Agency',      teu:18000, status:'AT_ANCHORAGE' },
  { id:'V003', name:'EVER STRENGTH',    imo:'9321456', flag:'TW', type:'Container', loa:334, beam:46, draft:13.0, eta:'2026-05-29T06:00:00+03:00', berth:'B-03', agent:'Red Sea Gateway',   teu: 9000, status:'BERTHED' },
  { id:'V004', name:'CMA CGM GULF',     imo:'9112233', flag:'FR', type:'Container', loa:300, beam:43, draft:12.4, eta:'2026-05-28T22:00:00+03:00', berth:'B-01', agent:'SISCO Agency',      teu: 7500, status:'DEPARTED' },
  { id:'V005', name:'HAPAG EXPRESS',    imo:'9445566', flag:'DE', type:'Container', loa:341, beam:48, draft:13.8, eta:'2026-05-29T15:00:00+03:00', berth:'B-09', agent:'Al-Zamil Shipping', teu:10500, status:'EXPECTED' },
  { id:'V006', name:'ONE MAGNIFICENCE', imo:'9778899', flag:'JP', type:'Container', loa:400, beam:58, draft:15.8, eta:'2026-05-29T18:30:00+03:00', berth:'B-15', agent:'Sea Bridge Agency', teu:20000, status:'EXPECTED' },
]

const MANIFESTS = [
  { id:'M-2026-4821', vessel:'EVER STRENGTH',    teu:312, dg:12, reefer:28, sub:'2026-05-29T04:12:00+03:00', status:'CLEARED',    ref:'SADAN-2026-84821' },
  { id:'M-2026-4820', vessel:'CMA CGM GULF',     teu:189, dg: 0, reefer: 5, sub:'2026-05-28T18:45:00+03:00', status:'PENDING',    ref:'SADAN-2026-84820' },
  { id:'M-2026-4819', vessel:'MSC FATIMA',        teu:427, dg:22, reefer:41, sub:'2026-05-29T05:00:00+03:00', status:'INSPECTION', ref:'SADAN-2026-84819' },
  { id:'M-2026-4818', vessel:'MAERSK JEDDAH',    teu:256, dg: 8, reefer:14, sub:'2026-05-29T07:30:00+03:00', status:'HELD',       ref:'SADAN-2026-84818' },
  { id:'M-2026-4817', vessel:'HAPAG EXPRESS',    teu:198, dg: 3, reefer: 9, sub:'2026-05-28T22:00:00+03:00', status:'CLEARED',    ref:'SADAN-2026-84817' },
  { id:'M-2026-4816', vessel:'EVER STRENGTH',    teu: 88, dg: 1, reefer: 4, sub:'2026-05-29T03:15:00+03:00', status:'PENDING',    ref:'SADAN-2026-84816' },
  { id:'M-2026-4815', vessel:'ONE MAGNIFICENCE', teu:534, dg:18, reefer:62, sub:'2026-05-28T15:20:00+03:00', status:'CLEARED',    ref:'SADAN-2026-84815' },
]

const GATE_DATA = [
  {h:'06',in:14,out:11},{h:'07',in:22,out:19},{h:'08',in:38,out:31},
  {h:'09',in:45,out:42},{h:'10',in:51,out:48},{h:'11',in:49,out:44},
  {h:'12',in:32,out:29},{h:'13',in:43,out:40},{h:'14',in:58,out:53},
]

const BERTHS = [
  {id:'B-01',vessel:'CMA CGM GULF',status:'DEPARTED'},{id:'B-03',vessel:'EVER STRENGTH',status:'BERTHED'},
  {id:'B-07',vessel:'MAERSK JEDDAH',status:'AT_ANCHORAGE'},{id:'B-09',vessel:'HAPAG EXPRESS',status:'EXPECTED'},
  {id:'B-12',vessel:'MSC FATIMA',status:'EXPECTED'},{id:'B-15',vessel:'ONE MAGNIFICENCE',status:'EXPECTED'},
  {id:'B-17',vessel:null,status:null},{id:'B-19',vessel:null,status:null},
  {id:'B-21',vessel:null,status:null},{id:'B-23',vessel:null,status:null},
]

const ETA_FMT = new Intl.DateTimeFormat('en-SA',{timeZone:'Asia/Riyadh',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
const DT_FMT  = new Intl.DateTimeFormat('en-SA',{timeZone:'Asia/Riyadh',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})

// ─── Tabs ─────────────────────────────────────────────────────────────────────
const TABS = ['Overview','Vessel Tracking','Cargo & Manifests','Gate Operations']

function TabBar({ tabs, active, onChange }) {
  return (
    <div style={{ display: 'flex', borderBottom: '1px solid #E2E8F0', background: '#fff', borderRadius: '10px 10px 0 0' }}>
      {tabs.map(tab => (
        <button key={tab} onClick={() => onChange(tab)}
          style={{
            padding: '12px 20px', fontSize: 13, fontWeight: 500, cursor: 'pointer', border: 'none',
            background: 'transparent', borderBottom: active === tab ? '2px solid #3B82F6' : '2px solid transparent',
            color: active === tab ? '#3B82F6' : '#64748B', transition: 'all 0.15s', whiteSpace: 'nowrap',
          }}
          onMouseEnter={e => { if (active !== tab) e.currentTarget.style.color = '#374151' }}
          onMouseLeave={e => { if (active !== tab) e.currentTarget.style.color = '#64748B' }}
        >{tab}</button>
      ))}
    </div>
  )
}

// ─── Tab: Overview ─────────────────────────────────────────────────────────────
function OverviewTab() {
  const counts = { EXPECTED:3, AT_ANCHORAGE:1, BERTHED:1, DEPARTED:1 }
  return (
    <div style={{ display:'flex', flexDirection:'column', gap:24 }}>
      {/* Vessel counts */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {Object.entries(counts).map(([s,n]) => {
          const v = VS[s]
          return (
            <div key={s} style={{ ...T.card, padding:16, display:'flex', alignItems:'center', gap:12 }}>
              <div style={{ width:8, height:8, borderRadius:'50%', background:v.dot, flexShrink:0 }} />
              <div>
                <p style={{ fontSize:24, fontWeight:800, color:'#0F172A' }}>{n}</p>
                <p style={{ fontSize:12, color:'#64748B', marginTop:2 }}>{v.label}</p>
              </div>
            </div>
          )
        })}
      </div>

      {/* Berth plan */}
      <div style={{ ...T.card, padding:20 }}>
        <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:16 }}>
          <div>
            <p style={T.h2}>Berth Plan</p>
            <p style={T.muted}>King Abdulaziz Port — SADAN</p>
          </div>
          <div style={{ display:'flex', gap:16, fontSize:11, fontWeight:500, color:'#64748B' }}>
            {Object.entries(VS).map(([k,v])=>(
              <span key={k} style={{ display:'flex', alignItems:'center', gap:5 }}>
                <span style={{ width:6, height:6, borderRadius:'50%', background:v.dot }} />{v.label}
              </span>
            ))}
            <span style={{ display:'flex', alignItems:'center', gap:5 }}>
              <span style={{ width:6, height:6, borderRadius:'50%', background:'#E2E8F0' }} />Available
            </span>
          </div>
        </div>

        {/* Quay */}
        <div style={{ height:6, background:'#334155', borderRadius:3, marginBottom:8 }} />
        <div style={{ display:'flex', gap:8, overflowX:'auto' }} className="scrollbar-none">
          {BERTHS.map(({ id, vessel, status }) => {
            const p = status ? VS[status] : null
            const borderColor = p ? p.dot : '#E2E8F0'
            return (
              <div key={id} style={{ flexShrink:0, width:96, border:`1.5px solid ${borderColor}`, borderRadius:8, padding:10, background: p ? p.bg : '#FAFAFA', minHeight:90 }}>
                <p style={{ fontSize:10, fontFamily:'monospace', fontWeight:700, color:'#475569' }}>{id}</p>
                {vessel ? (
                  <>
                    <p style={{ fontSize:10, fontWeight:700, color:p.color, marginTop:6, lineHeight:1.3 }}>{vessel.split(' ').slice(-1)[0]}</p>
                    <span style={{ display:'inline-block', marginTop:6, background:p.bg, color:p.color, fontSize:9, fontWeight:700, padding:'2px 6px', borderRadius:10, border:`1px solid ${borderColor}` }}>{p.label}</span>
                  </>
                ) : (
                  <p style={{ fontSize:10, color:'#94A3B8', marginTop:6 }}>Available</p>
                )}
              </div>
            )
          })}
        </div>
        <div style={{ marginTop:8, height:28, background:'linear-gradient(180deg,#BFDBFE,#93C5FD)', borderRadius:'0 0 8px 8px', display:'flex', alignItems:'center', justifyContent:'center' }}>
          <p style={{ fontSize:11, fontWeight:500, color:'#1D4ED8' }}>Gulf of Arabia · 14.2 m depth at high tide</p>
        </div>
      </div>

      {/* Port KPIs */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[
          { label:'Containers at Port', value:'2,841', sub:'TEU',         accent:'#3B82F6' },
          { label:'Pending Clearance',  value:'63',    sub:'manifests',   accent:'#F59E0B' },
          { label:'Gate Throughput',    value:'412',   sub:'trucks today',accent:'#10B981' },
          { label:'AIS Updates',        value:'97',    sub:'last 15 min', accent:'#8B5CF6' },
        ].map(({ label, value, sub, accent }) => (
          <div key={label} style={{ ...T.card, padding:16, borderLeft:`3px solid ${accent}` }}>
            <p style={T.label}>{label}</p>
            <p style={{ fontSize:26, fontWeight:800, color:'#0F172A', marginTop:6, lineHeight:1 }}>{value}</p>
            <p style={{ fontSize:11, color:'#94A3B8', marginTop:4 }}>{sub}</p>
          </div>
        ))}
      </div>
    </div>
  )
}

// ─── Tab: Vessel Tracking ──────────────────────────────────────────────────────
function VesselsTab() {
  const [filter, setFilter] = useState('ALL')
  const [search, setSearch] = useState('')
  const statuses = ['ALL','EXPECTED','AT_ANCHORAGE','BERTHED','DEPARTED']
  const filtered = VESSELS.filter(v => (filter==='ALL'||v.status===filter) && (v.name.toLowerCase().includes(search.toLowerCase())||v.imo.includes(search)))

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <div style={{ display:'flex', gap:12, flexWrap:'wrap', alignItems:'center' }}>
        <div style={{ position:'relative' }}>
          <Search style={{ position:'absolute', left:10, top:'50%', transform:'translateY(-50%)', width:14, height:14, color:'#94A3B8' }} />
          <input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search vessel or IMO…"
            style={{ paddingLeft:32, paddingRight:12, paddingTop:8, paddingBottom:8, fontSize:13, border:'1px solid #E2E8F0', borderRadius:7, outline:'none', width:220, color:'#374151' }} />
        </div>
        <div style={{ display:'flex', gap:6 }}>
          {statuses.map(s => {
            const active = filter===s
            const v = s!=='ALL' ? VS[s] : null
            return (
              <button key={s} onClick={()=>setFilter(s)}
                style={{ padding:'6px 12px', fontSize:12, fontWeight:600, cursor:'pointer', borderRadius:6, transition:'all 0.12s',
                  background: active ? (v?.dot||'#3B82F6') : '#fff',
                  color: active ? '#fff' : '#64748B',
                  border: `1px solid ${active ? (v?.dot||'#3B82F6') : '#E2E8F0'}`,
                }}>
                {s==='ALL'?'All':VS[s]?.label||s}
              </button>
            )
          })}
        </div>
      </div>

      <div style={{ ...T.card, overflow:'hidden' }}>
        <div style={{ overflowX:'auto' }}>
          <table style={{ width:'100%', borderCollapse:'collapse', fontSize:13 }}>
            <thead>
              <tr>{['Vessel Name','IMO / Flag','Type','LOA / Beam','Draft (m)','ETA (AST)','Berth','Shipping Agent','TEU Cap.','Status'].map(h=><TH key={h}>{h}</TH>)}</tr>
            </thead>
            <tbody>
              {filtered.map((v,i) => {
                const p = VS[v.status]
                return (
                  <tr key={v.id} style={{ borderBottom:i<filtered.length-1?'1px solid #F8FAFC':'none', transition:'background 0.1s' }}
                    onMouseEnter={e=>e.currentTarget.style.background='#FAFAFA'}
                    onMouseLeave={e=>e.currentTarget.style.background='transparent'}
                  >
                    <TD><div style={{display:'flex',alignItems:'center',gap:8,fontWeight:600,color:'#0F172A'}}><div style={{width:6,height:6,borderRadius:'50%',background:p?.dot,flexShrink:0}}/>{v.name}</div></TD>
                    <TD><p style={{fontFamily:'monospace',fontSize:11,color:'#374151'}}>{v.imo}</p><p style={{fontSize:10,color:'#94A3B8',marginTop:1}}>{v.flag}</p></TD>
                    <TD>{v.type}</TD>
                    <TD mono>{v.loa}m / {v.beam}m</TD>
                    <TD mono>{v.draft}</TD>
                    <TD><span style={{fontWeight:500}}>{ETA_FMT.format(new Date(v.eta))}</span></TD>
                    <TD mono>{v.berth}</TD>
                    <TD>{v.agent}</TD>
                    <TD mono>{v.teu.toLocaleString()}</TD>
                    <td style={{padding:'12px 16px'}}><Badge cfg={p}/></td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <div style={{ padding:'10px 16px', background:'#FAFAFA', borderTop:'1px solid #F1F5F9', fontSize:11, color:'#94A3B8' }}>
          Showing {filtered.length} of {VESSELS.length} vessels · AIS feed via MarineTraffic / Spire Maritime · 15-min polling interval
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Cargo & Manifests ────────────────────────────────────────────────────
function CargoTab() {
  const [filter, setFilter] = useState('ALL')
  const statuses = ['ALL','PENDING','CLEARED','INSPECTION','HELD']
  const filtered = filter==='ALL' ? MANIFESTS : MANIFESTS.filter(m=>m.status===filter)
  const counts = { CLEARED:3, PENDING:2, INSPECTION:2, HELD:1 }

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      {/* Summary */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[
          { key:'CLEARED',    accent:'#10B981' },
          { key:'PENDING',    accent:'#64748B' },
          { key:'INSPECTION', accent:'#F59E0B' },
          { key:'HELD',       accent:'#EF4444' },
        ].map(({ key, accent }) => {
          const c = CS[key]
          return (
            <div key={key} style={{ ...T.card, padding:14, borderLeft:`3px solid ${accent}` }}>
              <p style={{ fontSize:22, fontWeight:800, color:'#0F172A' }}>{counts[key]}</p>
              <p style={{ fontSize:11, fontWeight:600, color:'#64748B', marginTop:4 }}>{c.label}</p>
            </div>
          )
        })}
      </div>

      {/* Filter */}
      <div style={{ display:'flex', gap:6 }}>
        {statuses.map(s => {
          const active = filter===s
          const c = CS[s]
          return (
            <button key={s} onClick={()=>setFilter(s)}
              style={{ padding:'6px 14px', fontSize:12, fontWeight:600, cursor:'pointer', borderRadius:6,
                background: active ? '#3B82F6' : '#fff', color: active ? '#fff' : '#64748B',
                border: `1px solid ${active ? '#3B82F6' : '#E2E8F0'}`, transition:'all 0.12s',
              }}>
              {s==='ALL'?'All Manifests':CS[s]?.label||s}
            </button>
          )
        })}
      </div>

      {/* Table */}
      <div style={{ ...T.card, overflow:'hidden' }}>
        <div style={{ overflowX:'auto' }}>
          <table style={{ width:'100%', borderCollapse:'collapse', fontSize:13 }}>
            <thead>
              <tr>{['Manifest ID','Vessel','TEU','DG Boxes','Reefer','Submitted (AST)','ZATCA Reference','Status'].map(h=><TH key={h}>{h}</TH>)}</tr>
            </thead>
            <tbody>
              {filtered.map((m,i) => (
                <tr key={m.id} style={{ borderBottom:i<filtered.length-1?'1px solid #F8FAFC':'none', transition:'background 0.1s' }}
                  onMouseEnter={e=>e.currentTarget.style.background='#FAFAFA'}
                  onMouseLeave={e=>e.currentTarget.style.background='transparent'}
                >
                  <TD><span style={{fontFamily:'monospace',fontWeight:700,fontSize:11,color:'#0F172A'}}>{m.id}</span></TD>
                  <TD><span style={{fontWeight:500}}>{m.vessel}</span></TD>
                  <TD mono>{m.teu.toLocaleString()}</TD>
                  <td style={{padding:'12px 16px'}}>
                    {m.dg>0 ? <span style={{display:'flex',alignItems:'center',gap:4,fontSize:12,fontWeight:600,color:'#B45309'}}><AlertTriangle style={{width:12,height:12}}/>{m.dg}</span> : <span style={{fontSize:12,color:'#94A3B8'}}>—</span>}
                  </td>
                  <TD mono>{m.reefer>0?m.reefer:'—'}</TD>
                  <TD>{DT_FMT.format(new Date(m.sub))}</TD>
                  <TD mono>{m.ref}</TD>
                  <td style={{padding:'12px 16px'}}><Badge cfg={CS[m.status]}/></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div style={{ padding:'10px 16px', background:'#FAFAFA', borderTop:'1px solid #F1F5F9', fontSize:11, color:'#94A3B8' }}>
          {filtered.length} manifests · ZATCA Fasah (api.fasah.sa) · 30-day customs.declarations topic retention (Saudi Customs law)
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Gate Operations ──────────────────────────────────────────────────────
function GateTab() {
  const lanes = [
    { name:'Gate 1 — North Import', open:true, count:68, last:'14:28', type:'Import' },
    { name:'Gate 2 — North Export', open:true, count:54, last:'14:31', type:'Export' },
    { name:'Gate 3 — South Import', open:true, count:71, last:'14:29', type:'Import' },
    { name:'Gate 4 — South Export', open:true, count:49, last:'14:30', type:'Export' },
    { name:'Gate 5 — Dangerous',    open:true, count:22, last:'14:15', type:'DG' },
    { name:'Gate 6 — Maintenance',  open:false,count: 0, last:'—',    type:'—' },
  ]

  const Tip = ({ active, payload, label }) => {
    if (!active || !payload?.length) return null
    return (
      <div style={{ background:'#1E293B', border:'1px solid #334155', borderRadius:6, padding:'8px 12px', fontSize:12 }}>
        <p style={{ color:'#94A3B8', marginBottom:4 }}>{label}:00</p>
        {payload.map(p => <p key={p.dataKey} style={{ color:'#F0F6FF', fontWeight:600 }}>{p.dataKey==='in'?'Gate In':'Gate Out'}: {p.value}</p>)}
      </div>
    )
  }

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      {/* KPIs */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[
          {label:'Total Trucks Today',value:'412',sub:'processed',accent:'#3B82F6'},
          {label:'Avg. Wait Time',   value:'4.2',sub:'minutes',  accent:'#10B981'},
          {label:'Active Lanes',     value:'5/6',sub:'operational',accent:'#8B5CF6'},
          {label:'DG Trucks',        value:'22', sub:'IMDG compliant',accent:'#F59E0B'},
        ].map(({label,value,sub,accent})=>(
          <div key={label} style={{...T.card,padding:16,borderTop:`3px solid ${accent}`}}>
            <p style={T.label}>{label}</p>
            <p style={{fontSize:28,fontWeight:800,color:'#0F172A',marginTop:8,lineHeight:1}}>{value}</p>
            <p style={{fontSize:11,color:'#94A3B8',marginTop:4}}>{sub}</p>
          </div>
        ))}
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:16 }}>
        {/* Chart */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:4}}>Hourly Gate Traffic — Today</p>
          <p style={{...T.muted,marginBottom:20}}>Gate-in vs gate-out by hour (AST)</p>
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={GATE_DATA} margin={{top:0,right:0,bottom:0,left:-20}} barGap={3}>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis dataKey="h" tick={{fontSize:10,fill:'#94A3B8'}} tickLine={false} axisLine={false} tickFormatter={h=>`${h}:00`} />
              <YAxis tick={{fontSize:10,fill:'#94A3B8'}} tickLine={false} axisLine={false} />
              <Tooltip content={<Tip/>} />
              <Bar dataKey="in"  fill="#3B82F6" radius={[3,3,0,0]} maxBarSize={14}/>
              <Bar dataKey="out" fill="#10B981" radius={[3,3,0,0]} maxBarSize={14}/>
            </BarChart>
          </ResponsiveContainer>
          <div style={{display:'flex',gap:20,marginTop:12,fontSize:11,fontWeight:600}}>
            <span style={{display:'flex',alignItems:'center',gap:6}}><span style={{width:10,height:10,background:'#3B82F6',borderRadius:2}}/><span style={{color:'#64748B'}}>Gate In</span></span>
            <span style={{display:'flex',alignItems:'center',gap:6}}><span style={{width:10,height:10,background:'#10B981',borderRadius:2}}/><span style={{color:'#64748B'}}>Gate Out</span></span>
          </div>
        </div>

        {/* Lanes */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:16}}>Lane Status</p>
          <div style={{display:'flex',flexDirection:'column',gap:8}}>
            {lanes.map(({name,open,count,last,type})=>(
              <div key={name} style={{display:'flex',alignItems:'center',gap:12,padding:'10px 12px',borderRadius:7,background:open?'#F8FAFC':'#FAFAFA',border:`1px solid ${open?'#E2E8F0':'#F1F5F9'}`}}>
                <div style={{width:7,height:7,borderRadius:'50%',background:open?'#10B981':'#94A3B8',flexShrink:0}}/>
                <div style={{flex:1,minWidth:0}}>
                  <p style={{fontSize:12,fontWeight:600,color:'#374151'}}>{name}</p>
                  <p style={{fontSize:11,color:'#94A3B8',marginTop:1}}>Last: {last} AST · {type}</p>
                </div>
                <div style={{textAlign:'right',flexShrink:0}}>
                  <p style={{fontSize:15,fontWeight:800,color:open?'#10B981':'#94A3B8'}}>{count}</p>
                  <p style={{fontSize:10,color:'#94A3B8'}}>today</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Page ─────────────────────────────────────────────────────────────────────
export default function Port() {
  const [activeTab, setActiveTab] = useState('Overview')

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      {/* Page header */}
      <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start' }}>
        <div>
          <h1 style={{ fontSize:22, fontWeight:700, color:'#0F172A', letterSpacing:'-0.025em' }}>Port Operations</h1>
          <p style={{ fontSize:13, color:'#64748B', marginTop:4 }}>King Abdulaziz Port, Dammam · UN LOCODE: SADAN · Real-time operations</p>
        </div>
        <div style={{ display:'flex', alignItems:'center', gap:6, fontSize:12, color:'#64748B' }}>
          <Clock style={{ width:13, height:13 }} />AIS last sync: 2 min ago
        </div>
      </div>

      {/* Tabbed content */}
      <div style={{ ...T.card, overflow:'hidden' }}>
        <TabBar tabs={TABS} active={activeTab} onChange={setActiveTab} />
        <div style={{ padding:20 }}>
          {activeTab === 'Overview'          && <OverviewTab />}
          {activeTab === 'Vessel Tracking'   && <VesselsTab />}
          {activeTab === 'Cargo & Manifests' && <CargoTab />}
          {activeTab === 'Gate Operations'   && <GateTab />}
        </div>
      </div>
    </div>
  )
}
