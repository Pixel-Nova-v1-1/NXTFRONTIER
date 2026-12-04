'use client'

import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { getConfig } from '@/lib/config'

let cachedClient: SupabaseClient | null = null
let clientPromise: Promise<SupabaseClient | null> | null = null

/**
 * Lazily instantiate the client-side Supabase SDK using ONLY the public URL and
 * publishable anon key returned by /api/config. Privileged service-role keys
 * and database credentials are never sent to the browser.
 */
export async function getSupabaseBrowserClient(): Promise<SupabaseClient | null> {
  if (cachedClient) return cachedClient
  if (clientPromise) return clientPromise

  clientPromise = (async () => {
    const cfg = await getConfig()
    if (!cfg.supabaseAuthEnabled || !cfg.supabaseUrl || !cfg.supabaseAnonKey) {
      return null
    }
    if (cachedClient) return cachedClient
    cachedClient = createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    })
    return cachedClient
  })()

  try {
    return await clientPromise
  } finally {
    clientPromise = null
  }
}
