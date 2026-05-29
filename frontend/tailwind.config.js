/** @type {import('tailwindcss').Config} */
export default {
  content: [
    './index.html',
    './src/**/*.{js,jsx,ts,tsx}',
  ],

  safelist: [
    { pattern: /^bg-(primary|secondary|success|warning|danger)-(50|100|200|300|400|500|600|700|800|900)$/ },
    { pattern: /^text-(primary|secondary|success|warning|danger)-(50|100|200|300|400|500|600|700|800|900)$/ },
    { pattern: /^border-(primary|secondary|success|warning|danger)-(50|100|200|300|400|500|600|700|800|900)$/ },
    { pattern: /^ring-(primary|secondary|success|warning|danger)-(100|200|300|400|500|600)$/ },
  ],

  theme: {
    extend: {
      // ── Brand colours ────────────────────────────────────────────────────────
      colors: {
        // Deep maritime blue — primary actions, navigation, key CTA buttons
        primary: {
          50:  '#EBF1FD',
          100: '#CFDDF9',
          200: '#9EBBF4',
          300: '#6D99EE',
          400: '#3C77E9',
          500: '#2263D4',
          600: '#1450AE',
          700: '#0B3D91',   // ← brand anchor (#0B3D91)
          800: '#082D6A',
          900: '#051E47',
          950: '#020F24',
        },

        // Steel gray — secondary text, borders, inactive states
        secondary: {
          50:  '#F7F8FA',   // ← page background (#F7F8FA)
          100: '#EDF0F5',
          200: '#D5DCE8',
          300: '#B2BDD1',
          400: '#8A9AB8',
          500: '#6679A0',
          600: '#4A5568',   // ← brand anchor (#4A5568)
          700: '#3B4459',
          800: '#2D3447',
          900: '#1E2335',
        },

        // Operational green — berthed vessels, cleared cargo, success states
        success: {
          50:  '#EAFAEA',
          100: '#C5EEC5',
          200: '#90DD90',
          300: '#5BCB5B',
          400: '#3AB83A',
          500: '#2D9E2D',
          600: '#278527',
          700: '#2D7A2D',   // ← brand anchor (#2D7A2D)
          800: '#1E561E',
          900: '#143914',
        },

        // Alert amber — expected vessels, pending customs, warnings
        warning: {
          50:  '#FFFBEB',
          100: '#FEF3C7',
          200: '#FDE68A',
          300: '#FCD34D',
          400: '#FBBF24',
          500: '#F59E0B',
          600: '#D97706',   // ← brand anchor (#D97706)
          700: '#B45309',
          800: '#92400E',
          900: '#78350F',
        },

        // Critical red — dangerous goods, holds, alerts, errors
        danger: {
          50:  '#FFF5F5',
          100: '#FED7D7',
          200: '#FEB2B2',
          300: '#FC8181',
          400: '#F56565',
          500: '#E53E3E',
          600: '#C53030',   // ← brand anchor (#C53030)
          700: '#9B2C2C',
          800: '#822727',
          900: '#63171B',
        },

        // Surface aliases for semantic use in layouts
        surface: '#F7F8FA',       // page background
        'surface-card': '#FFFFFF',
        'surface-raised': '#EDF0F5',
      },

      // ── Typography ────────────────────────────────────────────────────────────
      fontFamily: {
        sans: [
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'sans-serif',
        ],
        mono: [
          'JetBrains Mono',
          'ui-monospace',
          'SFMono-Regular',
          'Menlo',
          'monospace',
        ],
      },

      fontSize: {
        // Vessel call metadata — compact but readable on operations dashboards
        '2xs': ['0.625rem', { lineHeight: '0.875rem' }],
      },

      // ── Spacing ───────────────────────────────────────────────────────────────
      spacing: {
        18: '4.5rem',
        22: '5.5rem',
        72: '18rem',
        84: '21rem',
        96: '24rem',
      },

      // ── Shadows — cards, panels, modals ─────────────────────────────────────
      boxShadow: {
        card:   '0 1px 3px 0 rgb(0 0 0 / 0.04), 0 1px 2px -1px rgb(0 0 0 / 0.04)',
        panel:  '0 4px 6px -1px rgb(0 0 0 / 0.06), 0 2px 4px -2px rgb(0 0 0 / 0.06)',
        modal:  '0 20px 25px -5px rgb(0 0 0 / 0.1), 0 8px 10px -6px rgb(0 0 0 / 0.1)',
        'inner-sm': 'inset 0 1px 2px 0 rgb(0 0 0 / 0.05)',
      },

      // ── Border radius ─────────────────────────────────────────────────────────
      borderRadius: {
        '4xl': '2rem',
      },

      // ── Animations used in the port ops UI ───────────────────────────────────
      keyframes: {
        'fade-in': {
          from: { opacity: 0, transform: 'translateY(4px)' },
          to:   { opacity: 1, transform: 'translateY(0)' },
        },
        'slide-in-right': {
          from: { opacity: 0, transform: 'translateX(16px)' },
          to:   { opacity: 1, transform: 'translateX(0)' },
        },
        // Used on status badge when a vessel transitions state
        'pulse-once': {
          '0%, 100%': { opacity: 1 },
          '50%':       { opacity: 0.5 },
        },
      },
      animation: {
        'fade-in':       'fade-in 0.2s ease-out',
        'slide-in-right':'slide-in-right 0.25s ease-out',
        'pulse-once':    'pulse-once 0.6s ease-in-out 1',
      },

      // ── Screens — match common ops-centre monitor widths ─────────────────────
      screens: {
        '3xl': '1920px',  // full HD control-room monitors
      },
    },
  },

  plugins: [
    require('@tailwindcss/forms'),
  ],
}
