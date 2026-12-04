import axios from 'axios'
import { progressManager } from './progressManager'
import type { ProgressState, StartOperationOptions } from './progressTypes'

function extractFriendlyError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = (err.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof detail === 'string' && detail.trim()) return detail
    if (err.message) return err.message
  }
  if (err instanceof Error && err.message) return err.message
  return 'Unexpected error occurred while processing.'
}

export async function runTrackedOperation<T>(
  options: StartOperationOptions,
  executor: (ctx: {
    operationId: string
    signal: AbortSignal
    update: (patch: Partial<Omit<ProgressState, 'operationId' | 'startedAt' | 'seq'>>) => void
  }) => Promise<T>,
  completion?: {
    stageLabel?: string
    description?: string
    getResultId?: (result: T) => string | undefined
  },
): Promise<T> {
  const { operationId, signal, runNonce } = progressManager.startOperation(options)
  const unsubscribe = progressManager.subscribeToBackendProgress(operationId, runNonce)

  try {
    const result = await executor({
      operationId,
      signal,
      update: (patch) => progressManager.updateOperation(operationId, patch, runNonce),
    })
    progressManager.completeOperation(
      operationId,
      completion?.stageLabel ?? 'Completed',
      completion?.description,
      completion?.getResultId?.(result),
      runNonce,
    )
    return result
  } catch (err) {
    const isCancelled =
      signal.aborted ||
      (axios.isAxiosError(err) && err.code === 'ERR_CANCELED') ||
      (err instanceof Error && err.name === 'AbortError')

    if (isCancelled) {
      progressManager.cancelOperation(operationId, 'Cancelled by user')
    } else {
      progressManager.failOperation(operationId, extractFriendlyError(err), 'Operation failed', runNonce)
    }
    throw err
  } finally {
    unsubscribe()
  }
}
