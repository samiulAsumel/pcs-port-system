import { useState } from 'react'
import {
  CheckCircle, Database, Zap, ShieldCheck, RefreshCw, Box, Server,
  Lock, Clock, ChevronDown, ChevronUp, ArrowLeftRight, LayoutDashboard,
  ClipboardList, AlertOctagon, Shield, CheckSquare, Square,
} from 'lucide-react'
import {
  AreaChart, Area, BarChart, Bar, LineChart, Line,
  XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
  ReferenceLine, Legend,
} from 'recharts'

// ─── Design tokens ─────────────────────────────────────────────────────────────
const T = {
  card:  { background: '#fff', border: '1px solid #E2E8F0', borderRadius: 10, boxShadow: '0 1px 3px rgba(0,0,0,0.06)' },
  h2:    { fontSize: 14, fontWeight: 600, color: '#0F172A' },
  label: { fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.07em' },
  muted: { fontSize: 12, color: '#94A3B8' },
  mono:  { fontFamily: "'JetBrains Mono', monospace", fontSize: 12 },
}

const PAL = {
  ok:      { bg: '#ECFDF5', text: '#065F46', border: '#A7F3D0', dot: '#10B981' },
  warning: { bg: '#FEF9C3', text: '#92400E', border: '#FDE68A', dot: '#F59E0B' },
  critical:{ bg: '#FFF1F2', text: '#9F1239', border: '#FECDD3', dot: '#EF4444' },
  info:    { bg: '#EFF6FF', text: '#1D4ED8', border: '#BFDBFE', dot: '#3B82F6' },
  neutral: { bg: '#F8FAFC', text: '#64748B', border: '#E2E8F0', dot: '#94A3B8' },
}

function StatusPill({ kind = 'ok', label }) {
  const p = PAL[kind]
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: 5,
      background: p.bg, color: p.text, border: `1px solid ${p.border}`,
      fontSize: 11, fontWeight: 600, padding: '3px 10px', borderRadius: 20,
    }}>
      <span style={{ width: 6, height: 6, borderRadius: '50%', background: p.dot, flexShrink: 0 }} />
      {label}
    </span>
  )
}

const TABS = [
  { id: 'overview',   label: 'Overview',          Icon: LayoutDashboard },
  { id: 'rds',        label: 'RDS Snapshots',     Icon: Database },
  { id: 'kafka',      label: 'Kafka Replication', Icon: Zap },
  { id: 'runbook',    label: 'DR Runbook',        Icon: ClipboardList },
  { id: 'compliance', label: 'Compliance',        Icon: ShieldCheck },
]

function TabBar({ tabs, active, onChange }) {
  return (
    <div style={{ display: 'flex', borderBottom: '1px solid #E2E8F0', background: '#fff', borderRadius: '10px 10px 0 0', overflowX: 'auto' }} className="scrollbar-none">
      {tabs.map(({ id, label, Icon }) => {
        const act = active === id
        return (
          <button key={id} onClick={() => onChange(id)}
            style={{ display: 'flex', alignItems: 'center', gap: 7, padding: '12px 18px', fontSize: 13, fontWeight: 500, cursor: 'pointer', border: 'none', background: 'transparent',
              borderBottom: act ? '2px solid #3B82F6' : '2px solid transparent',
              color: act ? '#3B82F6' : '#64748B', whiteSpace: 'nowrap', transition: 'all 0.15s',
            }}>
            <Icon style={{ width: 14, height: 14 }} />{label}
          </button>
        )
      })}
    </div>
  )
}

const TH = ({ c }) => <th style={{ padding: '10px 16px', textAlign: 'left', fontSize: 11, fontWeight: 600, color: '#94A3B8', textTransform: 'uppercase', letterSpacing: '0.06em', whiteSpace: 'nowrap', background: '#FAFAFA', borderBottom: '1px solid #F1F5F9' }}>{c}</th>
const TD = ({ c, mono }) => <td style={{ padding: '11px 16px', fontSize: 13, color: '#374151', ...(mono ? { fontFamily: 'monospace', fontSize: 12 } : {}) }}>{c}</td>

// ─── Tab: Overview ─────────────────────────────────────────────────────────────
const rpoData = [
  { t: '00:00', rpo: 2 }, { t: '01:00', rpo: 3 }, { t: '02:00', rpo: 2 }, { t: '03:00', rpo: 2 },
  { t: '04:00', rpo: 3 }, { t: '05:00', rpo: 4 }, { t: '06:00', rpo: 3 }, { t: '07:00', rpo: 2 },
  { t: '08:00', rpo: 2 }, { t: '09:00', rpo: 3 }, { t: '10:00', rpo: 4 }, { t: '11:00', rpo: 5 },
  { t: '12:00', rpo: 4 }, { t: '13:00', rpo: 3 }, { t: '14:00', rpo: 3 }, { t: '15:00', rpo: 4 },
  { t: '16:00', rpo: 3 }, { t: '17:00', rpo: 2 }, { t: '18:00', rpo: 3 }, { t: '19:00', rpo: 2 },
  { t: '20:00', rpo: 2 }, { t: '21:00', rpo: 3 }, { t: '22:00', rpo: 2 }, { t: '23:00', rpo: 3 },
]

const JOBS = [
  { id: 'bkp-9f2a1c', resource: 'rds/pcs-core',     type: 'Automated snapshot',  started: '04:00:02',       duration: '6m 14s', size: '487 GB',   status: 'ok',      label: 'Completed' },
  { id: 'bkp-9f2a1d', resource: 'rds/pcs-audit',    type: 'Automated snapshot',  started: '04:06:20',       duration: '9m 02s', size: '1.21 TB',  status: 'ok',      label: 'Completed' },
  { id: 'bkp-8e1b77', resource: 'redis/pcs-cache',  type: 'RDB backup',          started: '00:00:00',       duration: '41s',    size: '1.8 GB',   status: 'ok',      label: 'Completed' },
  { id: 'bkp-8e1b40', resource: 's3/tfstate',       type: 'Version + lifecycle', started: '03:48:11',       duration: '2s',     size: '142 KB',   status: 'ok',      label: 'Completed' },
  { id: 'bkp-7c0a09', resource: 'rds/pcs-core',     type: 'PITR WAL archive',    started: 'continuous',     duration: '—',      size: 'streaming',status: 'info',    label: 'Active' },
  { id: 'bkp-6b9f55', resource: 'redis/pcs-cache',  type: 'RDB backup',          started: '(prev) 00:00',   duration: '38s',    size: '1.7 GB',   status: 'ok',      label: 'Completed' },
  { id: 'bkp-6b9f12', resource: 'rds/pcs-core',     type: 'Manual snapshot',     started: '(prev) 18:22',   duration: '7m 51s', size: '486 GB',   status: 'ok',      label: 'Completed' },
  { id: 'bkp-5a8e90', resource: 'kafka/cross-region',type: 'MM2 sync',           started: '—',              duration: '—',      size: '—',        status: 'warning', label: 'Not Configured' },
]

function OverviewTab() {
  const hero = [
    { label: 'Last Full Backup', value: '✓ 2h ago',   sub: '2026-05-29 04:00 +03',       Icon: CheckCircle, kind: 'ok' },
    { label: 'RPO',              value: '< 5 min',     sub: 'PITR continuous WAL archive', Icon: Shield,      kind: 'ok' },
    { label: 'RTO',              value: '< 30 min',    sub: 'Last drill: 22 min achieved', Icon: Clock,       kind: 'ok' },
  ]

  const services = [
    { name: 'RDS PostgreSQL 16',   Icon: Database,  last: '2h ago (04:00 +03)', size: '487 GB',     detail: 'Automated snapshot · Multi-AZ · KMS aws/rds',      snap: 'rds:pcs-core-auto-2026-05-29-04',    status: 'ok',      slabel: 'OK' },
    { name: 'ElastiCache Redis 7', Icon: RefreshCw, last: '6h ago (00:00 +03)', size: '1.8 GB',     detail: 'Daily RDB snapshot · 5-day retention · TLS',        snap: 'redis:pcs-cache-rdb-2026-05-29-00',  status: 'ok',      slabel: 'OK' },
    { name: 'S3 Terraform State',  Icon: Box,       last: '11 min ago',          size: '142 KB (38v)',detail: 'Versioned · SSE-KMS · CRR not yet enabled',         snap: 's3:pcs-tf-state/v38',                status: 'warning', slabel: 'CRR Pending' },
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>

      {/* Hero KPI band */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 12 }}>
        {hero.map(({ label, value, sub, Icon: Ic, kind }) => {
          const p = PAL[kind]
          return (
            <div key={label} style={{ ...T.card, padding: 18, display: 'flex', gap: 14, alignItems: 'flex-start' }}>
              <div style={{ width: 40, height: 40, background: `${p.dot}18`, borderRadius: 10, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                <Ic style={{ width: 18, height: 18, color: p.dot }} />
              </div>
              <div style={{ flex: 1 }}>
                <p style={T.label}>{label}</p>
                <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 20, fontWeight: 700, color: '#0F172A', marginTop: 4, letterSpacing: '-0.02em' }}>{value}</p>
                <p style={{ fontSize: 11, color: '#94A3B8', marginTop: 4 }}>{sub}</p>
              </div>
            </div>
          )
        })}
      </div>

      {/* Service backup cards */}
      <div>
        <p style={{ ...T.label, marginBottom: 12 }}>Service Backup Status</p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 12 }}>
          {services.map(({ name, Icon: Ic, last, size, detail, snap, status, slabel }) => {
            const p = PAL[status]
            return (
              <div key={name} style={{ ...T.card, padding: 16, borderLeft: `3px solid ${p.dot}` }}>
                <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
                  <div style={{ width: 36, height: 36, background: `${p.dot}18`, borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                    <Ic style={{ width: 16, height: 16, color: p.dot }} />
                  </div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <p style={{ fontSize: 13, fontWeight: 600, color: '#0F172A' }}>{name}</p>
                      <StatusPill kind={status} label={slabel} />
                    </div>
                    <p style={{ fontSize: 11, color: '#94A3B8', marginTop: 2 }}>Last: {last} · {size}</p>
                    <p style={{ fontSize: 12, color: '#475569', marginTop: 6 }}>{detail}</p>
                    <p style={{ ...T.mono, color: '#94A3B8', marginTop: 8, fontSize: 10 }}>{snap}</p>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* Bottom: jobs table + RPO chart */}
      <div style={{ display: 'grid', gridTemplateColumns: '1.4fr 1fr', gap: 16 }}>
        <div style={{ ...T.card, overflow: 'hidden' }}>
          <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
            <p style={T.h2}>Recent Backup Jobs</p>
            <p style={T.muted}>Last 24 hours · me-south-1</p>
          </div>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead><tr>{['Job ID', 'Resource', 'Type', 'Started (+03)', 'Duration', 'Size', 'Status'].map(h => <TH key={h} c={h} />)}</tr></thead>
            <tbody>
              {JOBS.map((j, i) => (
                <tr key={j.id} style={{ borderBottom: i < JOBS.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
                  <TD c={<span style={{ fontFamily: 'monospace', fontWeight: 700, fontSize: 11, color: '#3B82F6' }}>{j.id}</span>} />
                  <TD c={<span style={T.mono}>{j.resource}</span>} />
                  <TD c={j.type} />
                  <TD c={<span style={T.mono}>{j.started}</span>} />
                  <TD c={<span style={T.mono}>{j.duration}</span>} />
                  <TD c={<span style={T.mono}>{j.size}</span>} />
                  <TD c={<StatusPill kind={j.status} label={j.label} />} />
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 4 }}>Recovery Point Coverage — 24h</p>
          <p style={{ ...T.muted, marginBottom: 20 }}>Continuous WAL + hourly checkpoints · amber = SLA boundary</p>
          <ResponsiveContainer width="100%" height={200}>
            <AreaChart data={rpoData} margin={{ top: 4, right: 0, bottom: 0, left: -20 }}>
              <defs>
                <linearGradient id="rpoGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%"  stopColor="#3B82F6" stopOpacity={0.3} />
                  <stop offset="95%" stopColor="#3B82F6" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
              <XAxis dataKey="t" tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} interval={5} />
              <YAxis domain={[0, 10]} ticks={[0, 5, 10]} tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
              <Tooltip contentStyle={{ background: '#1E293B', border: '1px solid #334155', borderRadius: 6, fontSize: 12, color: '#F0F6FF' }} formatter={v => [`${v} min`, 'RPO gap']} />
              <ReferenceLine y={5} stroke="#F59E0B" strokeDasharray="4 4" label={{ value: 'SLA 5m', position: 'insideTopRight', fill: '#92400E', fontSize: 10 }} />
              <Area type="monotone" dataKey="rpo" stroke="#3B82F6" fill="url(#rpoGrad)" strokeWidth={2} name="RPO gap (min)" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}

// ─── Tab: RDS Snapshots ────────────────────────────────────────────────────────
const snapBarData = [
  { d: 'May 23', core: 486, audit: 1180 },
  { d: 'May 24', core: 486, audit: 1185 },
  { d: 'May 25', core: 486, audit: 1190 },
  { d: 'May 26', core: 487, audit: 1195 },
  { d: 'May 27', core: 487, audit: 1200 },
  { d: 'May 28', core: 486, audit: 1205 },
  { d: 'May 29', core: 487, audit: 1210 },
]

const MANUAL_SNAPS = [
  { id: 'pcs-core-pre-deploy-w6',  db: 'pcs_core',  created: '2026-05-28 18:22', size: '486 GB',  kms: 'alias/aws/rds',        status: 'ok',   slabel: 'Available' },
  { id: 'pcs-audit-q2-archive',    db: 'pcs_audit', created: '2026-05-15 02:00', size: '1.18 TB', kms: 'alias/pcs-audit-key',  status: 'ok',   slabel: 'Available' },
  { id: 'pcs-core-pre-schema-mig', db: 'pcs_core',  created: '2026-05-10 23:40', size: '472 GB',  kms: 'alias/aws/rds',        status: 'ok',   slabel: 'Available' },
  { id: 'pcs-core-manual-test',    db: 'pcs_core',  created: '2026-04-30 11:05', size: '468 GB',  kms: 'alias/aws/rds',        status: 'info', slabel: 'Creating' },
]

function RDSTab() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', gap: 12 }}>
        {[['Automated Backups', '7-day retention'], ['PITR Granularity', '5 min'], ['Latest Snapshot', '2h 14m ago'], ['Snapshot Storage', '1.71 TB']].map(([k, v]) => (
          <div key={k} style={{ ...T.card, padding: 14 }}>
            <p style={T.label}>{k}</p>
            <p style={{ ...T.mono, fontSize: 15, fontWeight: 700, color: '#0F172A', marginTop: 6 }}>{v}</p>
          </div>
        ))}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        {/* PITR config */}
        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 16 }}>Point-in-Time Recovery (PITR)</p>
          {[
            ['Backup window',         '01:00–03:00 +03 (low-traffic)', null],
            ['Retention period',      '7 days',                        null],
            ['Earliest restore point','2026-05-22 01:04 +03',          null],
            ['Latest restorable time','now − ~5 min',                  null],
            ['WAL archiving',         'Continuous → S3',               'ok'],
          ].map(([k, v, pill]) => (
            <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '9px 0', borderBottom: '1px solid #F8FAFC' }}>
              <p style={{ fontSize: 12, color: '#64748B', fontWeight: 500 }}>{k}</p>
              {pill ? <StatusPill kind={pill} label={v} /> : <p style={{ ...T.mono, color: '#374151' }}>{v}</p>}
            </div>
          ))}
          <div style={{ marginTop: 12, padding: 12, background: '#FEF9C3', border: '1px solid #FDE68A', borderRadius: 8 }}>
            <p style={{ fontSize: 12, fontWeight: 600, color: '#92400E' }}>deletion_protection = true</p>
            <p style={{ fontSize: 11, color: '#92400E', marginTop: 4, lineHeight: 1.5 }}>
              Terraform-managed. To restore or delete, set <code>deletion_protection = false</code> in <code>rds/main.tf</code> and apply first. Guards against accidental teardown.
            </p>
          </div>
        </div>

        {/* Multi-AZ failover */}
        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 16 }}>Multi-AZ Failover</p>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr auto 1fr', gap: 8, alignItems: 'center', marginBottom: 20 }}>
            <div style={{ padding: 14, background: '#ECFDF5', border: '1px solid #A7F3D0', borderRadius: 8, textAlign: 'center' }}>
              <p style={{ fontSize: 11, fontWeight: 700, color: '#065F46' }}>PRIMARY</p>
              <p style={{ ...T.mono, fontSize: 13, fontWeight: 700, color: '#0F172A', marginTop: 4 }}>me-south-1a</p>
              <p style={{ fontSize: 10, color: '#64748B', marginTop: 4, marginBottom: 8 }}>db.t3.large · writer</p>
              <StatusPill kind="ok" label="ACTIVE" />
            </div>
            <ArrowLeftRight style={{ width: 20, height: 20, color: '#CBD5E1' }} />
            <div style={{ padding: 14, background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 8, textAlign: 'center' }}>
              <p style={{ fontSize: 11, fontWeight: 700, color: '#1D4ED8' }}>STANDBY</p>
              <p style={{ ...T.mono, fontSize: 13, fontWeight: 700, color: '#0F172A', marginTop: 4 }}>me-south-1b</p>
              <p style={{ fontSize: 10, color: '#64748B', marginTop: 4, marginBottom: 8 }}>synchronous replica</p>
              <StatusPill kind="info" label="SYNCED" />
            </div>
          </div>
          {[
            ['Replica lag',       '0.8 s',             'metric-ok'],
            ['Failover type',     'Automatic (~60–120s)', 'plain'],
            ['Last failover test','2026-04-15',         'warn-date'],
          ].map(([k, v, mode]) => (
            <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '9px 0', borderBottom: '1px solid #F8FAFC' }}>
              <p style={{ fontSize: 12, color: '#64748B', fontWeight: 500 }}>{k}</p>
              {mode === 'metric-ok' && <p style={{ ...T.mono, color: '#10B981', fontWeight: 700 }}>{v}</p>}
              {mode === 'plain'    && <p style={{ ...T.mono, color: '#374151' }}>{v}</p>}
              {mode === 'warn-date'&& (
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <p style={{ ...T.mono, color: '#374151' }}>{v}</p>
                  <StatusPill kind="warning" label="Test overdue" />
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* 7-day snapshot chart */}
      <div style={{ ...T.card, padding: 20 }}>
        <p style={{ ...T.h2, marginBottom: 4 }}>Automated Snapshots — Last 7 Days</p>
        <p style={{ ...T.muted, marginBottom: 20 }}>Daily 01:00 +03 · pcs_core + pcs_audit · size in GB</p>
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={snapBarData} margin={{ top: 0, right: 0, bottom: 0, left: -20 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" vertical={false} />
            <XAxis dataKey="d" tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
            <YAxis tick={{ fontSize: 10, fill: '#94A3B8' }} tickLine={false} axisLine={false} />
            <Tooltip contentStyle={{ background: '#1E293B', border: '1px solid #334155', borderRadius: 6, fontSize: 12, color: '#F0F6FF' }} formatter={(v, n) => [`${v} GB`, n]} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            <Bar dataKey="core"  name="pcs_core"  stackId="a" fill="#3B82F6" maxBarSize={40} />
            <Bar dataKey="audit" name="pcs_audit" stackId="a" fill="#8B5CF6" radius={[4, 4, 0, 0]} maxBarSize={40} />
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Manual snapshots table */}
      <div style={{ ...T.card, overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
          <p style={T.h2}>Manual Snapshots</p>
          <p style={T.muted}>On-demand · retained until explicitly deleted</p>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead><tr>{['Snapshot ID', 'Database', 'Created (+03)', 'Size', 'Encrypted (KMS)', 'Status', 'Action'].map(h => <TH key={h} c={h} />)}</tr></thead>
          <tbody>
            {MANUAL_SNAPS.map((s, i) => (
              <tr key={s.id} style={{ borderBottom: i < MANUAL_SNAPS.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
                <TD c={<span style={{ fontFamily: 'monospace', fontWeight: 700, fontSize: 11, color: '#3B82F6' }}>{s.id}</span>} />
                <TD c={<span style={T.mono}>{s.db}</span>} />
                <TD c={<span style={T.mono}>{s.created}</span>} />
                <TD c={<span style={T.mono}>{s.size}</span>} />
                <TD c={<span style={{ display: 'flex', alignItems: 'center', gap: 5 }}><Lock style={{ width: 12, height: 12, color: '#10B981' }} /><span style={{ ...T.mono, fontSize: 11 }}>{s.kms}</span></span>} />
                <TD c={<StatusPill kind={s.status} label={s.slabel} />} />
                <TD c={
                  <button disabled={s.status !== 'ok'}
                    style={{ border: '1px solid #E2E8F0', borderRadius: 6, padding: '4px 12px', fontSize: 12, color: s.status === 'ok' ? '#3B82F6' : '#CBD5E1', background: 'transparent', cursor: s.status === 'ok' ? 'pointer' : 'default' }}>
                    Restore
                  </button>
                } />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─── Tab: Kafka Replication ────────────────────────────────────────────────────
const LAG_GROUPS = [
  { name: 'pcs-vessel-ingest',       topic: 'vessel.arrivals',      lag: 4,   data: [12,9,8,7,6,5,5,4,4,4,4,4,4,4,4] },
  { name: 'pcs-manifest-processor',  topic: 'cargo.manifests',      lag: 31,  data: [18,22,24,28,30,31,29,28,30,31,31,30,31,31,31] },
  { name: 'pcs-customs-zatca',       topic: 'customs.declarations', lag: 0,   data: [2,1,0,0,0,0,0,0,0,0,0,0,0,0,0] },
  { name: 'pcs-container-cache-inv', topic: 'container.releases',   lag: 7,   data: [10,8,8,7,7,7,7,6,7,7,7,7,7,7,7] },
  { name: 'pcs-gate-stream',         topic: 'gate.events',          lag: 118, data: [40,55,70,80,90,100,108,112,115,116,117,118,118,118,118] },
]

const TOPICS_KAFKA = [
  { name: 'vessel.arrivals',      parts: 12, rf: 3, isr: 3, ur: 0, offline: 0 },
  { name: 'cargo.manifests',      parts: 24, rf: 3, isr: 3, ur: 0, offline: 0 },
  { name: 'customs.declarations', parts: 8,  rf: 3, isr: 3, ur: 0, offline: 0 },
  { name: 'container.releases',   parts: 8,  rf: 3, isr: 3, ur: 0, offline: 0 },
  { name: 'gate.events',          parts: 12, rf: 3, isr: 3, ur: 0, offline: 0 },
  { name: 'system.alerts',        parts: 4,  rf: 3, isr: 3, ur: 0, offline: 0 },
]

function lagColor(v) { return v < 50 ? '#10B981' : v < 200 ? '#F59E0B' : '#EF4444' }

function KafkaTab() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', gap: 12 }}>
        {[['Brokers', '3 × m5.large'], ['Default RF', '3'], ['Min ISR', '2'], ['Under-Replicated', '0']].map(([k, v]) => (
          <div key={k} style={{ ...T.card, padding: 14 }}>
            <p style={T.label}>{k}</p>
            <p style={{ ...T.mono, fontSize: 15, fontWeight: 700, color: '#0F172A', marginTop: 6 }}>{v}</p>
          </div>
        ))}
      </div>

      {/* Broker health grid */}
      <div>
        <p style={{ ...T.label, marginBottom: 12 }}>Broker Health</p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 12 }}>
          {[
            { id: 'broker-1', az: 'me-south-1a',               role: 'Leader (Controller)', parts: 22, disk: 28 },
            { id: 'broker-2', az: 'me-south-1b',               role: 'Follower',            parts: 22, disk: 26 },
            { id: 'broker-3', az: 'me-south-1a (10.0.50.0/24)',role: 'Follower',            parts: 24, disk: 30 },
          ].map(({ id, az, role, parts, disk }) => (
            <div key={id} style={{ ...T.card, padding: 16 }}>
              <div style={{ display: 'flex', gap: 12, alignItems: 'flex-start' }}>
                <div style={{ width: 36, height: 36, background: '#EFF6FF', borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                  <Server style={{ width: 16, height: 16, color: '#3B82F6' }} />
                </div>
                <div style={{ flex: 1 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <p style={{ ...T.mono, fontWeight: 700, fontSize: 13 }}>{id}</p>
                    <StatusPill kind="ok" label="Healthy" />
                  </div>
                  <p style={{ fontSize: 11, color: '#94A3B8', marginTop: 2 }}>{az}</p>
                  <span style={{ display: 'inline-block', marginTop: 6, background: role.includes('Leader') ? '#EFF6FF' : '#F8FAFC', color: role.includes('Leader') ? '#1D4ED8' : '#64748B', fontSize: 10, fontWeight: 600, padding: '2px 8px', borderRadius: 4 }}>{role}</span>
                  <p style={{ fontSize: 11, color: '#64748B', marginTop: 8 }}>Partitions led: <strong>{parts}</strong></p>
                  <div style={{ marginTop: 6 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}>
                      <span style={{ fontSize: 10, color: '#94A3B8' }}>Disk used</span>
                      <span style={{ fontSize: 10, color: disk > 70 ? '#F59E0B' : '#94A3B8', fontWeight: 600 }}>{disk}%</span>
                    </div>
                    <div style={{ height: 4, background: '#F1F5F9', borderRadius: 2, overflow: 'hidden' }}>
                      <div style={{ height: '100%', width: `${disk}%`, background: disk > 85 ? '#EF4444' : disk > 70 ? '#F59E0B' : '#3B82F6', borderRadius: 2 }} />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Topic replication table */}
      <div style={{ ...T.card, overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
          <p style={T.h2}>Topic Replication</p>
          <p style={T.muted}>RF=3 · min.insync.replicas=2 · unclean.leader.election=false</p>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead><tr>{['Topic', 'Partitions', 'RF', 'ISR', 'Under-Repl.', 'Offline', 'Status'].map(h => <TH key={h} c={h} />)}</tr></thead>
          <tbody>
            {TOPICS_KAFKA.map((t, i) => {
              const st = t.isr === t.rf && t.ur === 0 && t.offline === 0 ? 'ok' : t.isr >= 2 ? 'warning' : 'critical'
              const sl = st === 'ok' ? 'In-Sync' : st === 'warning' ? 'Degraded' : 'At Risk'
              return (
                <tr key={t.name} style={{ borderBottom: i < TOPICS_KAFKA.length - 1 ? '1px solid #F8FAFC' : 'none', background: st === 'critical' ? '#FFF1F2' : 'transparent' }}>
                  <TD c={<span style={{ fontFamily: 'monospace', fontWeight: 700, fontSize: 12, color: '#3B82F6' }}>{t.name}</span>} />
                  <TD c={<span style={T.mono}>{t.parts}</span>} />
                  <TD c={<span style={T.mono}>{t.rf}</span>} />
                  <TD c={<span style={{ ...T.mono, color: t.isr === t.rf ? '#374151' : '#F59E0B', fontWeight: 600 }}>{t.isr}</span>} />
                  <TD c={<span style={{ ...T.mono, color: t.ur > 0 ? '#EF4444' : '#94A3B8' }}>{t.ur}</span>} />
                  <TD c={<span style={{ ...T.mono, color: t.offline > 0 ? '#EF4444' : '#94A3B8' }}>{t.offline}</span>} />
                  <TD c={<StatusPill kind={st} label={sl} />} />
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Consumer lag sparklines + MM2 */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 4 }}>Consumer Group Lag</p>
          <p style={{ ...T.muted, marginBottom: 16 }}>Messages behind · last 30 min</p>
          {LAG_GROUPS.map(({ name, topic, lag, data }) => {
            const color = lagColor(lag)
            const sd = data.map((v, i) => ({ x: i, lag: v }))
            return (
              <div key={name} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 0', borderBottom: '1px solid #F8FAFC' }}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <p style={{ ...T.mono, fontSize: 11, fontWeight: 700, color: '#374151', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{name}</p>
                  <p style={{ fontSize: 10, color: '#94A3B8', marginTop: 1 }}>{topic}</p>
                </div>
                <div style={{ width: 80, flexShrink: 0 }}>
                  <ResponsiveContainer width="100%" height={32}>
                    <LineChart data={sd} margin={{ top: 2, right: 0, bottom: 2, left: 0 }}>
                      <Line type="monotone" dataKey="lag" stroke={color} strokeWidth={1.5} dot={false} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
                <p style={{ ...T.mono, fontWeight: 700, color, fontSize: 13, width: 36, textAlign: 'right', flexShrink: 0 }}>{lag}</p>
              </div>
            )
          })}
        </div>

        <div style={{ ...T.card, padding: 20 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
            <p style={T.h2}>Cross-Region Replication (MM2)</p>
            <StatusPill kind="warning" label="Not Configured" />
          </div>
          {[
            ['Target region',    'me-central-1 (Riyadh) — planned'],
            ['Mode',             'active/passive DR'],
            ['Topics to mirror', 'customs.declarations, cargo.manifests, vessel.arrivals'],
            ['Offset sync',      'enabled (planned)'],
            ['Status',           'Week 7 deliverable'],
          ].map(([k, v]) => (
            <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', padding: '9px 0', borderBottom: '1px solid #F8FAFC', gap: 12 }}>
              <p style={{ fontSize: 12, color: '#64748B', fontWeight: 500, flexShrink: 0 }}>{k}</p>
              <p style={{ ...T.mono, color: '#374151', textAlign: 'right', fontSize: 11 }}>{v}</p>
            </div>
          ))}
          <div style={{ marginTop: 12, padding: 12, background: '#EFF6FF', border: '1px solid #BFDBFE', borderRadius: 8 }}>
            <p style={{ fontSize: 11, color: '#1D4ED8', lineHeight: 1.5 }}>MM2 will replicate ZATCA-critical topics to a secondary region for DR. Until then, cross-region RPO for Kafka is N/A — single-region durability only (RF=3 across 2 AZs).</p>
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Tab: DR Runbook ───────────────────────────────────────────────────────────
const RUNBOOKS = [
  {
    id: 'rds', title: 'RDS Multi-AZ Failover', Icon: Database, tier: 'P0', est: '25 min',
    summary: 'Promote standby from me-south-1b · automatic DNS cutover · ~60–120s downtime window',
    steps: [
      { id: 'r1', desc: 'Confirm primary unreachable via CloudWatch alarm + pg_isready probe', owner: 'DBA',    time: '2m' },
      { id: 'r2', desc: 'Verify standby health in me-south-1b: replica lag < 30s, status = available', owner: 'DBA', time: '2m' },
      { id: 'r3', desc: 'Trigger: aws rds reboot-db-instance --db-instance-identifier pcs-core --force-failover', owner: 'DBA', time: '1m' },
      { id: 'r4', desc: 'Wait for CNAME endpoint cutover (~60–120s) and monitor DNS propagation', owner: 'DevOps', time: '3m' },
      { id: 'r5', desc: 'Verify FastAPI pods reconnect: check SQLAlchemy pool health + /health endpoint', owner: 'DevOps', time: '3m' },
      { id: 'r6', desc: 'Run smoke tests: create vessel call, read customs declaration, check EKS pod logs', owner: 'DevOps', time: '5m' },
      { id: 'r7', desc: 'Confirm pcs_audit write path: test INSERT into audit.audit_events, verify hash chain', owner: 'DBA', time: '4m' },
      { id: 'r8', desc: 'Post-incident: capture timeline, notify stakeholders, log incident to pcs_audit', owner: 'PM',    time: '5m' },
    ],
  },
  {
    id: 'redis', title: 'Redis Cache Rebuild', Icon: RefreshCw, tier: 'P1', est: '12 min',
    summary: 'Restore from RDB snapshot · warm ZATCA token + AIS positions · Redis is rebuild-safe (no system-of-record data)',
    steps: [
      { id: 'e1', desc: 'Detect cache unavailable; confirm FastAPI degrades gracefully via DB fallback path', owner: 'DevOps', time: '2m' },
      { id: 'e2', desc: 'Provision/restore ElastiCache cluster from latest RDB snapshot via AWS Console or CLI', owner: 'DevOps', time: '5m' },
      { id: 'e3', desc: 'Warm critical keys: ZATCA OAuth2 token (re-authenticate), AIS vessel positions (re-poll)', owner: 'DevOps', time: '3m' },
      { id: 'e4', desc: 'Verify rate-limit + session blacklist keys repopulating; clear stale account lockout entries', owner: 'DevOps', time: '2m' },
    ],
  },
  {
    id: 'kafka', title: 'Kafka Consumer Offset Reset', Icon: Zap, tier: 'P0', est: '18 min',
    summary: 'Identify stuck consumer group · pause consumers · reset to last-good timestamp · verify ZATCA idempotency',
    steps: [
      { id: 'k1', desc: 'Identify stuck/lagging consumer group and topic via CloudWatch consumer-lag alarm', owner: 'DevOps', time: '3m' },
      { id: 'k2', desc: 'Pause downstream consumers: kubectl scale deployment <consumer> --replicas=0 -n pcs-production', owner: 'DevOps', time: '2m' },
      { id: 'k3', desc: 'Inspect offsets: kafka-consumer-groups.sh --bootstrap-server <MSK> --describe --group <group>', owner: 'DevOps', time: '3m' },
      { id: 'k4', desc: 'Reset offsets to last-good timestamp: --reset-offsets --to-datetime <ISO8601> --execute', owner: 'DevOps', time: '5m' },
      { id: 'k5', desc: 'Resume consumers; verify lag drains to 0; confirm ZATCA idempotency key (pcs:zatca:ref:*) prevents double-submission', owner: 'DevOps', time: '5m' },
    ],
  },
]

const ESCALATION = [
  { tier: 'L1',  role: 'On-call DevOps',     contact: '#pcs-oncall (PagerDuty)',  channel: 'Slack + Phone', sla: '5 min' },
  { tier: 'L2',  role: 'Lead DBA',           contact: 'DBA on-call rotation',     channel: 'Phone',         sla: '15 min' },
  { tier: 'L3',  role: 'Platform Lead',      contact: 'Eng. Manager',             channel: 'Phone',         sla: '30 min' },
  { tier: 'L4',  role: 'Incident Commander', contact: 'Port Ops Director',        channel: 'Phone + Bridge', sla: '1 h' },
  { tier: 'Ext', role: 'ZATCA Liaison',      contact: 'Customs Integration desk', channel: 'Email + Portal', sla: '4 h (business)' },
]
const TIER_COLOR = { L1: '#EF4444', L2: '#F59E0B', L3: '#3B82F6', L4: '#8B5CF6', Ext: '#64748B' }
const OWNER_STYLE = {
  DBA:    { bg: '#EFF6FF', color: '#1D4ED8' },
  DevOps: { bg: '#F5F3FF', color: '#6D28D9' },
  PM:     { bg: '#F8FAFC', color: '#64748B' },
}

function RunbookCard({ rb, open, onToggle, checked, onCheck }) {
  const Ic = rb.Icon
  const tierKind = rb.tier === 'P0' ? 'critical' : rb.tier === 'P1' ? 'warning' : 'info'
  return (
    <div style={{ ...T.card, overflow: 'hidden' }}>
      <button onClick={onToggle} style={{ width: '100%', display: 'flex', alignItems: 'center', gap: 14, padding: '16px 20px', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>
        <div style={{ width: 36, height: 36, background: '#F1F5F9', borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
          <Ic style={{ width: 16, height: 16, color: '#64748B' }} />
        </div>
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <p style={{ fontSize: 14, fontWeight: 600, color: '#0F172A' }}>{rb.title}</p>
            <StatusPill kind={tierKind} label={rb.tier} />
          </div>
          <p style={{ fontSize: 12, color: '#94A3B8', marginTop: 2 }}>{rb.summary}</p>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
          <span style={{ ...T.mono, color: '#64748B', fontSize: 12 }}>{rb.est}</span>
          {open ? <ChevronUp style={{ width: 16, height: 16, color: '#94A3B8' }} /> : <ChevronDown style={{ width: 16, height: 16, color: '#94A3B8' }} />}
        </div>
      </button>

      {open && (
        <div style={{ borderTop: '1px solid #F1F5F9' }}>
          {rb.steps.map((step, i) => {
            const done = !!checked[step.id]
            const os = OWNER_STYLE[step.owner] || OWNER_STYLE.PM
            return (
              <div key={step.id} style={{ display: 'flex', alignItems: 'flex-start', gap: 12, padding: '12px 20px', borderBottom: i < rb.steps.length - 1 ? '1px solid #F8FAFC' : 'none', background: done ? '#F0FDF4' : 'transparent' }}>
                <button onClick={() => onCheck(step.id, !done)} style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2, flexShrink: 0, marginTop: 1 }}>
                  {done
                    ? <CheckSquare style={{ width: 16, height: 16, color: '#10B981' }} />
                    : <Square style={{ width: 16, height: 16, color: '#CBD5E1' }} />
                  }
                </button>
                <span style={{ ...T.mono, fontSize: 11, color: '#94A3B8', flexShrink: 0, marginTop: 2 }}>{String(i + 1).padStart(2, '0')}</span>
                <p style={{ flex: 1, fontSize: 12, color: done ? '#65A30D' : '#374151', textDecoration: done ? 'line-through' : 'none', lineHeight: 1.6 }}>{step.desc}</p>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                  <span style={{ fontSize: 10, fontWeight: 600, padding: '2px 8px', borderRadius: 4, background: os.bg, color: os.color }}>{step.owner}</span>
                  <span style={{ ...T.mono, color: '#94A3B8', fontSize: 11 }}>{step.time}</span>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

function RunbookTab() {
  const [severity, setSeverity] = useState('P0')
  const [expanded, setExpanded] = useState(new Set())
  const [checked, setChecked] = useState({})

  const toggle = id => setExpanded(prev => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n })
  const check  = (id, val) => setChecked(prev => ({ ...prev, [id]: val }))

  const visible = severity === 'P1' ? RUNBOOKS.filter(r => r.tier === 'P1') : RUNBOOKS

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {/* Severity selector */}
      <div style={{ ...T.card, padding: 16 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
          <p style={{ fontSize: 12, fontWeight: 600, color: '#374151' }}>Scenario Tier:</p>
          {[
            { tier: 'P0', rto: '< 30 min', desc: 'Production Down / Data-Loss Risk', color: '#EF4444', bg: '#FFF1F2' },
            { tier: 'P1', rto: '< 4 h',    desc: 'Degraded / Single Component',      color: '#F59E0B', bg: '#FEF9C3' },
            { tier: 'P2', rto: '< 24 h',   desc: 'Non-Urgent / Scheduled',           color: '#3B82F6', bg: '#EFF6FF' },
          ].map(({ tier, rto, desc, color, bg }) => (
            <button key={tier} onClick={() => setSeverity(tier)}
              style={{ display: 'flex', flexDirection: 'column', padding: '10px 16px', borderRadius: 8, border: `1.5px solid ${severity === tier ? color : '#E2E8F0'}`, background: severity === tier ? bg : '#fff', cursor: 'pointer', textAlign: 'left', transition: 'all 0.15s' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <span style={{ fontSize: 12, fontWeight: 700, color: severity === tier ? color : '#374151' }}>{tier}</span>
                <span style={{ fontSize: 10, color: '#64748B' }}>RTO {rto}</span>
              </div>
              <span style={{ fontSize: 11, color: severity === tier ? color : '#94A3B8', marginTop: 2 }}>{desc}</span>
            </button>
          ))}
        </div>
      </div>

      {visible.map(rb => (
        <RunbookCard key={rb.id} rb={rb} open={expanded.has(rb.id)} onToggle={() => toggle(rb.id)} checked={checked} onCheck={check} />
      ))}

      {/* Full DR Drill summary */}
      <div style={{ ...T.card, padding: 20 }}>
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
          <div style={{ width: 40, height: 40, background: '#FFF1F2', borderRadius: 10, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <AlertOctagon style={{ width: 18, height: 18, color: '#EF4444' }} />
          </div>
          <div style={{ flex: 1 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
              <p style={{ fontSize: 14, fontWeight: 600, color: '#0F172A' }}>Full DR Drill</p>
              <StatusPill kind="critical" label="P0" />
              <span style={{ ...T.mono, fontSize: 12, color: '#64748B', marginLeft: 'auto' }}>Est. total: 55 min</span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', gap: 12 }}>
              {[['Last Drill', '2026-04-15', '#F59E0B'], ['RTO Achieved', '22 min', '#0F172A'], ['Result', 'PASS', '#10B981'], ['Next Scheduled', '2026-07-15', '#0F172A']].map(([k, v, c]) => (
                <div key={k} style={{ padding: 12, background: '#FAFAFA', border: '1px solid #F1F5F9', borderRadius: 8 }}>
                  <p style={T.label}>{k}</p>
                  <p style={{ fontSize: 13, fontWeight: 700, color: c, marginTop: 4 }}>{v}</p>
                </div>
              ))}
            </div>
            <div style={{ marginTop: 12, padding: 10, background: '#FEF9C3', border: '1px solid #FDE68A', borderRadius: 6 }}>
              <p style={{ fontSize: 11, color: '#92400E', fontWeight: 500 }}>Last drill 44 days ago. Schedule next drill before 2026-07-15 to maintain the 90-day cadence.</p>
            </div>
          </div>
        </div>
      </div>

      {/* Escalation matrix */}
      <div style={{ ...T.card, overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
          <p style={T.h2}>Escalation Matrix</p>
          <p style={T.muted}>On-call rotation · King Abdulaziz Port Ops · Dammam</p>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead><tr>{['Tier', 'Role', 'Contact', 'Channel', 'Response SLA'].map(h => <TH key={h} c={h} />)}</tr></thead>
          <tbody>
            {ESCALATION.map((e, i) => (
              <tr key={e.tier} style={{ borderBottom: i < ESCALATION.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
                <TD c={<div style={{ display: 'flex', alignItems: 'center', gap: 8 }}><span style={{ width: 8, height: 8, borderRadius: '50%', background: TIER_COLOR[e.tier] || '#94A3B8', flexShrink: 0 }} /><span style={{ ...T.mono, fontWeight: 700 }}>{e.tier}</span></div>} />
                <TD c={<span style={{ fontWeight: 600 }}>{e.role}</span>} />
                <TD c={e.contact} />
                <TD c={e.channel} />
                <TD c={<span style={{ ...T.mono, fontWeight: 600, color: e.sla === '5 min' ? '#EF4444' : '#374151' }}>{e.sla}</span>} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─── Tab: Compliance ───────────────────────────────────────────────────────────
const RETENTION = [
  { resource: 'pcs_audit (audit_events)',               period: '7 years',          legal: 'ZATCA / Saudi Customs Law',      verified: '2026-05-29', status: 'ok' },
  { resource: 'customs.declarations (topic + archive)', period: '7 years',          legal: 'ZATCA audit requirement',        verified: '2026-05-29', status: 'ok' },
  { resource: 'cargo.manifests',                        period: '5 years',          legal: 'Saudi Customs Law',              verified: '2026-05-28', status: 'ok' },
  { resource: 'vessel.arrivals',                        period: '2 years',          legal: 'MAWANI port regulations',        verified: '2026-05-28', status: 'ok' },
  { resource: 'Personal data (users)',                  period: 'PDPL erasure TTL', legal: 'Saudi PDPL Art. 18',             verified: '2026-05-20', status: 'ok' },
  { resource: 'RDS automated snapshots',                period: '7 days',           legal: 'Operational RPO requirement',    verified: '2026-05-29', status: 'ok' },
  { resource: 'Redis cache (volatile)',                  period: 'Per-key TTL',      legal: 'N/A — no system of record',      verified: '2026-05-29', status: 'neutral' },
]

const ENCRYPTION_INV = [
  { service: 'RDS pcs_core',               key: 'alias/aws/rds',             type: 'AWS-managed', rotation: 'Annual (auto)' },
  { service: 'RDS pcs_audit',              key: 'alias/pcs-audit-key',       type: 'CMK',         rotation: 'Annual (enabled)' },
  { service: 'ElastiCache Redis',           key: 'alias/aws/elasticache',     type: 'AWS-managed', rotation: 'Annual (auto)' },
  { service: 'MSK Kafka + SCRAM secret',   key: 'alias/pcs-msk-scram-key',  type: 'CMK',         rotation: 'Annual (enabled)' },
  { service: 'S3 Terraform state',         key: 'alias/aws/s3',              type: 'AWS-managed', rotation: 'Annual (auto)' },
  { service: 'Secrets Manager (DB creds)', key: 'alias/aws/secretsmanager',  type: 'AWS-managed', rotation: 'Annual (auto)' },
]

const INTEGRITY_GUARDS = [
  { name: 'INSERT-only role',     detail: 'pcs_audit_writer has no UPDATE/DELETE/TRUNCATE grant on audit.audit_events' },
  { name: 'Revoked DDL',          detail: 'App roles cannot ALTER or DROP the audit schema' },
  { name: 'Append trigger guard', detail: 'BEFORE UPDATE OR DELETE trigger raises exception — writes blocked at DB level' },
  { name: 'Row hash chain',       detail: 'Each row stores prev_hash; chain verified end-to-end (tamper-evident)' },
]

function ComplianceTab() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4,1fr)', gap: 12 }}>
        {[['Audit DB Integrity', '4 / 4 guards OK'], ['Encryption Coverage', '100%'], ['Longest Retention', '7 years (pcs_audit)'], ['S3 Versioning', 'Enabled']].map(([k, v]) => (
          <div key={k} style={{ ...T.card, padding: 14 }}>
            <p style={T.label}>{k}</p>
            <p style={{ ...T.mono, fontSize: 14, fontWeight: 700, color: '#0F172A', marginTop: 6 }}>{v}</p>
          </div>
        ))}
      </div>

      {/* Retention schedule */}
      <div style={{ ...T.card, overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
          <p style={T.h2}>Retention Schedule</p>
          <p style={T.muted}>Saudi PDPL · ZATCA customs audit · MAWANI port regulations</p>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead><tr>{['Resource', 'Retention Period', 'Legal Basis', 'Last Verified', 'Status'].map(h => <TH key={h} c={h} />)}</tr></thead>
          <tbody>
            {RETENTION.map((r, i) => (
              <tr key={r.resource} style={{ borderBottom: i < RETENTION.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
                <TD c={<span style={{ fontFamily: 'monospace', fontWeight: 600, fontSize: 12 }}>{r.resource}</span>} />
                <TD c={<span style={{ fontWeight: 600 }}>{r.period}</span>} />
                <TD c={r.legal} />
                <TD c={<span style={T.mono}>{r.verified}</span>} />
                <TD c={r.status === 'neutral'
                  ? <span style={{ ...T.mono, color: '#94A3B8', fontSize: 11 }}>N/A</span>
                  : <StatusPill kind={r.status} label="Compliant" />
                } />
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Audit integrity + S3 */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 4 }}>Audit Log Integrity — pcs_audit</p>
          <p style={{ ...T.muted, marginBottom: 16 }}>Immutability guards · last verified 2026-05-29 03:00 +03</p>
          {INTEGRITY_GUARDS.map((g, i) => (
            <div key={g.name} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '10px 0', borderBottom: i < INTEGRITY_GUARDS.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
              <ShieldCheck style={{ width: 14, height: 14, color: '#10B981', flexShrink: 0, marginTop: 2 }} />
              <div style={{ flex: 1 }}>
                <p style={{ fontSize: 12, fontWeight: 600, color: '#374151' }}>{g.name}</p>
                <p style={{ fontSize: 11, color: '#64748B', marginTop: 2, lineHeight: 1.4 }}>{g.detail}</p>
              </div>
              <StatusPill kind="ok" label="OK" />
            </div>
          ))}
          <div style={{ marginTop: 16, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <p style={{ fontSize: 11, color: '#94A3B8' }}>Last chain verification: 0 broken links · 4.2M rows</p>
            <button style={{ border: '1px solid #E2E8F0', borderRadius: 6, padding: '5px 14px', fontSize: 12, color: '#3B82F6', background: 'transparent', cursor: 'pointer' }}>Verify Now</button>
          </div>
        </div>

        <div style={{ ...T.card, padding: 20 }}>
          <p style={{ ...T.h2, marginBottom: 16 }}>S3 Terraform State</p>
          {[
            { k: 'Bucket',                   v: 'pcs-terraform-state-<acct>',     pill: null },
            { k: 'Versioning',               v: 'Enabled',                        pill: 'ok' },
            { k: 'Object versions retained', v: '38',                             pill: null },
            { k: 'Lifecycle (noncurrent)',    v: 'Expire after 90 days',           pill: null },
            { k: 'MFA delete',               v: 'Disabled',                       pill: 'warning' },
            { k: 'DynamoDB state lock',      v: 'pcs-terraform-state-lock',       pill: 'ok' },
            { k: 'Cross-Region Replication', v: 'Not Configured',                 pill: 'warning' },
          ].map(({ k, v, pill }) => (
            <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '9px 0', borderBottom: '1px solid #F8FAFC', gap: 12 }}>
              <p style={{ fontSize: 12, color: '#64748B', fontWeight: 500 }}>{k}</p>
              {pill ? <StatusPill kind={pill} label={v} /> : <p style={{ ...T.mono, color: '#374151', fontSize: 11 }}>{v}</p>}
            </div>
          ))}
          <div style={{ marginTop: 12, padding: 10, background: '#FEF9C3', border: '1px solid #FDE68A', borderRadius: 6 }}>
            <p style={{ fontSize: 11, color: '#92400E', lineHeight: 1.5 }}>CRR to me-central-1 (Riyadh) planned for Week 7. MFA delete recommended for production hardening.</p>
          </div>
        </div>
      </div>

      {/* 7-year countdown */}
      <div>
        <p style={{ ...T.label, marginBottom: 12 }}>Retention Countdown</p>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3,1fr)', gap: 12 }}>
          {[
            { cat: 'Customs Declarations',   oldest: '2026-01-12', purge: '2033-01-12', pct: 6,  label: '7yr' },
            { cat: 'Audit Events (pcs_audit)',oldest: '2026-01-01', purge: '2033-01-01', pct: 6,  label: '7yr' },
            { cat: 'Cargo Manifests',         oldest: '2025-08-01', purge: '2030-08-01', pct: 15, label: '5yr' },
          ].map(({ cat, oldest, purge, pct, label }) => (
            <div key={cat} style={{ ...T.card, padding: 16 }}>
              <p style={{ fontSize: 13, fontWeight: 600, color: '#0F172A' }}>{cat}</p>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 8, marginBottom: 4 }}>
                <span style={{ fontSize: 10, color: '#94A3B8' }}>Oldest: {oldest}</span>
                <span style={{ fontSize: 10, color: '#64748B', fontWeight: 600 }}>{pct}% elapsed</span>
              </div>
              <div style={{ height: 6, background: '#F1F5F9', borderRadius: 3, overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${pct}%`, background: '#3B82F6', borderRadius: 3 }} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 6 }}>
                <span style={{ fontSize: 10, color: '#94A3B8' }}>Purge-eligible: {purge}</span>
                <span style={{ fontSize: 10, color: '#64748B' }}>{label} retention</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Encryption inventory */}
      <div style={{ ...T.card, overflow: 'hidden' }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid #F1F5F9' }}>
          <p style={T.h2}>Encryption-at-Rest Inventory</p>
          <p style={T.muted}>All data encrypted with KMS · me-south-1 · 100% coverage</p>
        </div>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
          <thead><tr>{['Service', 'KMS Key / Alias', 'Key Type', 'Rotation', 'Status'].map(h => <TH key={h} c={h} />)}</tr></thead>
          <tbody>
            {ENCRYPTION_INV.map((e, i) => (
              <tr key={e.service} style={{ borderBottom: i < ENCRYPTION_INV.length - 1 ? '1px solid #F8FAFC' : 'none' }}>
                <TD c={<span style={{ fontWeight: 600 }}>{e.service}</span>} />
                <TD c={<span style={{ ...T.mono, fontSize: 11 }}>{e.key}</span>} />
                <TD c={<span style={{ fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 4, background: e.type === 'CMK' ? '#F5F3FF' : '#F8FAFC', color: e.type === 'CMK' ? '#6D28D9' : '#64748B' }}>{e.type}</span>} />
                <TD c={<span style={T.mono}>{e.rotation}</span>} />
                <TD c={<span style={{ display: 'flex', alignItems: 'center', gap: 5 }}><Lock style={{ width: 12, height: 12, color: '#10B981' }} /><span style={{ fontSize: 11, color: '#10B981', fontWeight: 600 }}>Encrypted</span></span>} />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

// ─── Page ──────────────────────────────────────────────────────────────────────
export default function BackupRecovery() {
  const [activeTab, setActiveTab] = useState('overview')

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
        <div>
          <h1 style={{ fontSize: 22, fontWeight: 700, color: '#0F172A', letterSpacing: '-0.025em' }}>Backup & Recovery</h1>
          <p style={{ fontSize: 13, color: '#64748B', marginTop: 4 }}>AWS me-south-1 (Bahrain) · Automated backups · DR runbooks · PDPL & ZATCA retention</p>
        </div>
        <span style={{ display: 'flex', alignItems: 'center', gap: 7, background: '#ECFDF5', border: '1px solid #A7F3D0', color: '#065F46', fontSize: 12, fontWeight: 600, padding: '6px 12px', borderRadius: 20 }}>
          <CheckCircle style={{ width: 13, height: 13 }} />All Backups Current
        </span>
      </div>

      <div style={{ ...T.card, overflow: 'hidden' }}>
        <TabBar tabs={TABS} active={activeTab} onChange={setActiveTab} />
        <div style={{ padding: 20 }}>
          {activeTab === 'overview'   && <OverviewTab />}
          {activeTab === 'rds'        && <RDSTab />}
          {activeTab === 'kafka'      && <KafkaTab />}
          {activeTab === 'runbook'    && <RunbookTab />}
          {activeTab === 'compliance' && <ComplianceTab />}
        </div>
      </div>
    </div>
  )
}
