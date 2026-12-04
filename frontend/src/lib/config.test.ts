import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { getApiUrl, getConfig, resetConfig } from './config'

describe('Config Priority', () => {
  const originalEnv = process.env
  const originalFetch = global.fetch
  const fetchMock = vi.fn()

  beforeEach(() => {
    vi.resetModules()
    resetConfig()
    process.env = { ...originalEnv }
    fetchMock.mockReset()
    global.fetch = fetchMock
  })

  afterEach(() => {
    vi.useRealTimers()
    process.env = originalEnv
    global.fetch = originalFetch
  })

  it('shares concurrent checks, reuses a recent result and checks again after expiry', async () => {
    vi.useFakeTimers()
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({}) })
    await Promise.all([getConfig(), getApiUrl(), getConfig()])
    await getConfig()
    expect(fetchMock).toHaveBeenCalledTimes(2)
    vi.advanceTimersByTime(60_001)
    await getConfig()
    expect(fetchMock).toHaveBeenCalledTimes(4)
  })

  it('can reconnect after a failed configuration check', async () => {
    fetchMock.mockResolvedValueOnce({ ok: true, json: async () => ({}) })
      .mockResolvedValueOnce({ ok: false, status: 503 })
    await expect(getConfig()).rejects.toThrow('503')
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ dbStatus: 'online' }) })
    await expect(getConfig()).resolves.toMatchObject({ dbStatus: 'online' })
  })

  it('should prioritize runtime config over everything else', async () => {
    // Setup: Env var set, Runtime config returns explicit value
    process.env.NEXT_PUBLIC_API_URL = 'http://env-url.com'
    
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ apiUrl: 'http://runtime-url.com' }),
    } as Response)

    // Mock the second fetch call (api/config check)
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(url).toBe('http://runtime-url.com')
  })

  it('should fall back to env var if runtime config returns empty/null', async () => {
    // Setup: Env var set, Runtime config returns empty string (simulating not set)
    process.env.NEXT_PUBLIC_API_URL = 'http://env-url.com'
    
    // First fetch: /config returns empty apiUrl
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ apiUrl: '' }),
    } as Response)

    // Second fetch: api/config check using env url
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(url).toBe('http://env-url.com')
  })

  it('should fall back to env var if runtime config returns empty object', async () => {
    // Setup: Env var set, Runtime config returns empty object
    process.env.NEXT_PUBLIC_API_URL = 'http://env-url.com'
    
    // First fetch: /config returns {}
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({}), // Missing apiUrl
    } as Response)

    // Second fetch: api/config check using env url
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(url).toBe('http://env-url.com')
  })

  it('should use default (relative path) if both runtime and env are missing', async () => {
    // Setup: Env var NOT set, Runtime config returns empty
    delete process.env.NEXT_PUBLIC_API_URL
    
    // First fetch: /config returns empty
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ apiUrl: '' }),
    } as Response)

    // Second fetch: api/config check using default relative path
    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(url).toBe('')
  })

  it('should not double the /api segment when the API URL already ends with /api', async () => {
    process.env.NEXT_PUBLIC_API_URL = '/api'

    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ apiUrl: '' }),
    } as Response)

    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(fetchMock).toHaveBeenLastCalledWith('/api/config', expect.anything())
    // Callers append /api themselves (API client, auth store), so it is not kept
    expect(url).toBe('')
  })

  it('should drop a trailing /api from an absolute API URL', async () => {
    process.env.NEXT_PUBLIC_API_URL = 'http://localhost:5055/api/'

    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ apiUrl: '' }),
    } as Response)

    fetchMock.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ version: '1.0.0' }),
    } as Response)

    const url = await getApiUrl()
    expect(fetchMock).toHaveBeenLastCalledWith('http://localhost:5055/api/config', expect.anything())
    expect(url).toBe('http://localhost:5055')
  })
})
