'use client'

import { useCallback, useEffect, useMemo, useSyncExternalStore } from 'react'
import { progressManager } from './progressManager'
import type { ProgressState } from './progressTypes'

const EMPTY_OPERATIONS: ProgressState[] = []
const getServerUndefined = (): ProgressState | undefined => undefined
const getServerEmptyList = (): ProgressState[] => EMPTY_OPERATIONS

/**
 * Subscribe to a single tracked operation by ID with strict isolation from sibling operations.
 */
export function useOperationProgress(operationId?: string | null): ProgressState | undefined {
  const getSnapshot = useCallback(
    () => progressManager.getOperation(operationId),
    [operationId],
  )
  return useSyncExternalStore(
    progressManager.subscribe,
    getSnapshot,
    getServerUndefined,
  )
}

/**
 * Subscribe to a fixed list or type-filtered set of concurrent operations.
 */
export function useOperationsList(operationIds?: string[]): ProgressState[] {
  const key = operationIds ? operationIds.join('|') : '*'
  const getSnapshot = useCallback(() => progressManager.getAllOperations(), [])
  const allSnapshot = useSyncExternalStore(
    progressManager.subscribe,
    getSnapshot,
    getServerEmptyList,
  )

  return useMemo(() => {
    if (!operationIds) return allSnapshot
    if (operationIds.length === 0) return EMPTY_OPERATIONS
    const allowed = new Set(operationIds)
    return allSnapshot.filter((op) => allowed.has(op.operationId))
  }, [allSnapshot, key]) // eslint-disable-line react-hooks/exhaustive-deps
}

/**
 * Clean up any backend stream/timer subscription owned by an operation on unmount
 * without mutating backend completion.
 */
export function useProgressUnmountCleanup(operationIds: string[]): void {
  const joined = operationIds.join('|')
  useEffect(() => {
    return () => {
      for (const id of operationIds) {
        progressManager.cleanupOperation(id, false)
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joined])
}
