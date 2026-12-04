export interface BackendConfigResponse {
  appName?: string
  version: string
  dbStatus?: 'online' | 'offline'
  dbBackend?: 'supabase_postgres' | 'sqlite'
  supabaseConfigured?: boolean
  supabaseAuthEnabled?: boolean
  supabaseUrl?: string | null
  supabaseAnonKey?: string | null
  geminiConfigured?: boolean
  geminiModel?: string
  geminiEmbeddingModel?: string
}

export interface AppConfig {
  apiUrl: string
  version: string
  buildTime: string
  dbStatus?: 'online' | 'offline'
  supabaseConfigured?: boolean
  supabaseAuthEnabled?: boolean
  supabaseUrl?: string | null
  supabaseAnonKey?: string | null
  geminiConfigured?: boolean
  geminiModel?: string
}

export interface ConnectionError {
  type: 'api-unreachable' | 'database-offline'
  details?: {
    message?: string
    technicalMessage?: string
    stack?: string
    attemptedUrl?: string
  }
}
