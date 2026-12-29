/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#050814',
          900: '#090F22',
          850: '#0E162E',
          800: '#131E3A',
          750: '#192647',
          700: '#223157',
        },
        brand: {
          purple: '#8B5CF6',
          violet: '#7C3AED',
          fuchsia: '#C084FC',
          indigo: '#6366F1',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      boxShadow: {
        glowPurple: '0 0 28px -8px rgba(139, 92, 246, 0.45)',
        glowCyan: '0 0 24px -8px rgba(34, 211, 238, 0.35)',
        glowRed: '0 0 24px -8px rgba(239, 68, 68, 0.4)',
        card: '0 10px 30px -12px rgba(2, 6, 23, 0.75)',
      },
      backgroundImage: {
        'purple-grad': 'linear-gradient(135deg, #7C3AED 0%, #9333EA 55%, #4F46E5 100%)',
        'navy-mesh':
          'radial-gradient(circle at 12% 10%, rgba(124, 58, 237, 0.16), transparent 40%), radial-gradient(circle at 88% 85%, rgba(56, 189, 248, 0.12), transparent 40%)',
      },
    },
  },
  plugins: [],
};
