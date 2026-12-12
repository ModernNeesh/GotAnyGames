import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const supabaseUrl = env.VITE_SUPABASE_URL?.trim() || env.SUPABASE_URL?.trim() || ''
  const supabaseAnonKey = env.VITE_SUPABASE_ANON_KEY?.trim() || env.SUPABASE_ANON_KEY?.trim() || ''

  if (command === 'build') {
    const missing = [
      !supabaseUrl && 'VITE_SUPABASE_URL (or SUPABASE_URL)',
      !supabaseAnonKey && 'VITE_SUPABASE_ANON_KEY (or SUPABASE_ANON_KEY)',
    ].filter(Boolean)

    if (missing.length) {
      throw new Error(
        `Missing required frontend configuration: ${missing.join(', ')}. ` +
        'Set these environment variables for the deployment environment in Vercel, then rebuild.',
      )
    }
  }

  return {
    plugins: [react()],
    // Map the integration's public settings explicitly; keep Vite's default env prefix.
    define: {
      'import.meta.env.VITE_SUPABASE_URL': JSON.stringify(supabaseUrl),
      'import.meta.env.VITE_SUPABASE_ANON_KEY': JSON.stringify(supabaseAnonKey),
    },
    server: {
      host: true,
      port: 5173,
    },
  }
})
