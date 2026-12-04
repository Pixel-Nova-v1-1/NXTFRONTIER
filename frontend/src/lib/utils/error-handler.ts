import { isAxiosError } from 'axios'

export function isNotFoundError(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 404
}

export function formatApiError(error: unknown, fallback = 'An unexpected error occurred'): string {
  if (typeof error === 'string') return error
  const err = error as {
    response?: { data?: { detail?: unknown } }
    detail?: unknown
    message?: string
  }
  const detail = err?.response?.data?.detail || err?.detail || err?.message
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue: { msg?: unknown } | null) => issue?.msg)
      .filter((message): message is string => typeof message === 'string' && Boolean(message.trim()))
    if (messages.length) return messages.join(' ')
  }
  return fallback
}
