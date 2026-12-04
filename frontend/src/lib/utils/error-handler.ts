import { isAxiosError } from 'axios'

export function isNotFoundError(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 404
}

export function formatApiError(error: unknown): string {
  if (typeof error === 'string') return error
  const err = error as {
    response?: { data?: { detail?: string } }
    detail?: string
    message?: string
  }
  const detail = err?.response?.data?.detail || err?.detail || err?.message
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  return 'An unexpected error occurred'
}
