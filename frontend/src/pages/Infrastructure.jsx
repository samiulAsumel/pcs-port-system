import { useState } from 'react'
import { CheckCircle, AlertCircle, Server, Database, Zap, RefreshCw, Shield, Activity, Box, BarChart2, Layers } from 'lucide-react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'

const T = {
  card:  { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10, boxShadow: '0 1px 3px rgba(0,0,0,0.06)' },
  h2:    { fontSize: 14, fontWeight: 600, color: '#0F172A' },
  label: { fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.07em' },
  muted: { fontSize: 12, color: '#94A3B8' },
  mono:  { fontFamily: "'JetBrains Mono', monospace", fontSize: 12 },
}

const TABS = [
  { id:'overview',   label:'Overview',    Icon:Layers },
  { id:'kubernetes', label:'Kubernetes',  Icon:Box },
  { id:'database',   label:'Database',    Icon:Database },
  { id:'kafka',      label:'Kafka',       Icon:Zap },
  { id:'redis',      label:'Redis',       Icon:RefreshCw },
  { id:'monitoring', label:'Monitoring',  Icon:BarChart2 },
]

function TabBar({ tabs, active, onChange }) {
  return (
    <div style={{ display:'flex', borderBottom:'1px solid #E2E8F0', background:'#fff', borderRadius:'10px 10px 0 0', overflowX:'auto' }} className="scrollbar-none">
      {tabs.map(({ id, label, Icon }) => {
        const act = active === id
        return (
          <button key={id} onClick={()=>onChange(id)}
            style={{ display:'flex', alignItems:'center', gap:7, padding:'12px 18px', fontSize:13, fontWeight:500, cursor:'pointer', border:'none', background:'transparent',
              borderBottom: act ? '2px solid #3B82F6' : '2px solid transparent',
              color: act ? '#3B82F6' : '#64748B', whiteSpace:'nowrap', transition:'all 0.15s',
            }}>
            <Icon style={{ width:14, height:14 }} />{label}
          </button>
        )
      })}
    </div>
  )
}

const TH = ({c}) => <th style={{ padding:'10px 16px', textAlign:'left', fontSize:11, fontWeight:600, color:'#94A3B8', textTransform:'uppercase', letterSpacing:'0.06em', whiteSpace:'nowrap', background:'#FAFAFA', borderBottom:'1px solid #F1F5F9' }}>{c}</th>
const TD = ({c, mono}) => <td style={{ padding:'11px 16px', fontSize:13, color:'#374151', ...(mono?{fontFamily:'monospace',fontSize:12}:{}) }}>{c}</td>

// ─── Tab: Overview ─────────────────────────────────────────────────────────────
function OverviewTab() {
  const services = [
    { name:'FastAPI (EKS)',         region:'me-south-1a/1b', detail:'3/3 pods ready · HPA min=3 max=10', Icon:Server,   color:'#10B981' },
    { name:'RDS PostgreSQL 16',     region:'me-south-1a',    detail:'Multi-AZ · Primary active',          Icon:Database, color:'#10B981' },
    { name:'ElastiCache Redis 7',   region:'me-south-1a',    detail:'cache.t3.medium · TLS + AUTH',       Icon:RefreshCw,color:'#10B981' },
    { name:'MSK Kafka 3.6',         region:'me-south-1a/1b', detail:'3 brokers · SASL/SCRAM-512',         Icon:Zap,      color:'#10B981' },
    { name:'ALB + WAF',             region:'me-south-1',     detail:'SSL termination · OWASP core rules', Icon:Shield,   color:'#10B981' },
    { name:'Prometheus + Grafana',  region:'monitoring ns',  detail:'kube-prometheus-stack · 11 panels',  Icon:Activity, color:'#10B981' },
  ]

  const infra = [
    ['AWS Region','me-south-1 (Bahrain)'],   ['VPC CIDR','10.0.0.0/16'],
    ['Availability Zones','2 AZs (a, b)'],   ['Public Subnets','10.0.1.0/24, 10.0.2.0/24'],
    ['Private Subnets','10.0.10.0/24, 10.0.20.0/24'], ['DB Subnets','10.0.30.0/24, 10.0.40.0/24'],
    ['Kafka Subnet','10.0.50.0/24 (AZ-A)'],  ['State Backend','S3 + DynamoDB lock'],
    ['Compliance','Saudi PDPL · ZATCA audit'],['IaC','Terraform 1.7 · 4 modules'],
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      {/* Service health */}
      <div>
        <p style={{ ...T.label, marginBottom:12 }}>Service Health</p>
        <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:12 }}>
          {services.map(({ name, region, detail, Icon, color }) => (
            <div key={name} style={{ ...T.card, padding:16, display:'flex', gap:14, alignItems:'flex-start' }}>
              <div style={{ width:36, height:36, background:`${color}18`, borderRadius:8, display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}>
                <Icon style={{ width:16, height:16, color }} />
              </div>
              <div style={{ flex:1, minWidth:0 }}>
                <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center' }}>
                  <p style={{ fontSize:13, fontWeight:600, color:'#0F172A' }}>{name}</p>
                  <CheckCircle style={{ width:14, height:14, color:'#10B981', flexShrink:0 }} />
                </div>
                <p style={{ fontSize:11, color:'#94A3B8', marginTop:2 }}>{region}</p>
                <p style={{ fontSize:12, color:'#475569', marginTop:6 }}>{detail}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:16 }}>
        {/* Infra config */}
        <div style={{ ...T.card, padding:20 }}>
          <p style={{ ...T.h2, marginBottom:16 }}>Infrastructure Configuration</p>
          <div style={{ display:'flex', flexDirection:'column', gap:0 }}>
            {infra.map(([k,v]) => (
              <div key={k} style={{ display:'flex', justifyContent:'space-between', alignItems:'center', padding:'9px 0', borderBottom:'1px solid #F8FAFC' }}>
                <p style={{ fontSize:12, color:'#64748B', fontWeight:500 }}>{k}</p>
                <p style={{ ...T.mono, color:'#374151' }}>{v}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Terraform modules */}
        <div style={{ ...T.card, padding:20 }}>
          <p style={{ ...T.h2, marginBottom:4 }}>Terraform Module Graph</p>
          <p style={{ ...T.muted, marginBottom:20 }}>vpc → (rds, redis, kafka) provisioned in parallel</p>
          <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
            <div style={{ padding:'14px 16px', background:'#EFF6FF', border:'1px solid #BFDBFE', borderRadius:8 }}>
              <p style={{ ...T.mono, fontWeight:700, color:'#1D4ED8', fontSize:13 }}>vpc</p>
              <p style={{ fontSize:11, color:'#64748B', marginTop:4 }}>6 subnets · Internet Gateway · NAT Gateway · 5 Security Groups</p>
            </div>
            <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:8 }}>
              {[
                { name:'rds',   note:'PostgreSQL 16 · Multi-AZ · KMS',       style:{ bg:'#ECFDF5', border:'#A7F3D0', color:'#065F46' } },
                { name:'redis', note:'ElastiCache · TLS · Secrets Mgr',      style:{ bg:'#FFF1F2', border:'#FECDD3', color:'#9F1239' } },
                { name:'kafka', note:'MSK 3.6 · 3 brokers · SASL-SCRAM',    style:{ bg:'#FEF9C3', border:'#FDE68A', color:'#92400E' } },
              ].map(({ name, note, style:s }) => (
                <div key={name} style={{ padding:'12px', background:s.bg, border:`1px solid ${s.border}`, borderRadius:7 }}>
                  <p style={{ ...T.mono, fontWeight:700, color:s.color, fontSize:13 }}>{name}</p>
                  <p style={{ fontSize:10, color:'#64748B', marginTop:4, lineHeight:1.4 }}>{note}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Kubernetes ───────────────────────────────────────────────────────────
function KubernetesTab() {
  const pods = [
    { name:'pcs-api-7d9b4f8c-kx2n9', node:'Node A (me-south-1a)', cpu:'280m / 1000m', mem:'612Mi / 1Gi', restarts:0, age:'3d 4h', status:'Running' },
    { name:'pcs-api-7d9b4f8c-mn8p2', node:'Node B (me-south-1b)', cpu:'310m / 1000m', mem:'598Mi / 1Gi', restarts:0, age:'3d 4h', status:'Running' },
    { name:'pcs-api-7d9b4f8c-vq5l7', node:'Node C (me-south-1a)', cpu:'245m / 1000m', mem:'570Mi / 1Gi', restarts:1, age:'1d 8h', status:'Running' },
  ]
  const hpaData = [
    {t:'08:00',r:3},{t:'09:00',r:3},{t:'10:00',r:4},{t:'11:00',r:5},
    {t:'12:00',r:4},{t:'13:00',r:3},{t:'14:00',r:4},{t:'15:00',r:3},
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      {/* KPIs */}
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[['Ready Pods','3 / 3'],['HPA Min/Max','3 / 10'],['Scale Trigger','CPU > 70%'],['Namespace','pcs-production']].map(([k,v])=>(
          <div key={k} style={{...T.card,padding:14}}>
            <p style={T.label}>{k}</p>
            <p style={{...T.mono,fontSize:15,fontWeight:700,color:'#0F172A',marginTop:6}}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:16 }}>
        {/* HPA chart */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:4}}>HPA Replica Scaling — Today</p>
          <p style={{...T.muted,marginBottom:20}}>Automatic horizontal pod scaling events</p>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={hpaData} margin={{top:0,right:0,bottom:0,left:-20}}>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false}/>
              <XAxis dataKey="t" tick={{fontSize:10,fill:'#94A3B8'}} tickLine={false} axisLine={false}/>
              <YAxis tick={{fontSize:10,fill:'#94A3B8'}} tickLine={false} axisLine={false} domain={[0,10]} ticks={[0,2,4,6,8,10]}/>
              <Tooltip contentStyle={{background:'#1E293B',border:'1px solid #334155',borderRadius:6,fontSize:12,color:'#F0F6FF'}}/>
              <Bar dataKey="r" name="Replicas" fill="#3B82F6" radius={[4,4,0,0]} maxBarSize={32}/>
            </BarChart>
          </ResponsiveContainer>
        </div>

        {/* Pod specs */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:4}}>Pod Security Context</p>
          <p style={{...T.muted,marginBottom:16}}>Applied to all 3 pods in pcs-api deployment</p>
          {[
            ['Run As User','UID=1000 (non-root)','#10B981'],
            ['Root Filesystem','readOnlyRootFilesystem=true','#10B981'],
            ['Privilege Escalation','allowPrivilegeEscalation=false','#10B981'],
            ['Anti-Affinity','Preferred across nodes','#3B82F6'],
            ['Update Strategy','maxSurge=1, maxUnavailable=0','#3B82F6'],
            ['Image Pull Policy','Always (from ECR)','#8B5CF6'],
          ].map(([k,v,c])=>(
            <div key={k} style={{display:'flex',justifyContent:'space-between',alignItems:'center',padding:'8px 0',borderBottom:'1px solid #F8FAFC'}}>
              <p style={{fontSize:12,color:'#64748B'}}>{k}</p>
              <p style={{...T.mono,color:c,fontWeight:600}}>{v}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Pod table */}
      <div style={{...T.card,overflow:'hidden'}}>
        <div style={{padding:'14px 20px',borderBottom:'1px solid #F1F5F9'}}>
          <p style={T.h2}>Pod Status</p>
          <p style={T.muted}>pcs-api Deployment · Namespace: pcs-production</p>
        </div>
        <table style={{width:'100%',borderCollapse:'collapse',fontSize:13}}>
          <thead><tr>{['Pod Name','Scheduled Node','CPU (req/limit)','Memory','Status','Restarts','Age'].map(h=><TH key={h} c={h}/>)}</tr></thead>
          <tbody>
            {pods.map((p,i)=>(
              <tr key={p.name} style={{borderBottom:i<pods.length-1?'1px solid #F8FAFC':'none'}}>
                <TD c={<span style={{...T.mono,color:'#374151'}}>{p.name}</span>}/>
                <TD c={p.node}/>
                <TD c={<span style={T.mono}>{p.cpu}</span>}/>
                <TD c={<span style={T.mono}>{p.mem}</span>}/>
                <TD c={<span style={{background:'#ECFDF5',color:'#065F46',fontSize:11,fontWeight:600,padding:'2px 8px',borderRadius:20}}>Running</span>}/>
                <TD c={<span style={T.mono}>{p.restarts}</span>}/>
                <TD c={p.age}/>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─── Tab: Database ─────────────────────────────────────────────────────────────
function DatabaseTab() {
  const alarms = [
    { name:'CPUUtilization',      threshold:'> 80%',   current:'34%',   ok:true },
    { name:'FreeStorageSpace',    threshold:'< 20 GB', current:'438 GB',ok:true },
    { name:'DatabaseConnections', threshold:'> 400',   current:'87',    ok:true },
    { name:'ReplicaLag',          threshold:'> 30 s',  current:'0.8 s', ok:true },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[['Engine','PostgreSQL 16'],['Instance','db.t3.large'],['Storage','500 GB gp3'],['Mode','Multi-AZ']].map(([k,v])=>(
          <div key={k} style={{...T.card,padding:14}}>
            <p style={T.label}>{k}</p>
            <p style={{...T.mono,fontSize:14,fontWeight:700,color:'#0F172A',marginTop:6}}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:16 }}>
        {/* Databases */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:16}}>Databases</p>
          {[
            { name:'pcs_core', role:'Transactional', users:['pcs_admin (DBA)','pcs_app (CRUD on pcs_core)'], note:'Created by Terraform db_name parameter', accent:'#3B82F6' },
            { name:'pcs_audit', role:'Immutable Audit Log · 7-year retention', users:['pcs_audit_writer (INSERT-only)'], note:'Created by rds/init.sql post-deploy · 4 immutability guards', accent:'#F59E0B' },
          ].map(({ name, role, users, note, accent }) => (
            <div key={name} style={{ padding:14, background:'#FAFAFA', border:`1px solid ${accent}30`, borderLeft:`3px solid ${accent}`, borderRadius:7, marginBottom:10 }}>
              <p style={{...T.mono,fontWeight:700,fontSize:14,color:'#0F172A'}}>{name}</p>
              <p style={{fontSize:12,color:'#475569',marginTop:4}}>{role}</p>
              <p style={{fontSize:11,color:'#94A3B8',marginTop:6}}>{note}</p>
              <div style={{display:'flex',gap:6,marginTop:8,flexWrap:'wrap'}}>
                {users.map(u=><span key={u} style={{...T.mono,background:'#fff',border:'1px solid #E2E8F0',padding:'3px 8px',borderRadius:5,fontSize:11}}>{u}</span>)}
              </div>
            </div>
          ))}
        </div>

        {/* Alarms */}
        <div style={{...T.card,padding:20}}>
          <p style={{...T.h2,marginBottom:4}}>CloudWatch Alarms — RDS</p>
          <p style={{...T.muted,marginBottom:16}}>All alarms in OK state</p>
          {alarms.map(({ name, threshold, current, ok }) => (
            <div key={name} style={{ display:'flex', alignItems:'center', gap:12, padding:'10px 12px', background:'#FAFAFA', border:'1px solid #F1F5F9', borderRadius:7, marginBottom:8 }}>
              <CheckCircle style={{ width:14, height:14, color:'#10B981', flexShrink:0 }} />
              <div style={{ flex:1 }}>
                <p style={{ fontSize:12, fontWeight:600, color:'#374151' }}>{name}</p>
                <p style={{ fontSize:11, color:'#94A3B8', marginTop:2 }}>Alarm at: {threshold}</p>
              </div>
              <div style={{ textAlign:'right' }}>
                <p style={{ ...T.mono, fontWeight:700, color:'#0F172A', fontSize:13 }}>{current}</p>
                <p style={{ fontSize:10, fontWeight:600, color:'#10B981' }}>OK</p>
              </div>
            </div>
          ))}
          <div style={{ padding:12, background:'#EFF6FF', border:'1px solid #BFDBFE', borderRadius:8, marginTop:8 }}>
            <p style={{ fontSize:12, fontWeight:600, color:'#1D4ED8' }}>manage_master_user_password = true</p>
            <p style={{ fontSize:11, color:'#3B82F6', marginTop:4 }}>AWS rotates master credentials via Secrets Manager every 30 days. No hardcoded passwords in code or environment files.</p>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Kafka ────────────────────────────────────────────────────────────────
function KafkaTab() {
  const topics = [
    { name:'vessel.arrivals',      parts:12, ret:'7 days',  msgs:'4,821',  law:'MAWANI port regulations' },
    { name:'cargo.manifests',      parts:24, ret:'14 days', msgs:'12,340', law:'Saudi Customs law' },
    { name:'customs.declarations', parts: 8, ret:'30 days', msgs:'3,219',  law:'ZATCA audit requirement' },
    { name:'container.releases',   parts: 8, ret:'7 days',  msgs:'8,441',  law:'Dispute resolution' },
    { name:'gate.events',          parts:12, ret:'3 days',  msgs:'22,981', law:'Port security' },
    { name:'system.alerts',        parts: 4, ret:'3 days',  msgs:'312',    law:'Post-incident review' },
  ]
  const alarms = [
    { name:'UnderReplicatedPartitions', current:'0',   sev:'CRITICAL', ok:true },
    { name:'OfflinePartitionsCount',    current:'0',   sev:'CRITICAL', ok:true },
    { name:'KafkaDataLogsDiskUsed',     current:'28%', sev:'WARNING',  ok:true },
    { name:'EstimatedTimeToDrain',      current:'1.2s',sev:'WARNING',  ok:true },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[['Version','Kafka 3.6.0'],['Brokers','3 × m5.large'],['Auth','SASL/SCRAM-512'],['Port','9096 (TLS only)']].map(([k,v])=>(
          <div key={k} style={{...T.card,padding:14}}>
            <p style={T.label}>{k}</p>
            <p style={{...T.mono,fontSize:14,fontWeight:700,color:'#0F172A',marginTop:6}}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{...T.card,overflow:'hidden'}}>
        <div style={{padding:'14px 20px',borderBottom:'1px solid #F1F5F9'}}>
          <p style={T.h2}>Topics — Compliance-Driven Retention</p>
          <p style={T.muted}>auto.create.topics.enable=false · All topics pre-created via create_kafka_topics.sh</p>
        </div>
        <table style={{width:'100%',borderCollapse:'collapse',fontSize:13}}>
          <thead><tr>{['Topic','Partitions','Retention','Messages (24h)','Compliance Driver'].map(h=><TH key={h} c={h}/>)}</tr></thead>
          <tbody>
            {topics.map((t,i)=>(
              <tr key={t.name} style={{borderBottom:i<topics.length-1?'1px solid #F8FAFC':'none'}}>
                <TD c={<span style={{fontFamily:'monospace',fontWeight:700,fontSize:12,color:'#3B82F6'}}>{t.name}</span>}/>
                <TD c={<span style={{fontFamily:'monospace',fontWeight:600}}>{t.parts}</span>}/>
                <TD c={<span style={{fontWeight:500}}>{t.ret}</span>}/>
                <TD c={<span style={{fontFamily:'monospace'}}>{t.msgs}</span>}/>
                <TD c={t.law}/>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div style={{...T.card,padding:20}}>
        <p style={{...T.h2,marginBottom:16}}>CloudWatch Alarms — MSK</p>
        <div style={{display:'grid',gridTemplateColumns:'repeat(2,1fr)',gap:10}}>
          {alarms.map(({ name, current, sev, ok }) => (
            <div key={name} style={{ display:'flex', alignItems:'center', gap:12, padding:'12px', background:'#FAFAFA', border:'1px solid #F1F5F9', borderRadius:8 }}>
              <CheckCircle style={{ width:14, height:14, color:'#10B981', flexShrink:0 }} />
              <div style={{ flex:1 }}>
                <p style={{ fontSize:12, fontWeight:600, color:'#374151' }}>{name}</p>
                <p style={{ fontSize:10, color:'#94A3B8', marginTop:2 }}><span style={{ color:sev==='CRITICAL'?'#EF4444':'#F59E0B', fontWeight:700 }}>{sev}</span></p>
              </div>
              <div style={{ textAlign:'right' }}>
                <p style={{ ...T.mono, fontWeight:700, color:'#0F172A' }}>{current}</p>
                <p style={{ fontSize:10, fontWeight:600, color:'#10B981' }}>OK</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Redis ────────────────────────────────────────────────────────────────
function RedisTab() {
  const keys = [
    { prefix:'pcs:vessel:{id}',          purpose:'Vessel call cache',                     ttl:'5 min',           count:'142' },
    { prefix:'pcs:ais:position:{imo}',   purpose:'AIS vessel position (MarineTraffic)',    ttl:'20 min',          count:'97' },
    { prefix:'pcs:zatca:token',          purpose:'ZATCA OAuth2 access token',              ttl:'expires_in − 60s',count:'1' },
    { prefix:'pcs:zatca:ref:{manifest}', purpose:'ZATCA declaration idempotency key',      ttl:'30 days',         count:'3,218' },
    { prefix:'pcs:container:{number}',   purpose:'Container status cache',                 ttl:'120 s',           count:'2,841' },
    { prefix:'pcs:ratelimit:{ip}',       purpose:'API rate-limit counters (SlowAPI)',       ttl:'60 s',            count:'1,204' },
    { prefix:'pcs:session:{jti}',        purpose:'JWT blacklist on logout',                ttl:'access token TTL',count:'28' },
    { prefix:'pcs:lockout:{username}',   purpose:'Account lockout (5 failures → 15 min)', ttl:'15 min',          count:'3' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[['Instance','cache.t3.medium'],['Engine','Redis 7'],['Encryption','TLS + AUTH'],['Total Keys','~7,534']].map(([k,v])=>(
          <div key={k} style={{...T.card,padding:14}}>
            <p style={T.label}>{k}</p>
            <p style={{...T.mono,fontSize:14,fontWeight:700,color:'#0F172A',marginTop:6}}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{...T.card,overflow:'hidden'}}>
        <div style={{padding:'14px 20px',borderBottom:'1px solid #F1F5F9'}}>
          <p style={T.h2}>Key Namespace Map</p>
          <p style={T.muted}>All keys prefixed pcs: · at_rest_encryption=true · transit_encryption_enabled=true</p>
        </div>
        <table style={{width:'100%',borderCollapse:'collapse',fontSize:13}}>
          <thead><tr>{['Key Pattern','Purpose','TTL','Est. Keys'].map(h=><TH key={h} c={h}/>)}</tr></thead>
          <tbody>
            {keys.map((k,i)=>(
              <tr key={k.prefix} style={{borderBottom:i<keys.length-1?'1px solid #F8FAFC':'none'}}>
                <TD c={<span style={{fontFamily:'monospace',fontWeight:700,fontSize:11,color:'#EF4444'}}>{k.prefix}</span>}/>
                <TD c={k.purpose}/>
                <TD c={<span style={{...T.mono,fontSize:11}}>{k.ttl}</span>}/>
                <TD c={<span style={{...T.mono,fontWeight:700}}>{k.count}</span>}/>
              </tr>
            ))}
          </tbody>
        </table>
        <div style={{ padding:'10px 16px', background:'#FEF9C3', borderTop:'1px solid #FDE68A', fontSize:11, color:'#92400E', fontWeight:500 }}>
          container.releases Kafka topic drives cache invalidation for all pcs:container:{'{number}'} keys
        </div>
      </div>
    </div>
  )
}

// ─── Tab: Monitoring ───────────────────────────────────────────────────────────
function MonitoringTab() {
  const metrics = [
    { name:'pcs_vessel_calls_total',             type:'Counter', desc:'Total vessel calls · labels: status, vessel_type, agent' },
    { name:'pcs_active_vessel_calls',            type:'Gauge',   desc:'Current active calls · labels: status' },
    { name:'pcs_container_status_changes_total', type:'Counter', desc:'Lifecycle transitions · labels: from_status, to_status' },
    { name:'pcs_ais_updates_total',              type:'Counter', desc:'AIS polling attempts · labels: result' },
    { name:'pcs_last_ais_update_timestamp',      type:'Gauge',   desc:'UNIX timestamp of last successful AIS sync' },
    { name:'pcs_zatca_submissions_total',        type:'Counter', desc:'ZATCA declaration submissions · labels: result' },
    { name:'pcs_customs_pending_count',          type:'Gauge',   desc:'Current pending customs manifests' },
    { name:'pcs_db_pool_available_connections',  type:'Gauge',   desc:'SQLAlchemy async pool available slots' },
  ]
  const alerts = [
    { name:'PCSAPIDown',                      sev:'critical', cond:'up == 0 for 2m' },
    { name:'DatabaseConnectionPoolExhausted', sev:'critical', cond:'available_connections < 5 for 5m' },
    { name:'KafkaConsumerLagCritical',        sev:'critical', cond:'consumer_lag > 60s for 5m' },
    { name:'AISFeedStale',                    sev:'warning',  cond:'last_ais_update > 20 min' },
    { name:'CustomsPendingHigh',              sev:'warning',  cond:'customs_pending_count > 50' },
    { name:'RDSCPUHigh',                      sev:'warning',  cond:'CPUUtilization > 80% for 5m' },
    { name:'RDSStorageLow',                   sev:'warning',  cond:'FreeStorageSpace < 20GB' },
    { name:'ZATCASubmissionFailures',         sev:'warning',  cond:'error_rate > 5% for 5m' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:12 }}>
        {[['Stack','kube-prometheus'],['Scrape Interval','15 seconds'],['Retention','30 days · 50 GB'],['Grafana','11 panels · 30s']].map(([k,v])=>(
          <div key={k} style={{...T.card,padding:14}}>
            <p style={T.label}>{k}</p>
            <p style={{...T.mono,fontSize:13,fontWeight:700,color:'#0F172A',marginTop:6}}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{ display:'grid', gridTemplateColumns:'1fr 1fr', gap:16 }}>
        <div style={{...T.card,overflow:'hidden'}}>
          <div style={{padding:'14px 20px',borderBottom:'1px solid #F1F5F9'}}>
            <p style={T.h2}>Custom Prometheus Metrics</p>
            <p style={T.muted}>Exposed at /metrics endpoint · pod annotation scraping</p>
          </div>
          {metrics.map((m,i)=>(
            <div key={m.name} style={{padding:'10px 16px',borderBottom:i<metrics.length-1?'1px solid #F8FAFC':'none'}}>
              <p style={{fontFamily:'monospace',fontWeight:700,fontSize:11,color:'#3B82F6'}}>{m.name}</p>
              <div style={{display:'flex',alignItems:'center',gap:8,marginTop:4}}>
                <span style={{background:'#F1F5F9',color:'#374151',fontSize:10,fontWeight:600,padding:'1px 6px',borderRadius:4,fontFamily:'monospace'}}>{m.type}</span>
                <p style={{fontSize:11,color:'#64748B'}}>{m.desc}</p>
              </div>
            </div>
          ))}
        </div>

        <div style={{...T.card,overflow:'hidden'}}>
          <div style={{padding:'14px 20px',borderBottom:'1px solid #F1F5F9'}}>
            <p style={T.h2}>Alert Rules (PrometheusRule CRD)</p>
            <p style={T.muted}>→ Slack #pcs-alerts · CRITICAL → PagerDuty (Week 9)</p>
          </div>
          {alerts.map((a,i)=>(
            <div key={a.name} style={{padding:'10px 16px',borderBottom:i<alerts.length-1?'1px solid #F8FAFC':'none',display:'flex',alignItems:'flex-start',gap:10}}>
              <span style={{ background:a.sev==='critical'?'#FFF1F2':'#FEF9C3', color:a.sev==='critical'?'#9F1239':'#92400E', fontSize:9, fontWeight:700, padding:'2px 6px', borderRadius:4, marginTop:2, flexShrink:0, textTransform:'uppercase', letterSpacing:'0.05em' }}>{a.sev}</span>
              <div>
                <p style={{fontSize:12,fontWeight:600,color:'#374151'}}>{a.name}</p>
                <p style={{...T.mono,fontSize:11,color:'#94A3B8',marginTop:2}}>{a.cond}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// ─── Page ─────────────────────────────────────────────────────────────────────
export default function Infrastructure() {
  const [activeTab, setActiveTab] = useState('overview')

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      <div style={{ display:'flex', justifyContent:'space-between', alignItems:'flex-start' }}>
        <div>
          <h1 style={{ fontSize:22, fontWeight:700, color:'#0F172A', letterSpacing:'-0.025em' }}>Server Infrastructure</h1>
          <p style={{ fontSize:13, color:'#64748B', marginTop:4 }}>AWS me-south-1 (Bahrain) · Terraform 1.7 · Saudi PDPL data residency</p>
        </div>
        <span style={{ display:'flex', alignItems:'center', gap:7, background:'#ECFDF5', border:'1px solid #A7F3D0', color:'#065F46', fontSize:12, fontWeight:600, padding:'6px 12px', borderRadius:20 }}>
          <CheckCircle style={{ width:13, height:13 }} />All Services Healthy
        </span>
      </div>

      <div style={{ ...T.card, overflow:'hidden' }}>
        <TabBar tabs={TABS} active={activeTab} onChange={setActiveTab} />
        <div style={{ padding:20 }}>
          {activeTab==='overview'    && <OverviewTab />}
          {activeTab==='kubernetes'  && <KubernetesTab />}
          {activeTab==='database'    && <DatabaseTab />}
          {activeTab==='kafka'       && <KafkaTab />}
          {activeTab==='redis'       && <RedisTab />}
          {activeTab==='monitoring'  && <MonitoringTab />}
        </div>
      </div>
    </div>
  )
}
