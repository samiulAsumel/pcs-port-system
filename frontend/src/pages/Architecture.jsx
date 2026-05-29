import { useState } from 'react'
import { GitBranch, Globe, Shield, Network, Layers, CheckCircle, ArrowDown, ArrowRight } from 'lucide-react'

const T = {
  card:  { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10, boxShadow: '0 1px 3px rgba(0,0,0,0.06)' },
  h2:    { fontSize: 14, fontWeight: 600, color: '#0F172A' },
  label: { fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.07em' },
  muted: { fontSize: 12, color: '#94A3B8' },
  mono:  { fontFamily: "'JetBrains Mono', monospace", fontSize: 12 },
}

const TABS = [
  { id:'overview',   label:'System Overview',    Icon:Layers },
  { id:'arrival',    label:'Pre-Arrival Flow',   Icon:Globe },
  { id:'customs',    label:'Customs Flow',        Icon:Shield },
  { id:'container',  label:'Container Release',  Icon:CheckCircle },
  { id:'network',    label:'Network Topology',   Icon:Network },
  { id:'security',   label:'Security Layers',    Icon:Shield },
]

function TabBar({ tabs, active, onChange }) {
  return (
    <div style={{ display:'flex', borderBottom:'1px solid #E2E8F0', overflowX:'auto', borderRadius:'10px 10px 0 0' }} className="scrollbar-none">
      {tabs.map(({ id, label, Icon }) => {
        const act = active === id
        return (
          <button key={id} onClick={()=>onChange(id)}
            style={{ display:'flex', alignItems:'center', gap:7, padding:'12px 16px', fontSize:13, fontWeight:500, cursor:'pointer', border:'none', background:'transparent',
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

// ─── Diagram primitives ────────────────────────────────────────────────────────
function DiagBox({ title, sub, icon, accent='#64748B', bg='#F8FAFC', children }) {
  return (
    <div style={{ background:bg, border:`1.5px solid ${accent}40`, borderLeft:`3px solid ${accent}`, borderRadius:8, padding:12 }}>
      <div style={{ display:'flex', alignItems:'center', gap:8 }}>
        {icon && <span style={{ fontSize:14 }}>{icon}</span>}
        <p style={{ fontSize:12, fontWeight:700, color:'#0F172A' }}>{title}</p>
      </div>
      {sub && <p style={{ fontSize:11, color:'#64748B', marginTop:4, lineHeight:1.5 }}>{sub}</p>}
      {children}
    </div>
  )
}

function VArrow({ label='' }) {
  return (
    <div style={{ display:'flex', flexDirection:'column', alignItems:'center', gap:2, padding:'6px 0', color:'#94A3B8' }}>
      <div style={{ width:1, height:20, background:'#CBD5E1' }} />
      <ArrowDown style={{ width:14, height:14, color:'#94A3B8' }} />
      {label && <span style={{ fontSize:11, color:'#64748B', fontWeight:500, textAlign:'center' }}>{label}</span>}
    </div>
  )
}

function FlowStep({ step, title, detail, branches=[] }) {
  return (
    <div style={{ maxWidth:560, width:'100%', margin:'0 auto' }}>
      <div style={{ background:'#fff', border:'1px solid #E2E8F0', borderRadius:10, padding:'14px 18px', boxShadow:'0 1px 3px rgba(0,0,0,0.04)' }}>
        <div style={{ display:'flex', alignItems:'center', gap:10, marginBottom:8 }}>
          <div style={{ width:24, height:24, borderRadius:'50%', background:'#1D4ED8', display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}>
            <span style={{ color:'#fff', fontSize:11, fontWeight:800 }}>{step}</span>
          </div>
          <p style={{ fontSize:13, fontWeight:700, color:'#0F172A' }}>{title}</p>
        </div>
        <p style={{ fontSize:12, color:'#475569', lineHeight:1.6, paddingLeft:34 }}>{detail}</p>
        {branches.map(b => (
          <p key={b} style={{ fontSize:11, fontWeight:600, color:'#DC2626', paddingLeft:34, marginTop:6 }}>↳ {b}</p>
        ))}
      </div>
    </div>
  )
}

// ─── System Overview ───────────────────────────────────────────────────────────
function SystemOverviewTab() {
  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16, overflowX:'auto' }}>
      <p style={T.muted}>Full-stack architecture · King Abdulaziz Port (SADAN) · AWS me-south-1 (Bahrain) · Saudi PDPL data residency</p>

      <div style={{ minWidth:680, display:'flex', flexDirection:'column', gap:8, alignItems:'stretch' }}>
        {/* Stakeholders */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:8 }}>
          {['Shipping Lines\nAPI key auth','Freight Forwarders\nJWT / API key','Customs Officers\nJWT portal','Trucking Companies\nREST polling'].map(s=>{
            const [t,sub]=s.split('\n')
            return <DiagBox key={t} title={t} sub={sub} accent="#64748B" bg="#F8FAFC" />
          })}
        </div>

        <VArrow label="HTTPS / TLS 1.3" />

        <DiagBox title="AWS Application Load Balancer" icon="⚖️" accent="#64748B" bg="#F8FAFC"
          sub="SSL termination · WAF (OWASP core rules) · HTTP → HTTPS redirect · ACM certificate · S3 access logs" />

        <VArrow />

        {/* EKS */}
        <div style={{ border:'2px dashed #3B82F6', borderRadius:12, padding:16, background:'#EFF6FF' }}>
          <p style={{ fontSize:12, fontWeight:700, color:'#1D4ED8', marginBottom:10 }}>Amazon EKS (me-south-1) — Namespace: pcs-production</p>
          <div style={{ border:'1px solid #BFDBFE', borderRadius:8, background:'#fff', padding:14 }}>
            <p style={{ fontSize:11, fontWeight:600, color:'#374151', marginBottom:10 }}>
              pcs-api Deployment (FastAPI 0.115) · HPA: min=3, max=10 · Triggers: CPU &gt; 70% OR Memory &gt; 80%
            </p>
            <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:10 }}>
              {['Pod 1 — Node A\nme-south-1a','Pod 2 — Node B\nme-south-1b','Pod 3 — Node C\nme-south-1a'].map(p=>{
                const [h,loc]=p.split('\n')
                return (
                  <div key={h} style={{ background:'#EFF6FF', border:'1px solid #BFDBFE', borderRadius:7, padding:10 }}>
                    <p style={{ fontSize:11, fontWeight:700, color:'#1D4ED8' }}>{h}</p>
                    <p style={{ fontSize:10, color:'#3B82F6', marginTop:2 }}>{loc}</p>
                    <p style={{ fontSize:10, color:'#3B82F6', marginTop:1 }}>250m–1000m CPU · 512Mi–1Gi</p>
                    <p style={{ fontSize:10, color:'#3B82F6' }}>UID=1000 · readOnlyFS</p>
                  </div>
                )
              })}
            </div>
            <p style={{ fontSize:10, color:'#94A3B8', marginTop:10 }}>Rolling update: maxSurge=1, maxUnavailable=0 · Pod anti-affinity across nodes</p>
          </div>
        </div>

        <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:8 }}>
          <VArrow /><VArrow /><VArrow />
        </div>

        {/* Data stores */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:10 }}>
          <DiagBox title="Amazon RDS PostgreSQL 16" icon="🗄️" accent="#3B82F6" bg="#EFF6FF"
            sub="db.t3.large · Multi-AZ · 500 GB gp3 · KMS · Secrets Manager auto-rotation">
            <div style={{ marginTop:8, display:'flex', flexDirection:'column', gap:4 }}>
              <div style={{ background:'#1D4ED8', color:'#fff', fontSize:10, fontWeight:700, padding:'3px 8px', borderRadius:4, fontFamily:'monospace' }}>pcs_core — transactional</div>
              <div style={{ background:'#1D4ED8', color:'#fff', fontSize:10, fontWeight:700, padding:'3px 8px', borderRadius:4, fontFamily:'monospace' }}>pcs_audit — immutable</div>
            </div>
          </DiagBox>
          <DiagBox title="ElastiCache Redis 7" icon="⚡" accent="#EF4444" bg="#FFF1F2"
            sub="cache.t3.medium · TLS + AUTH token · AIS cache · JWT blacklist · rate limits · ZATCA token" />
          <DiagBox title="Amazon MSK Kafka 3.6" icon="📨" accent="#F59E0B" bg="#FEF9C3"
            sub="3 brokers · kafka.m5.large · SASL/SCRAM-512 · Customer KMS · port 9096">
            <div style={{ marginTop:6 }}>
              {['vessel.arrivals','cargo.manifests','customs.declarations','container.releases','gate.events','system.alerts'].map(t=>(
                <p key={t} style={{ fontSize:10, fontFamily:'monospace', color:'#92400E' }}>· {t}</p>
              ))}
            </div>
          </DiagBox>
        </div>

        <VArrow label="NAT Gateway (Elastic IP — whitelisted by ZATCA + AIS providers)" />

        {/* External */}
        <div style={{ display:'grid', gridTemplateColumns:'repeat(3,1fr)', gap:10 }}>
          <DiagBox title="AIS Feed" icon="📡" accent="#10B981" bg="#ECFDF5"
            sub="MarineTraffic / Spire Maritime · REST polling every 15 min · vessel positions, ETAs, headings" />
          <DiagBox title="ZATCA Fasah API" icon="🛃" accent="#10B981" bg="#ECFDF5"
            sub="Saudi Customs Single Window · OAuth2 client_credentials · api.fasah.sa · HMAC-SHA256 webhooks" />
          <DiagBox title="AWS Services" icon="☁️" accent="#10B981" bg="#ECFDF5"
            sub="SES (email) · CloudWatch Logs · Secrets Manager · ECR (images) · S3 (state/logs) · DynamoDB" />
        </div>
      </div>
    </div>
  )
}

// ─── Pre-Arrival Flow ──────────────────────────────────────────────────────────
function ArrivalFlowTab() {
  const steps = [
    { step:1,  title:'Shipping Agent submits vessel call',    detail:'POST /api/v1/vessels/ — { imo_number, eta, draft_arrival, cargo_type, … } via TMS or portal. Authenticated via JWT or API key pcs_{64-hex-chars}.' },
    { step:2,  title:'InputSanitizerMiddleware',              detail:'Validates IMO format and rejects SQL injection patterns. Runs before authentication — no unauthenticated computation allowed.', branches:['Invalid IMO → 400 Bad Request'] },
    { step:3,  title:'JWT / API Key Authentication',         detail:'Token decoded and validated. JTI cross-referenced against Redis blacklist (logout protection). Access token: 60 min TTL, carries user_id + role + stakeholder_id.', branches:['Unauthenticated → 401 Unauthorized'] },
    { step:4,  title:'SlowAPI Rate Limiter',                 detail:'100 req/min per API key, Redis-backed sliding window per stakeholder_id.', branches:['Exceeded → 429 Too Many Requests'] },
    { step:5,  title:'Pydantic v2 Schema Validation',        detail:'VesselCallCreate schema: draft_arrival ≤ berth draft_max · ETD after ETA · IMO exactly 7 digits · ETA at least 24h from now.', branches:['Schema error → 422 Unprocessable Entity'] },
    { step:6,  title:'vessel_service.create_vessel_call()',  detail:'INSERT into vessel_calls (SQLAlchemy async, pcs_core DB). Assigns berth slot, sets status = EXPECTED, returns vessel_call_id.' },
    { step:7,  title:'Kafka: publish vessel.arrivals event', detail:'topic=vessel.arrivals · key=imo_number · value={ event_type: VESSEL_CALL_CREATED, vessel_call_id, imo_number, eta, berth, agent_id }' },
    { step:8,  title:'notification_consumer → SES / SMS',   detail:'Consumes vessel.arrivals event. Dispatches email/SMS to registered stakeholders: "Vessel expected: MSC FATIMA ETA: 2026-05-29 08:00 AST at berth B-12"' },
    { step:9,  title:'Immutable audit record written',       detail:'INSERT into pcs_audit.audit_events — { action: CREATE, resource_type: vessel_call, actor_id, ip_address, timestamp }. Four immutability guards active.' },
    { step:10, title:'AIS polling (every 15 minutes)',       detail:'Fetches vessel positions for EXPECTED / AT_ANCHORAGE vessels. Updates Redis (pcs:ais:position:{imo}, TTL 20 min). ETA deviation > 30 min → Kafka ETA_UPDATED event → Prometheus alert.' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:0, alignItems:'center' }}>
      <p style={{ ...T.muted, marginBottom:16, textAlign:'center', maxWidth:560 }}>
        Vessel pre-arrival notification — from shipping agent submission through validation, database, Kafka event bus, and AIS integration.
      </p>
      {steps.map((s,i) => (
        <div key={s.step} style={{ width:'100%', display:'flex', flexDirection:'column', alignItems:'center' }}>
          <FlowStep {...s} />
          {i < steps.length-1 && <VArrow />}
        </div>
      ))}
    </div>
  )
}

// ─── Customs Flow ──────────────────────────────────────────────────────────────
function CustomsFlowTab() {
  const steps = [
    { step:1,  title:'Freight Forwarder submits cargo manifest', detail:'POST /api/v1/cargo/manifests — { vessel_call_id, items: [{ container_number, hs_code, weight_kg, cargo_type }] }' },
    { step:2,  title:'Pydantic v2 validation',                   detail:'ISO 6346 container number check-digit validation · HS codes 6–10 digits (no dots) · DANGEROUS goods require imdg_class + un_number · REEFER cargo requires reefer_temp_celsius.' },
    { step:3,  title:'CargoManifest INSERT',                     detail:'PCS acceptance: validates total_containers == len(items). Async background task sets status = ACCEPTED.' },
    { step:4,  title:'POST /customs/submit/{manifest_id}',       detail:'Rate limit: 20 req/min per stakeholder_id. Confirms manifest.submission_status == ACCEPTED before proceeding.' },
    { step:5,  title:'Redis idempotency check',                  detail:'GET pcs:zatca:ref:{manifest_id} — EXISTS → return cached ZATCA reference (no duplicate). NOT EXISTS → proceed.', branches:['Duplicate detected → 200 with existing ZATCA reference'] },
    { step:6,  title:'ZATCACustomsService.get_access_token()',   detail:'Redis HIT → cached OAuth2 token returned. MISS → POST /auth/token (client_credentials) to api.fasah.sa. Cache with TTL = expires_in − 60s.' },
    { step:7,  title:'Build ZATCA declaration',                  detail:'{ declarationType, portCode: "SADAN", vesselName, manifestNumber, items: mapped from PCS manifest }' },
    { step:8,  title:'POST api.fasah.sa/api/v1/declarations',    detail:'3 retry attempts with exponential backoff. Response: { referenceNumber: "SADAN-2026-…", statusCode: "03" (PENDING) }' },
    { step:9,  title:'Persist + publish',                        detail:'Redis SET pcs:zatca:ref:{manifest} TTL 30d. UPDATE manifest.customs_status = PENDING. Publish customs.declarations Kafka event. Write audit log.' },
    { step:10, title:'ZATCA webhook callback',                   detail:'POST /api/v1/customs/webhook — HMAC-SHA256 signature verified (constant-time). Status map: "00"=CLEARED, "01"=HELD, "02"=INSPECTION, "03"=PENDING.' },
    { step:11, title:'release_containers()',                     detail:'UPDATE cargo_items SET customs_status = CLEARED. Publish container.releases Kafka event per container. Invalidate Redis pcs:container:{number}.' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:0, alignItems:'center' }}>
      <p style={{ ...T.muted, marginBottom:16, textAlign:'center', maxWidth:560 }}>
        ZATCA Fasah customs clearance — from manifest submission through Saudi Customs Single Window to container release authorization.
      </p>
      {steps.map((s,i) => (
        <div key={s.step} style={{ width:'100%', display:'flex', flexDirection:'column', alignItems:'center' }}>
          <FlowStep {...s} />
          {i < steps.length-1 && <VArrow />}
        </div>
      ))}
    </div>
  )
}

// ─── Container Release ─────────────────────────────────────────────────────────
function ContainerReleaseTab() {
  const lifecycle = [
    { s:'MANIFESTED',          accent:'#64748B', bg:'#F8FAFC', d:'Declared in cargo manifest' },
    { s:'DISCHARGED',          accent:'#3B82F6', bg:'#EFF6FF', d:'Unloaded from vessel at berth' },
    { s:'YARD_IN',             accent:'#3B82F6', bg:'#DBEAFE', d:'Moved to container yard' },
    { s:'CUSTOMS_CLEARED',     accent:'#10B981', bg:'#ECFDF5', d:'ZATCA webhook: statusCode "00"' },
    { s:'AVAILABLE_FOR_PICKUP',accent:'#059669', bg:'#D1FAE5', d:'Duties paid, release order issued' },
    { s:'GATE_OUT',            accent:'#F59E0B', bg:'#FEF9C3', d:'Truck plate + driver recorded' },
    { s:'DELIVERED',           accent:'#94A3B8', bg:'#F8FAFC', d:'Confirmed delivery to consignee' },
  ]
  const steps = [
    { step:1, title:'Kafka consumer reads container.releases', detail:'container_tracking.py: INSERT ContainerEvent { status: CUSTOMS_CLEARED, event_time }. Invalidate Redis pcs:container:{number}.' },
    { step:2, title:'Freight forwarder obtains release order', detail:'Pays duties. Operator records: POST /containers/{n}/status { status: AVAILABLE_FOR_PICKUP, location: "Block C, Row 14, Tier 2" }' },
    { step:3, title:'SMS notification via Unifonic',           detail:'"Container TCKU3953430 ready for pickup at Block C, Row 14, Tier 2. Release order: RO-2026-8821." → consignee.' },
    { step:4, title:'Trucking company polls available',        detail:'GET /containers/available?page=1&size=50 — Returns AVAILABLE_FOR_PICKUP containers. Response cached 120s in Redis.' },
    { step:5, title:'Gate-out recorded',                       detail:'POST { status: GATE_OUT, notes: "Truck: ABC-1234, Driver: Mohamed Al-Rashidi" }. INSERT ContainerEvent. Kafka event published.' },
    { step:6, title:'Delivery confirmed (optional)',           detail:'POST { status: DELIVERED }. Full lifecycle: MANIFESTED → DISCHARGED → YARD_IN → CUSTOMS_CLEARED → AVAILABLE_FOR_PICKUP → GATE_OUT → DELIVERED' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      <div style={{ ...T.card, padding:20 }}>
        <p style={{ ...T.h2, marginBottom:16 }}>Container Status Lifecycle</p>
        <div style={{ display:'flex', flexWrap:'wrap', alignItems:'center', gap:6, marginBottom:16 }}>
          {lifecycle.map(({ s, accent, bg }, i) => (
            <div key={s} style={{ display:'flex', alignItems:'center', gap:6 }}>
              <div style={{ background:bg, border:`1.5px solid ${accent}`, borderRadius:6, padding:'6px 10px', fontSize:10, fontWeight:700, color:accent }}>
                {s}
              </div>
              {i < lifecycle.length-1 && <ArrowRight style={{ width:12, height:12, color:'#CBD5E1', flexShrink:0 }} />}
            </div>
          ))}
        </div>
        <div style={{ display:'grid', gridTemplateColumns:'repeat(4,1fr)', gap:8 }}>
          {lifecycle.map(({ s, accent, bg, d }) => (
            <div key={s} style={{ background:bg, border:`1px solid ${accent}40`, borderLeft:`3px solid ${accent}`, borderRadius:7, padding:10 }}>
              <p style={{ fontSize:10, fontWeight:700, color:accent }}>{s}</p>
              <p style={{ fontSize:10, color:'#64748B', marginTop:4, lineHeight:1.4 }}>{d}</p>
            </div>
          ))}
        </div>
      </div>
      <div style={{ display:'flex', flexDirection:'column', gap:0, alignItems:'center' }}>
        {steps.map((s,i)=>(
          <div key={s.step} style={{ width:'100%', display:'flex', flexDirection:'column', alignItems:'center' }}>
            <FlowStep {...s} />
            {i < steps.length-1 && <VArrow />}
          </div>
        ))}
      </div>
    </div>
  )
}

// ─── Network Topology ──────────────────────────────────────────────────────────
function NetworkTab() {
  const subnetGroups = [
    { type:'Public Subnets',   note:'ALB only · Internet Gateway',          accent:'#F59E0B', bg:'#FEF9C3',
      subs: [{cidr:'10.0.1.0/24',az:'me-south-1a',role:'ALB only · Internet Gateway'},{cidr:'10.0.2.0/24',az:'me-south-1b',role:'NAT Gateway (Elastic IP) · AIS + ZATCA egress'}] },
    { type:'Private Subnets',  note:'EKS worker nodes — no direct inbound', accent:'#3B82F6', bg:'#EFF6FF',
      subs: [{cidr:'10.0.10.0/24',az:'me-south-1a',role:'EKS worker nodes · FastAPI pods'},{cidr:'10.0.20.0/24',az:'me-south-1b',role:'EKS worker nodes · FastAPI pods'}] },
    { type:'Database Subnets', note:'No internet route · fully isolated',   accent:'#10B981', bg:'#ECFDF5',
      subs: [{cidr:'10.0.30.0/24',az:'me-south-1a',role:'RDS primary · Multi-AZ'},{cidr:'10.0.40.0/24',az:'me-south-1b',role:'RDS standby (Multi-AZ failover)'}] },
    { type:'Kafka Subnet',     note:'Created by kafka module (not vpc)',     accent:'#EF4444', bg:'#FFF1F2',
      subs: [{cidr:'10.0.50.0/24',az:'me-south-1a',role:'3rd MSK broker — AZ-A reused (me-south-1 has only 2 AZs)'}] },
  ]
  const sgs = [
    { name:'alb-sg',   in:'80, 443 from 0.0.0.0/0',              out:'8000 → app-sg only',                   accent:'#F59E0B' },
    { name:'app-sg',   in:'8000 from alb-sg only',                out:'5432/6379/9096 to db/redis/kafka SGs', accent:'#3B82F6' },
    { name:'rds-sg',   in:'5432 from app-sg only',                out:'none (no outbound rules)',             accent:'#10B981' },
    { name:'redis-sg', in:'6379 from app-sg only',                out:'none',                                accent:'#EF4444' },
    { name:'kafka-sg', in:'9096 (SASL/TLS) from app-sg only',     out:'none',                                accent:'#8B5CF6' },
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:16 }}>
      <p style={T.muted}>VPC: 10.0.0.0/16 · Region: me-south-1 (Bahrain) · 2 Availability Zones: me-south-1a and me-south-1b</p>

      <div style={{ ...T.card, padding:20 }}>
        <p style={{ ...T.h2, marginBottom:4 }}>VPC Subnet Layout</p>
        <p style={{ ...T.muted, marginBottom:16 }}>7 subnets across 2 AZs — designed for Saudi PDPL data residency compliance</p>
        <div style={{ border:'1.5px dashed #CBD5E1', borderRadius:12, padding:16, background:'#FAFAFA' }}>
          <p style={{ fontSize:11, fontWeight:700, color:'#374151', marginBottom:12 }}>VPC: 10.0.0.0/16</p>
          <div style={{ display:'flex', flexDirection:'column', gap:10 }}>
            {subnetGroups.map(({ type, note, accent, bg, subs }) => (
              <div key={type} style={{ background:bg, border:`1.5px solid ${accent}50`, borderRadius:8, padding:12 }}>
                <p style={{ fontSize:12, fontWeight:700, color:accent, marginBottom:8 }}>{type} <span style={{ fontWeight:400, color:'#64748B', fontSize:11 }}>— {note}</span></p>
                <div style={{ display:'grid', gridTemplateColumns:'repeat(2,1fr)', gap:8 }}>
                  {subs.map(s => (
                    <div key={s.cidr} style={{ background:'#fff', border:`1px solid ${accent}40`, borderRadius:6, padding:10 }}>
                      <p style={{ fontFamily:'monospace', fontWeight:700, fontSize:12, color:'#0F172A' }}>{s.cidr}</p>
                      <p style={{ fontSize:10, color:'#94A3B8', marginTop:2 }}>{s.az}</p>
                      <p style={{ fontSize:11, color:'#475569', marginTop:4, fontWeight:500 }}>{s.role}</p>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
        <div style={{ marginTop:12, padding:12, background:'#EFF6FF', border:'1px solid #BFDBFE', borderRadius:8 }}>
          <p style={{ fontSize:12, fontWeight:700, color:'#1D4ED8' }}>Why AZ-A appears twice for Kafka</p>
          <p style={{ fontSize:12, color:'#3B82F6', marginTop:4, lineHeight:1.5 }}>me-south-1 has only 2 availability zones. MSK requires 3 unique subnet IDs for 3 brokers. The kafka Terraform module creates 10.0.50.0/24 in AZ-A alongside the existing private subnet 10.0.10.0/24 — AZ-A used intentionally twice.</p>
        </div>
      </div>

      <div style={{ ...T.card, padding:20 }}>
        <p style={{ ...T.h2, marginBottom:4 }}>Security Groups</p>
        <p style={{ ...T.muted, marginBottom:16 }}>Strict least-privilege — no 0.0.0.0/0 on internal security groups</p>
        <div style={{ display:'flex', flexDirection:'column', gap:8 }}>
          {sgs.map(({ name, in:inbound, out, accent }) => (
            <div key={name} style={{ display:'flex', gap:16, padding:'12px 14px', background:'#FAFAFA', border:`1px solid ${accent}30`, borderLeft:`3px solid ${accent}`, borderRadius:8, alignItems:'flex-start' }}>
              <p style={{ fontFamily:'monospace', fontWeight:700, fontSize:13, color:'#0F172A', width:88, flexShrink:0 }}>{name}</p>
              <div style={{ flex:1, display:'grid', gridTemplateColumns:'1fr 1fr', gap:8 }}>
                <div><p style={{ fontSize:10, fontWeight:700, color:'#94A3B8', textTransform:'uppercase', letterSpacing:'0.06em' }}>↓ Inbound</p><p style={{ fontSize:12, color:'#374151', marginTop:3 }}>{inbound}</p></div>
                <div><p style={{ fontSize:10, fontWeight:700, color:'#94A3B8', textTransform:'uppercase', letterSpacing:'0.06em' }}>↑ Outbound</p><p style={{ fontSize:12, color:'#374151', marginTop:3 }}>{out}</p></div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

// ─── Security Layers ───────────────────────────────────────────────────────────
function SecurityTab() {
  const layers = [
    { num:1, title:'Network Layer', accent:'#3B82F6', items:[
      'WAF on ALB — OWASP core rule set, rate-based IP throttling rules',
      'Security groups — strict least-privilege (no 0.0.0.0/0 on internal SGs)',
      'Private subnets — app servers have no direct internet inbound path',
      'NAT Gateway — single egress point, static IP whitelisted by ZATCA + AIS providers',
      'All inter-service traffic encrypted: RDS SSL, Redis TLS, Kafka SASL/SCRAM-512',
    ]},
    { num:2, title:'Application Middleware (executed in order)', accent:'#64748B', items:[
      '1. SlowAPIMiddleware — rate limiting (5/60/100/20 req/min per endpoint class)',
      '2. CORSMiddleware — explicit origin + method allowlist only',
      '3. SecurityHeadersMiddleware — HSTS, CSP, X-Frame-Options, X-Content-Type-Options',
      '4. InputSanitizerMiddleware — SQL injection patterns, ISO 6346/IMO number format',
      '5. RequestIDMiddleware — X-Request-ID for full distributed request tracing',
      '6. Pydantic v2 validation — schema-level input sanitization per endpoint',
      '7. JWT / API Key auth — every route except /health readiness probes',
      '8. RBAC — role-based endpoint access control',
    ]},
    { num:3, title:'Authentication', accent:'#F59E0B', items:[
      'JWT (HMAC-SHA256): access=60 min, refresh=7 days · type claim prevents cross-use',
      'JTI blacklist: Redis SET per JTI on logout (TTL = access token TTL, auto-expires)',
      'API Key: pcs_ prefix, 64 hex chars · SHA-256 hash only stored in Redis (plain key never stored)',
      'Account lockout: 5 consecutive failures → 15 min lockout (Redis-backed per username)',
      'Dual-key JWT rotation: SECRET_KEY + SECRET_KEY_PREVIOUS → zero session disruption',
    ]},
    { num:4, title:'Immutable Audit Log — 4 Guards', accent:'#EF4444', items:[
      'Guard A: PostgreSQL trigger — BEFORE UPDATE OR DELETE → RAISE EXCEPTION (database-enforced)',
      'Guard B: INSERT-only DB role — pcs_audit_writer: no UPDATE / DELETE / TRUNCATE granted',
      'Guard C: SQLAlchemy ORM event listener — before_update hook → RuntimeError raised',
      'Guard D: Row Level Security — INSERT-only policy, no SELECT/UPDATE/DELETE for writer role',
      'Separate RDS database: pcs_audit · 7-year retention per Saudi regulatory requirement',
    ]},
    { num:5, title:'Secrets Management', accent:'#10B981', items:[
      'All secrets in AWS Secrets Manager — never in .env files, code, git history, or CI environment variables',
      'pcs/production/database-url → 30-day Lambda auto-rotation',
      'pcs/production/jwt-secret-key → 90-day dual-key rotation (zero session disruption window)',
      'AmazonMSK_pcs-kafka-credentials → 90-day Lambda rotation (prefix required by MSK service)',
      'pcs/production/zatca-credentials → 180-day manual + CloudWatch expiry notification alert',
    ]},
  ]

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:12 }}>
      <p style={T.muted}>Defence-in-Depth architecture — 5 independent security layers from network perimeter to secrets management.</p>
      {layers.map(({ num, title, accent, items }) => (
        <div key={num} style={{ border:`1px solid ${accent}30`, borderRadius:10, overflow:'hidden' }}>
          <div style={{ background:accent, padding:'12px 20px', display:'flex', alignItems:'center', gap:12 }}>
            <div style={{ width:26, height:26, borderRadius:'50%', background:'rgba(255,255,255,0.2)', display:'flex', alignItems:'center', justifyContent:'center' }}>
              <span style={{ color:'#fff', fontSize:13, fontWeight:800 }}>{num}</span>
            </div>
            <p style={{ fontSize:13, fontWeight:700, color:'#fff' }}>{title}</p>
          </div>
          <div style={{ background:`${accent}08`, padding:'14px 20px', display:'grid', gridTemplateColumns:'1fr 1fr', gap:8 }}>
            {items.map(item => (
              <div key={item} style={{ display:'flex', alignItems:'flex-start', gap:8 }}>
                <div style={{ width:5, height:5, borderRadius:'50%', background:accent, marginTop:6, flexShrink:0 }} />
                <p style={{ fontSize:12, color:'#374151', lineHeight:1.5 }}>{item}</p>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

// ─── Page ─────────────────────────────────────────────────────────────────────
export default function Architecture() {
  const [activeTab, setActiveTab] = useState('overview')

  return (
    <div style={{ display:'flex', flexDirection:'column', gap:20 }}>
      <div>
        <h1 style={{ fontSize:22, fontWeight:700, color:'#0F172A', letterSpacing:'-0.025em' }}>Architecture &amp; Data Flows</h1>
        <p style={{ fontSize:13, color:'#64748B', marginTop:4 }}>FastAPI · PostgreSQL · Kafka · Redis · EKS · Terraform · AWS me-south-1 (Bahrain)</p>
      </div>

      <div style={{ ...T.card, overflow:'hidden' }}>
        <TabBar tabs={TABS} active={activeTab} onChange={setActiveTab} />
        <div style={{ padding:20 }}>
          {activeTab==='overview'   && <SystemOverviewTab />}
          {activeTab==='arrival'    && <ArrivalFlowTab />}
          {activeTab==='customs'    && <CustomsFlowTab />}
          {activeTab==='container'  && <ContainerReleaseTab />}
          {activeTab==='network'    && <NetworkTab />}
          {activeTab==='security'   && <SecurityTab />}
        </div>
      </div>
    </div>
  )
}
