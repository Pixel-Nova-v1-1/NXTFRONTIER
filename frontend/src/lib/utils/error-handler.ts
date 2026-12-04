import { isAxiosError } from 'axios'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function getErrorMessage(detail: unknown): string | null {
  if (typeof detail === 'string' && detail.trim()) return detail

  if (Array.isArray(detail)) {
    const messages = detail
      .map(getErrorMessage)
      .filter((message): message is string => message !== null)
    return messages.length ? messages.join('; ') : null
  }

  if (isRecord(detail) && typeof detail.msg === 'string' && detail.msg.trim()) {
    return detail.msg
  }

  return null
}

export function isNotFoundError(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 404
}

<<<<<<< Updated upstream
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
=======
export function formatApiError(
  error: unknown,
  fallback = 'An unexpected error occurred'
): string {
  if (typeof error === 'string') return error

  const err = isRecord(error) ? error : null
  const response = isRecord(err?.response) ? err.response : null
  const data = isRecord(response?.data) ? response.data : null
  const detail = data?.detail ?? err?.detail ?? err?.message

  return getErrorMessage(detail) ?? fallback
>>>>>>> Stashed changes
}
