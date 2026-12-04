import { describe, expect, it } from 'vitest'
import { formatApiError, isNotFoundError } from './error-handler'

describe('formatApiError', () => {
  it('extracts FastAPI detail message', () => {
    expect(
      formatApiError({ response: { data: { detail: 'Subject not found' } } })
    ).toBe('Subject not found')
  })

  it('formats FastAPI validation details without exposing input values', () => {
    expect(
      formatApiError({
        detail: [
          { type: 'missing', loc: ['body', 'email'], msg: 'Field required', input: { password: 'secret' } },
          { type: 'string_too_short', loc: ['body', 'password'], msg: 'Password is too short' },
        ],
      })
    ).toBe('Field required; Password is too short')
  })

  it('uses the supplied fallback when the error has no readable detail', () => {
    expect(formatApiError({ detail: [{ type: 'missing' }] }, 'Sign up failed.')).toBe('Sign up failed.')
  })

  it('returns fallback for unknown error', () => {
    expect(formatApiError({})).toBe('An unexpected error occurred')
  })

  it('extracts readable messages from FastAPI validation errors', () => {
    expect(formatApiError({
      detail: [
        { loc: ['body', 'password'], msg: 'Password must have at least 6 characters', input: 'short' },
        { loc: ['body', 'email'], msg: 'Email is required' },
      ],
    })).toBe('Password must have at least 6 characters; Email is required')
  })

  it('uses the supplied fallback when validation details have no readable messages', () => {
    expect(formatApiError({ detail: [null, { msg: {} }] }, 'Sign up failed.')).toBe('Sign up failed.')
  })
})

describe('isNotFoundError', () => {
  it('identifies 404 axios errors', () => {
    expect(isNotFoundError({ isAxiosError: true, response: { status: 404 } })).toBe(true)
    expect(isNotFoundError({ isAxiosError: true, response: { status: 500 } })).toBe(false)
  })
})
