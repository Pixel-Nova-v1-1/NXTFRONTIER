import { MutationObserver } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Subject, SubjectDetail } from '@/lib/types/novastudy'
import { queryClient } from './query-client'
import { novaApi } from './novastudy'

vi.mock('./novastudy', () => ({
  novaApi: { createSubject: vi.fn(), getSubject: vi.fn() },
}))

const subject: Subject = {
  id: 'sub_1',
  user_id: 'student_default',
  name: 'Calculus',
  description: 'Derivatives and Integrals',
  color_token: 'fern',
  material_count: 0,
  concept_count: 0,
  mastery_percent: 0,
  created_at: '2026-01-01',
  updated_at: '2026-01-01',
}

const subjectDetail: SubjectDetail = {
  ...subject,
  materials: [],
  concepts: [],
  prerequisites: [],
}

const input = { name: subject.name }
const httpError = (status: number) =>
  Object.assign(new Error(`HTTP ${status}`), {
    isAxiosError: true,
    response: { status },
  })

afterEach(() => {
  queryClient.clear()
  vi.resetAllMocks()
})

describe('shared query client retry policy', () => {
  it.each([
    ['a gateway error', httpError(502)],
    ['a lost response', new Error('Network Error')],
    ['a validation error', httpError(422)],
  ])('does not repeat a mutation after %s', async (_, error) => {
    vi.mocked(novaApi.createSubject).mockRejectedValue(error)
    const mutation = new MutationObserver(queryClient, {
      mutationFn: () => novaApi.createSubject(input),
    })

    await expect(mutation.mutate()).rejects.toBe(error)
    expect(novaApi.createSubject).toHaveBeenCalledExactlyOnceWith(input)
  })

  it('still retries a transient read failure', async () => {
    vi.mocked(novaApi.getSubject)
      .mockRejectedValueOnce(httpError(503))
      .mockRejectedValueOnce(httpError(503))
      .mockResolvedValue(subjectDetail)

    await expect(
      queryClient.fetchQuery({
        queryKey: ['subjects', subject.id],
        queryFn: () => novaApi.getSubject(subject.id),
        retryDelay: 0,
      })
    ).resolves.toEqual(subjectDetail)
    expect(novaApi.getSubject).toHaveBeenCalledTimes(3)
  })

  it('does not retry a 404 item read', async () => {
    const error = httpError(404)
    vi.mocked(novaApi.getSubject).mockRejectedValue(error)

    await expect(
      queryClient.fetchQuery({
        queryKey: ['subjects', subject.id],
        queryFn: () => novaApi.getSubject(subject.id),
        retryDelay: 0,
      })
    ).rejects.toBe(error)
    expect(novaApi.getSubject).toHaveBeenCalledExactlyOnceWith(subject.id)
  })
})
