import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { progressManager } from './progressManager'

describe('progressManager', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    for (const op of progressManager.getAllOperations()) {
      progressManager.cleanupOperation(op.operationId, true)
    }
    vi.useRealTimers()
  })

  it('starts below 100, keeps updates monotonic, and hits 100 only on completeOperation', () => {
    const { operationId, runNonce } = progressManager.startOperation({
      operationType: 'document_upload',
      title: 'lecture.pdf',
      mode: 'determinate',
      percent: 5,
      stageLabel: 'Uploading document',
    })

    expect(progressManager.getOperation(operationId)?.percent).toBe(5)

    // Attempt stale backwards update or premature 100 while processing -> clamped
    progressManager.updateOperation(operationId, { percent: 2, stageLabel: 'Validating' }, runNonce)
    expect(progressManager.getOperation(operationId)?.percent).toBe(5)

    progressManager.updateOperation(
      operationId,
      { lifecycle: 'processing', percent: 100, stageLabel: 'Saving' },
      runNonce,
    )
    expect(progressManager.getOperation(operationId)?.percent).toBe(99)

    progressManager.completeOperation(operationId, 'Document ready', 'Stored', 'mat_1', runNonce)
    const done = progressManager.getOperation(operationId)
    expect(done?.lifecycle).toBe('completed')
    expect(done?.percent).toBe(100)
  })

  it('bounds stage_estimated automatic easing strictly below stageMax and 100', () => {
    const { operationId } = progressManager.startOperation({
      operationType: 'tutor',
      mode: 'stage_estimated',
      lifecycle: 'processing',
      percent: 45,
      stage: 'generating',
      stageLabel: 'Generating response',
      stageMin: 45,
      stageMax: 85,
    })

    for (let i = 0; i < 40; i += 1) {
      vi.advanceTimersByTime(500)
    }

    const state = progressManager.getOperation(operationId)
    expect(state?.percent).toBeGreaterThan(45)
    expect(state?.percent).toBeLessThan(85)
    expect(state?.lifecycle).toBe('processing')
  })

  it('stops on failure without hitting 100 and keeps concurrent operations isolated', () => {
    const opA = progressManager.startOperation({
      operationId: 'op_a',
      operationType: 'document_upload',
      stageLabel: 'Uploading A',
      percent: 12,
    })
    const opB = progressManager.startOperation({
      operationId: 'op_b',
      operationType: 'quiz_generation',
      stageLabel: 'Generating Quiz B',
      percent: 35,
    })

    progressManager.failOperation(opA.operationId, 'OCR failed', 'Extraction error', opA.runNonce)
    progressManager.completeOperation(opB.operationId, 'Quiz ready', undefined, 'quiz_1', opB.runNonce)

    expect(progressManager.getOperation('op_a')?.lifecycle).toBe('failed')
    expect(progressManager.getOperation('op_a')?.percent).toBeLessThan(100)
    expect(progressManager.getOperation('op_a')?.error).toBe('OCR failed')

    expect(progressManager.getOperation('op_b')?.lifecycle).toBe('completed')
    expect(progressManager.getOperation('op_b')?.percent).toBe(100)
  })

  it('ignores stale updates from a superseded runNonce and supports cancellation', () => {
    const first = progressManager.startOperation({
      operationId: 'op_retry',
      operationType: 'mind_map',
      stageLabel: 'Mapping',
      percent: 20,
    })
    const second = progressManager.startOperation({
      operationId: 'op_retry',
      operationType: 'mind_map',
      stageLabel: 'Mapping retry',
      percent: 10,
    })

    // Old run cannot mutate restarted run
    progressManager.updateOperation('op_retry', { percent: 88 }, first.runNonce)
    expect(progressManager.getOperation('op_retry')?.percent).toBe(10)

    progressManager.cancelOperation('op_retry', 'User cancelled')
    expect(second.signal.aborted).toBe(true)
    expect(progressManager.getOperation('op_retry')?.lifecycle).toBe('cancelled')
    expect(progressManager.getOperation('op_retry')?.percent).toBeLessThan(100)
  })
})
