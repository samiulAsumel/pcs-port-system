import { Outlet, NavLink, useLocation } from 'react-router-dom'
import { useState, useEffect } from 'react'
import { Toaster } from 'react-hot-toast'
import {
  Anchor, LayoutDashboard, Ship, Server, GitBranch,
  Bell, LogOut, Activity, ChevronRight, ShieldCheck,
} from 'lucide-react'

// ─── Design tokens ────────────────────────────────────────────────────────────
const SB_BG        = '#0D1117'   // sidebar bg
const SB_BORDER    = '#21262D'   // sidebar dividers
const SB_NAV_HOVER = '#161B22'   // nav item hover
const SB_NAV_ACT   = '#1F6FEB1A' // nav item active bg (blue tint)
const SB_ACT_BORDER= '#388BFD'   // active left border
const SB_TEXT_MUT  = '#8B949E'   // muted sidebar text
const SB_TEXT      = '#C9D1D9'   // normal sidebar text
const SB_TEXT_ACT  = '#F0F6FF'   // active sidebar text

const RIYADH_TZ = 'Asia/Riyadh'
const TIME_FMT  = new Intl.DateTimeFormat('en-SA', { timeZone: RIYADH_TZ, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
const DATE_FMT  = new Intl.DateTimeFormat('en-SA', { timeZone: RIYADH_TZ, weekday: 'short', month: 'short', day: 'numeric' })

const NAV = [
  { to: '/',               label: 'Dashboard',                Icon: LayoutDashboard, end: true },
  { to: '/port',           label: 'Port',                    Icon: Ship },
  { to: '/infrastructure', label: 'Server',                  Icon: Server },
  { to: '/architecture',   label: 'Architecture & Data Flows', Icon: GitBranch },
  { to: '/backup',         label: 'Backup & Recovery',       Icon: ShieldCheck },
]

const STATUS = [
  { label: 'API',   ok: true },
  { label: 'AIS',   ok: true },
  { label: 'ZATCA', ok: true },
  { label: 'Kafka', ok: true },
]

// ─── Sidebar ──────────────────────────────────────────────────────────────────
function Sidebar() {
  const location = useLocation()

  return (
    <aside style={{
      position: 'fixed', top: 0, left: 0, bottom: 0, width: 248,
      background: SB_BG, borderRight: `1px solid ${SB_BORDER}`,
      display: 'flex', flexDirection: 'column', zIndex: 50, flexShrink: 0,
    }}>

      {/* Logo */}
      <div style={{ padding: '20px 16px', borderBottom: `1px solid ${SB_BORDER}` }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ width: 34, height: 34, background: '#1F6FEB', borderRadius: 8, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <Anchor style={{ width: 16, height: 16, color: '#fff' }} />
          </div>
          <div>
            <p style={{ color: '#F0F6FF', fontWeight: 700, fontSize: 13, lineHeight: 1.3 }}>Port Community System</p>
            <p style={{ color: SB_TEXT_MUT, fontSize: 10, marginTop: 1 }}>King Abdulaziz Port · SADAN</p>
          </div>
        </div>
      </div>

      {/* Nav */}
      <nav style={{ flex: 1, padding: '8px 8px', overflowY: 'auto' }} className="scrollbar-none">
        <p style={{ color: SB_TEXT_MUT, fontSize: 10, fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase', padding: '12px 8px 6px' }}>Navigation</p>
        {NAV.map(({ to, label, Icon, end }) => {
          const active = end ? location.pathname === to : location.pathname.startsWith(to)
          return (
            <NavLink key={to} to={to} end={end}
              style={{
                display: 'flex', alignItems: 'center', gap: 10,
                padding: '9px 10px', borderRadius: 6, marginBottom: 2,
                textDecoration: 'none', transition: 'background 0.12s',
                background: active ? 'rgba(31,111,235,0.12)' : 'transparent',
                borderLeft: `3px solid ${active ? SB_ACT_BORDER : 'transparent'}`,
              }}
              onMouseEnter={e => { if (!active) e.currentTarget.style.background = SB_NAV_HOVER }}
              onMouseLeave={e => { if (!active) e.currentTarget.style.background = 'transparent' }}
            >
              <Icon style={{ width: 16, height: 16, color: active ? '#388BFD' : SB_TEXT_MUT, flexShrink: 0 }} />
              <span style={{ color: active ? SB_TEXT_ACT : SB_TEXT, fontSize: 13, fontWeight: active ? 600 : 400 }}>{label}</span>
              {active && <ChevronRight style={{ width: 12, height: 12, color: '#388BFD', marginLeft: 'auto' }} />}
            </NavLink>
          )
        })}

        <div style={{ margin: '16px 0', borderTop: `1px solid ${SB_BORDER}` }} />
        <p style={{ color: SB_TEXT_MUT, fontSize: 10, fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase', padding: '0 8px 8px' }}>System Status</p>
        {STATUS.map(({ label, ok }) => (
          <div key={label} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '5px 10px' }}>
            <div style={{ width: 6, height: 6, borderRadius: '50%', background: ok ? '#3FB950' : '#F85149', flexShrink: 0 }} />
            <span style={{ color: SB_TEXT, fontSize: 12, flex: 1 }}>{label}</span>
            <span style={{ color: ok ? '#3FB950' : '#F85149', fontSize: 11, fontWeight: 600 }}>{ok ? 'Online' : 'Down'}</span>
          </div>
        ))}
      </nav>

      {/* Bottom: user */}
      <div style={{ padding: '12px 16px', borderTop: `1px solid ${SB_BORDER}` }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ width: 30, height: 30, borderRadius: '50%', background: '#1F6FEB', display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
            <span style={{ color: '#fff', fontSize: 12, fontWeight: 700 }}>A</span>
          </div>
          <div style={{ flex: 1, minWidth: 0 }}>
            <p style={{ color: SB_TEXT_ACT, fontSize: 12, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>Ahmed Al-Rashid</p>
            <p style={{ color: SB_TEXT_MUT, fontSize: 11 }}>Port Agent</p>
          </div>
          <button style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 4 }}>
            <LogOut style={{ width: 14, height: 14, color: SB_TEXT_MUT }} />
          </button>
        </div>
        <p style={{ color: SB_TEXT_MUT, fontSize: 10, marginTop: 8, textAlign: 'center' }}>
          me-south-1 (Bahrain) · Saudi PDPL
        </p>
      </div>
    </aside>
  )
}

// ─── Top bar ──────────────────────────────────────────────────────────────────
function TopBar() {
  const [clock, setClock] = useState(() => TIME_FMT.format(new Date()))
  const [date, setDate] = useState(() => DATE_FMT.format(new Date()))

  useEffect(() => {
    const id = setInterval(() => {
      setClock(TIME_FMT.format(new Date()))
      setDate(DATE_FMT.format(new Date()))
    }, 1000)
    return () => clearInterval(id)
  }, [])

  return (
    <header style={{
      height: 52, background: '#FFFFFF', borderBottom: '1px solid #E2E8F0',
      display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      padding: '0 24px', position: 'sticky', top: 0, zIndex: 40,
    }}>
      {/* Left: breadcrumb / page indicator */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <Activity style={{ width: 14, height: 14, color: '#3FB950' }} />
        <span style={{ fontSize: 12, color: '#64748B' }}>All systems operational</span>
        <div style={{ width: 4, height: 4, borderRadius: '50%', background: '#CBD5E1', margin: '0 4px' }} />
        <span style={{ fontSize: 12, color: '#94A3B8' }}>Refresh: 60 s</span>
      </div>

      {/* Right: clock + notifications */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 20 }}>
        <div style={{ textAlign: 'right' }}>
          <p style={{ fontFamily: "'JetBrains Mono', monospace", fontSize: 14, fontWeight: 700, color: '#0F172A', letterSpacing: '-0.02em', lineHeight: 1 }}>{clock}</p>
          <p style={{ fontSize: 10, color: '#94A3B8', marginTop: 2 }}>{date} · AST (UTC+3)</p>
        </div>
        <button style={{ position: 'relative', background: 'none', border: 'none', cursor: 'pointer', padding: 6 }}>
          <Bell style={{ width: 16, height: 16, color: '#64748B' }} />
          <span style={{ position: 'absolute', top: 4, right: 4, width: 6, height: 6, background: '#F59E0B', borderRadius: '50%', border: '1.5px solid #fff' }} />
        </button>
      </div>
    </header>
  )
}

// ─── Layout ───────────────────────────────────────────────────────────────────
export default function Layout() {
  return (
    <div style={{ display: 'flex', minHeight: '100vh' }}>
      <Sidebar />
      <div style={{ marginLeft: 248, flex: 1, display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
        <TopBar />
        <main style={{ flex: 1, padding: '28px 28px', background: '#F1F5F9' }}>
          <Outlet />
        </main>
        <footer style={{ background: '#fff', borderTop: '1px solid #E2E8F0', padding: '10px 28px', display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center' }}>
          
          <span style={{ fontSize: 11, color: '#94A3B8' }}>Saudi Vision 2030 · National Transport &amp; Logistics Strategy</span>
          <style>{`.sa-credit{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px 16px;box-sizing:border-box;width:100%;margin:12px 0 0;padding:14px 16px;border-top:1px solid rgba(127,127,127,.25);font-size:13px;line-height:1.5}.sa-credit a{color:inherit;font-weight:700;text-decoration:none;border-bottom:2px solid #ffb000}.sa-pill{border:1px solid rgba(127,127,127,.35);border-radius:999px;padding:3px 12px}.sa-center{justify-content:center;text-align:center}@media(max-width:520px){.sa-credit{justify-content:center;text-align:center} }`}</style><div style={{ width: '100%', color: '#64748B' }}><div className="sa-credit"><span>© {new Date().getFullYear()} · Designed &amp; developed by <a href="https://github.com/samiulAsumel" target="_blank" rel="noopener noreferrer">samiulAsumel</a></span><span className="sa-pill">Built with Claude Code</span></div></div>
        </footer>
      </div>
    </div>
  )
}
