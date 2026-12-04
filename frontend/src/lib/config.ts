import { AppConfig, BackendConfigResponse } from '@/lib/types/config'

const BUILD_TIME = new Date().toISOString()

let config: AppConfig | null = null
let configPromise: Promise<AppConfig> | null = null
let checkedAt = 0
const CONFIG_TTL_MS = 60_000

export async function getApiUrl(): Promise<string> {
  if (config) return config.apiUrl
  const cfg = await getConfig()
  return cfg.apiUrl
}

export async function getConfig(): Promise<AppConfig> {
  if (config && Date.now() - checkedAt < CONFIG_TTL_MS) return config
  if (configPromise) return configPromise
  const request = fetchConfig()
  configPromise = request
  try {
    const result = await request
    if (configPromise === request) {
      config = result
      checkedAt = Date.now()
    }
    return result
  } finally {
    if (configPromise === request) configPromise = null
  }
}

async function fetchConfig(): Promise<AppConfig> {
  let runtimeApiUrl: string | null = null
  try {
    const runtimeResponse = await fetch('/config', { cache: 'no-store' })
    if (runtimeResponse.ok) {
      const runtimeData = await runtimeResponse.json()
      runtimeApiUrl = runtimeData.apiUrl || null
    }
  } catch {
    // Fallback to relative path proxy
  }

  const envApiUrl = process.env.NEXT_PUBLIC_API_URL
  const selectedUrl = runtimeApiUrl ?? envApiUrl ?? ''
  const baseUrl = selectedUrl.replace(/\/api\/?$/, '')

  const response = await fetch(`${baseUrl}/api/config`, { cache: 'no-store' })
  if (!response.ok) {
    throw new Error(`API config endpoint returned status ${response.status}`)
  }

  const data: BackendConfigResponse = await response.json()
  return {
    apiUrl: baseUrl,
    version: data.version || '1.0.0',
    buildTime: BUILD_TIME,
    dbStatus: data.dbStatus,
    supabaseConfigured: data.supabaseConfigured,
    supabaseAuthEnabled: data.supabaseAuthEnabled,
    supabaseUrl: data.supabaseUrl,
    supabaseAnonKey: data.supabaseAnonKey,
    geminiConfigured: data.geminiConfigured,
    geminiModel: data.geminiModel,
  }
}

export function resetConfig(): void {
  config = null
  configPromise = null
}
