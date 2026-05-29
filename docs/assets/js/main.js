/* ============================================================
   PCS — Port Community System  |  Documentation Portal
   Enterprise Interactive Layer
   ============================================================ */

'use strict';

/* ── Utility ─────────────────────────────────────────────────── */
const $ = (sel, ctx = document) => ctx.querySelector(sel);
const $$ = (sel, ctx = document) => [...ctx.querySelectorAll(sel)];
const on = (el, ev, fn) => el && el.addEventListener(ev, fn);

/* ── Reading progress bar ──────────────────────────────────── */
function initReadingProgress() {
  const bar = $('.reading-progress');
  if (!bar) return;
  on(window, 'scroll', () => {
    const scrolled = window.scrollY;
    const total = document.documentElement.scrollHeight - window.innerHeight;
    bar.style.width = `${Math.min(100, (scrolled / total) * 100)}%`;
  });
}

/* ── Navbar scroll behavior ────────────────────────────────── */
function initNavbar() {
  const nav = $('.navbar');
  if (!nav) return;

  const updateNav = () => {
    nav.classList.toggle('scrolled', window.scrollY > 40);
  };
  on(window, 'scroll', updateNav);
  updateNav();
}

/* ── Active nav link on scroll ──────────────────────────────── */
function initActiveLinks() {
  const sections = $$('section[id]');
  const links = $$('.nav-links a[href^="#"]');
  if (!sections.length || !links.length) return;

  const observer = new IntersectionObserver(
    entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          links.forEach(l => l.classList.remove('active'));
          const active = links.find(l => l.getAttribute('href') === `#${entry.target.id}`);
          if (active) active.classList.add('active');
        }
      });
    },
    { rootMargin: '-30% 0px -60% 0px' }
  );
  sections.forEach(s => observer.observe(s));
}

/* ── Mobile menu ────────────────────────────────────────────── */
function initMobileMenu() {
  const hamburger = $('.hamburger');
  const menu = $('.mobile-menu');
  if (!hamburger || !menu) return;

  on(hamburger, 'click', () => {
    const open = menu.classList.toggle('open');
    hamburger.setAttribute('aria-expanded', String(open));
    document.body.style.overflow = open ? 'hidden' : '';
  });

  $$('.mobile-menu a').forEach(a => {
    on(a, 'click', () => {
      menu.classList.remove('open');
      document.body.style.overflow = '';
    });
  });
}

/* ── Scroll-reveal animations ──────────────────────────────── */
function initReveal() {
  const observer = new IntersectionObserver(
    entries => entries.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('visible'); observer.unobserve(e.target); }
    }),
    { threshold: 0.08, rootMargin: '0px 0px -40px 0px' }
  );
  $$('.reveal').forEach(el => observer.observe(el));
}

/* ── Counter animation ──────────────────────────────────────── */
function animateCounter(el, target, suffix = '') {
  const duration = 1800;
  const start = performance.now();
  const isDecimal = target % 1 !== 0;

  const step = (now) => {
    const elapsed = now - start;
    const progress = Math.min(elapsed / duration, 1);
    // Ease-out cubic
    const eased = 1 - Math.pow(1 - progress, 3);
    const current = target * eased;
    el.textContent = isDecimal
      ? current.toFixed(1) + suffix
      : Math.floor(current) + suffix;
    if (progress < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function initCounters() {
  const counters = $$('.stat-number[data-target]');
  if (!counters.length) return;

  const observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        const el = entry.target;
        const target = parseFloat(el.dataset.target);
        const suffix = el.dataset.suffix || '';
        animateCounter(el, target, suffix);
        observer.unobserve(el);
      }
    });
  }, { threshold: 0.5 });

  counters.forEach(c => observer.observe(c));
}

/* ── Copy to clipboard ──────────────────────────────────────── */
function initCopyButtons() {
  $$('[data-copy]').forEach(btn => {
    on(btn, 'click', async () => {
      const target = btn.dataset.copy;
      const source = target === 'self'
        ? btn.closest('.terminal-body')?.innerText
        : document.getElementById(target)?.innerText;
      if (!source) return;

      try {
        await navigator.clipboard.writeText(source.replace(/\n/g, '\n').trim());
        const orig = btn.textContent;
        btn.textContent = '✓ Copied';
        btn.classList.add('copied');
        setTimeout(() => { btn.textContent = orig; btn.classList.remove('copied'); }, 2000);
      } catch {
        /* fallback for non-HTTPS */
        const ta = document.createElement('textarea');
        ta.value = source; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
    });
  });
}

/* ── Endpoint accordion ─────────────────────────────────────── */
function initEndpoints() {
  $$('.endpoint-header').forEach(header => {
    on(header, 'click', () => {
      const card = header.closest('.endpoint-card');
      const wasOpen = card.classList.contains('open');
      $$('.endpoint-card.open').forEach(c => c.classList.remove('open'));
      if (!wasOpen) card.classList.add('open');
    });
  });
}

/* ── Endpoint tabs ──────────────────────────────────────────── */
function initEndpointTabs() {
  $$('.endpoint-tabs').forEach(tabBar => {
    const tabs = $$('.endpoint-tab', tabBar);

    // Single-tab bar: tab bar UI has no purpose — hide it entirely so the
    // pane content fills the full endpoint-body without a useless tab strip.
    if (tabs.length <= 1) {
      tabBar.style.display = 'none';
      // Ensure the single pane is visible
      const card = tabBar.closest('.endpoint-card');
      const pane = card && card.querySelector('.endpoint-pane');
      if (pane && !pane.classList.contains('active')) pane.classList.add('active');
      return;
    }

    tabs.forEach(tab => {
      on(tab, 'click', () => {
        const panel = tab.dataset.tab;
        const card = tab.closest('.endpoint-card');
        $$('.endpoint-tab', card).forEach(t => t.classList.remove('active'));
        $$('.endpoint-pane', card).forEach(p => p.classList.remove('active'));
        tab.classList.add('active');
        const pane = card.querySelector(`[data-pane="${panel}"]`);
        if (pane) pane.classList.add('active');
        announce(`${panel} tab selected`);
      });
    });
  });
}

/* ── API sidebar navigation ─────────────────────────────────── */
function initApiNav() {
  $$('.api-nav-link[data-endpoint]').forEach(link => {
    on(link, 'click', () => {
      const id = link.dataset.endpoint;
      const card = document.getElementById(id);
      if (!card) return;

      $$('.api-nav-link').forEach(l => l.classList.remove('active'));
      link.classList.add('active');

      // Open the card if not open
      if (!card.classList.contains('open')) {
        $$('.endpoint-card.open').forEach(c => c.classList.remove('open'));
        card.classList.add('open');
      }
      card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });
}

/* ── Architecture node interaction ──────────────────────────── */
function initArchNodes() {
  $$('.arch-node, .flow-node').forEach(node => {
    const tip = node.dataset.tip;
    on(node, 'mouseenter', () => {
      if (tip) node.setAttribute('title', tip);
    });

    on(node, 'click', () => {
      node.style.transition = 'transform 0.15s ease';
      node.style.transform = 'scale(0.95)';
      setTimeout(() => { node.style.transform = ''; }, 200);
    });
  });
}

/* ── Back to top ─────────────────────────────────────────────── */
function initBackToTop() {
  const btn = $('.back-to-top');
  if (!btn) return;

  on(window, 'scroll', () => {
    btn.classList.toggle('visible', window.scrollY > 400);
  });

  on(btn, 'click', () => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });
}

/* ── Changelog accordion ────────────────────────────────────── */
function initChangelog() {
  $$('.changelog-entry[data-collapsible]').forEach(entry => {
    const toggle = entry.querySelector('.entry-toggle');
    const body = entry.querySelector('.entry-content');
    if (!toggle || !body) return;

    on(toggle, 'click', () => {
      const open = body.style.display !== 'none';
      body.style.display = open ? 'none' : 'block';
      toggle.textContent = open ? '▶' : '▼';
    });
  });
}

/* ── Smooth scroll for anchor links ─────────────────────────── */
function initSmoothScroll() {
  $$('a[href^="#"]').forEach(a => {
    on(a, 'click', e => {
      const id = a.getAttribute('href').slice(1);
      const target = document.getElementById(id);
      if (!target) return;
      e.preventDefault();
      const offset = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--nav-h') || '64');
      const top = target.getBoundingClientRect().top + window.scrollY - offset - 16;
      window.scrollTo({ top, behavior: 'smooth' });
    });
  });
}

/* ── Live clock (Arabia Standard Time) ──────────────────────── */
function initLiveClock() {
  const el = $('#live-time');
  if (!el) return;

  const update = () => {
    const now = new Date();
    const ast = new Date(now.toLocaleString('en-US', { timeZone: 'Asia/Riyadh' }));
    el.textContent = ast.toLocaleTimeString('en-US', {
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
    }) + ' AST';
  };
  update();
  setInterval(update, 1000);
}

/* ── Tab system (generic) ──────────────────────────────────── */
function initTabs() {
  $$('[data-tabs]').forEach(container => {
    $$('[data-tab-btn]', container).forEach(btn => {
      on(btn, 'click', () => {
        const tab = btn.dataset.tabBtn;
        $$('[data-tab-btn]', container).forEach(b => b.classList.remove('active'));
        $$('[data-tab-panel]', container).forEach(p => {
          p.classList.toggle('active', p.dataset.tabPanel === tab);
          p.style.display = p.dataset.tabPanel === tab ? 'block' : 'none';
        });
        btn.classList.add('active');
      });
    });
    // Init first tab
    const first = $('[data-tab-btn]', container);
    if (first) first.click();
  });
}

/* ── Keyboard navigation ────────────────────────────────────── */
function initKeyboard() {
  on(document, 'keydown', e => {
    if (e.key === 'Escape') {
      const menu = $('.mobile-menu');
      if (menu?.classList.contains('open')) {
        menu.classList.remove('open');
        document.body.style.overflow = '';
      }
      $$('.endpoint-card.open').forEach(c => c.classList.remove('open'));
    }
    // Cmd/Ctrl+K — focus search (if implemented)
    if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
      e.preventDefault();
      const search = $('#search-input');
      if (search) search.focus();
    }
  });
}

/* ── Announce dynamic changes for screen readers ─────────────── */
function announce(message) {
  let live = $('#aria-live');
  if (!live) {
    live = document.createElement('div');
    live.id = 'aria-live';
    live.setAttribute('aria-live', 'polite');
    live.setAttribute('aria-atomic', 'true');
    live.style.cssText = 'position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0,0,0,0)';
    document.body.appendChild(live);
  }
  live.textContent = '';
  requestAnimationFrame(() => { live.textContent = message; });
}

/* ── Main init ──────────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  initReadingProgress();
  initNavbar();
  initActiveLinks();
  initMobileMenu();
  initReveal();
  initCounters();
  initCopyButtons();
  initEndpoints();
  initEndpointTabs();
  initApiNav();
  initArchNodes();
  initBackToTop();
  initChangelog();
  initSmoothScroll();
  initLiveClock();
  initTabs();
  initKeyboard();

  // Open first endpoint by default
  const firstEndpoint = $('.endpoint-card');
  if (firstEndpoint) firstEndpoint.classList.add('open');

  // First API nav link active by default
  const firstApiLink = $('.api-nav-link');
  if (firstApiLink) firstApiLink.classList.add('active');

  console.info(
    '%cPCS Port Community System%c Documentation Portal\n%cv1.0.0 — King Abdulaziz Port, Dammam',
    'color:#f59e0b;font-weight:800;font-size:14px',
    'color:#94a3b8;font-size:13px',
    'color:#64748b;font-size:11px'
  );
});
