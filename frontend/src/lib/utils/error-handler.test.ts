import { describe, expect, it } from 'vitest'
import { formatApiError, isNotFoundError } from './error-handler'

describe('formatApiError', () => {
  it('extracts FastAPI detail message', () => {
    expect(
      formatApiError({ response: { data: { detail: 'Subject not found' } } })
    ).toBe('Subject not found')
  })

  it('returns fallback for unknown error', () => {
    expect(formatApiError({})).toBe('An unexpected error occurred')
  })
})

describe('isNotFoundError', () => {
  it('identifies 404 axios errors', () => {
    expect(isNotFoundError({ isAxiosError: true, response: { status: 404 } })).toBe(true)
    expect(isNotFoundError({ isAxiosError: true, response: { status: 500 } })).toBe(false)
  })
})
