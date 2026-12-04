import { getApiUrl } from '@/lib/config'
import { getAuthToken } from '@/lib/auth-token'
import {
  BackendProgressEvent,
  createOperationId,
  isTerminalLifecycle,
  OPERATION_INITIAL_PRESETS,
  OperationLifecycle,
  ProgressMode,
  ProgressState,
  StartOperationOptions,
} from './progressTypes'

type Listener = () => void

interface OperationRuntime {
  abortController?: AbortController
  streamAbortController?: AbortController
  pollTimer?: ReturnType<typeof setTimeout>
  estimateTimer?: ReturnType<typeof setInterval>
  runNonce: number
  lastBackendSeq: number
}

/**
 * Clamp any non-completed progress below 100 so incomplete or failed states
 * can never report false completion.
 */
function clampPercent(percent: number, lifecycle: OperationLifecycle): number {
  const safe = Number.isFinite(percent) ? percent : 0
  if (lifecycle === 'completed') return 100
  return Math.max(0, Math.min(99, Math.round(safe)))
}

function parseSseDataBlocks(buffer: string): { events: string[]; remainder: string } {
  const normalized = buffer.replace(/\r\n/g, '\n')
  const parts = normalized.split('\n\n')
  const remainder = parts.pop() ?? ''
  const events: string[] = []
  for (const block of parts) {
    const dataLines = block
      .split('\n')
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart())
    if (dataLines.length > 0) {
      events.push(dataLines.join('\n'))
    }
  }
  return { events, remainder }
}

class ProgressManager {
  private states = new Map<string, ProgressState>()
  private allSnapshot: ProgressState[] = []
  private runtimes = new Map<string, OperationRuntime>()
  private listeners = new Set<Listener>()
  private globalNonce = 0

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  private emitChange(): void {
    this.allSnapshot = Array.from(this.states.values())
    for (const listener of this.listeners) {
      listener()
    }
  }

  getOperation(operationId?: string | null): ProgressState | undefined {
    if (!operationId) return undefined
    return this.states.get(operationId)
  }

  getAllOperations(): ProgressState[] {
    return this.allSnapshot
  }

  /**
   * Initialize or restart an operation, returning its AbortSignal & runtime metadata.
   */
  startOperation(options: StartOperationOptions): {
    operationId: string
    signal: AbortSignal
    runNonce: number
  } {
    const operationId = options.operationId || createOperationId(options.operationType)
    this.clearRuntime(operationId)

    const preset = OPERATION_INITIAL_PRESETS[options.operationType] ?? OPERATION_INITIAL_PRESETS.generic
    const mode: ProgressMode = options.mode ?? preset.mode ?? 'determinate'
    const lifecycle: OperationLifecycle = options.lifecycle ?? 'preparing'
    const now = Date.now()
    const runNonce = ++this.globalNonce

    const abortController = new AbortController()
    const runtime: OperationRuntime = {
      abortController,
      runNonce,
      lastBackendSeq: 0,
    }
    this.runtimes.set(operationId, runtime)

    const nextState: ProgressState = {
      operationId,
      operationType: options.operationType,
      title: options.title,
      lifecycle,
      mode,
      percent: clampPercent(options.percent ?? preset.percent ?? 0, lifecycle),
      stage: options.stage ?? preset.stage ?? 'preparing',
      stageLabel: options.stageLabel || preset.stageLabel,
      description: options.description ?? preset.description,
      stageMin: options.stageMin,
      stageMax: options.stageMax,
      startedAt: now,
      updatedAt: now,
      seq: 1,
      canCancel: options.canCancel ?? true,
    }

    this.states.set(operationId, nextState)
    this.ensureEstimatorTimer(operationId, runtime)
    this.emitChange()

    return {
      operationId,
      signal: abortController.signal,
      runNonce,
    }
  }

  updateOperation(
    operationId: string,
    patch: Partial<Omit<ProgressState, 'operationId' | 'startedAt' | 'seq'>>,
    expectedNonce?: number,
  ): void {
    const current = this.states.get(operationId)
    const runtime = this.runtimes.get(operationId)
    if (!current) return
    if (expectedNonce !== undefined && runtime && runtime.runNonce !== expectedNonce) {
      return
    }
    if (isTerminalLifecycle(current.lifecycle)) {
      return
    }

    const nextLifecycle = patch.lifecycle ?? current.lifecycle
    const nextMode = patch.mode ?? current.mode
    let nextPercent = patch.percent !== undefined ? patch.percent : current.percent

    // Keep determinate/stage progress monotonic while active unless explicit reset
    if (nextLifecycle !== 'completed' && patch.percent !== undefined) {
      nextPercent = Math.max(current.percent, patch.percent)
    }

    const updated: ProgressState = {
      ...current,
      ...patch,
      lifecycle: nextLifecycle,
      mode: nextMode,
      percent: clampPercent(nextPercent, nextLifecycle),
      updatedAt: Date.now(),
      seq: current.seq + 1,
    }

    this.states.set(operationId, updated)
    if (runtime) {
      this.ensureEstimatorTimer(operationId, runtime)
    }
    this.emitChange()
  }

  /**
   * Move progress to 100% only upon genuine verified completion.
   */
  completeOperation(
    operationId: string,
    stageLabel = 'Completed',
    description?: string,
    resultId?: string,
    expectedNonce?: number,
  ): void {
    const current = this.states.get(operationId)
    const runtime = this.runtimes.get(operationId)
    if (!current) return
    if (expectedNonce !== undefined && runtime && runtime.runNonce !== expectedNonce) {
      return
    }
    if (current.lifecycle === 'failed' || current.lifecycle === 'cancelled') {
      return
    }

    this.clearTimersAndStreams(operationId)
    this.states.set(operationId, {
      ...current,
      lifecycle: 'completed',
      mode: 'determinate',
      percent: 100,
      stage: 'completed',
      stageLabel,
      description: description ?? current.description,
      resultId: resultId ?? current.resultId,
      canCancel: false,
      updatedAt: Date.now(),
      seq: current.seq + 1,
    })
    this.emitChange()
  }

  failOperation(
    operationId: string,
    error: string,
    stageLabel = 'Operation failed',
    expectedNonce?: number,
  ): void {
    const current = this.states.get(operationId)
    const runtime = this.runtimes.get(operationId)
    if (!current) return
    if (expectedNonce !== undefined && runtime && runtime.runNonce !== expectedNonce) {
      return
    }
    if (current.lifecycle === 'cancelled') return

    this.clearTimersAndStreams(operationId)
    this.states.set(operationId, {
      ...current,
      lifecycle: 'failed',
      percent: clampPercent(current.percent, 'failed'),
      stage: 'failed',
      stageLabel,
      error,
      canCancel: false,
      updatedAt: Date.now(),
      seq: current.seq + 1,
    })
    this.emitChange()
  }

  cancelOperation(operationId: string, reason = 'Cancelled by user'): void {
    const current = this.states.get(operationId)
    const runtime = this.runtimes.get(operationId)
    if (!current || isTerminalLifecycle(current.lifecycle)) return

    if (runtime?.abortController && !runtime.abortController.signal.aborted) {
      runtime.abortController.abort(reason)
    }
    this.clearTimersAndStreams(operationId)

    this.states.set(operationId, {
      ...current,
      lifecycle: 'cancelled',
      percent: clampPercent(current.percent, 'cancelled'),
      stage: 'cancelled',
      stageLabel: 'Cancelled',
      description: reason,
      canCancel: false,
      updatedAt: Date.now(),
      seq: current.seq + 1,
    })
    this.emitChange()

    // Best-effort cooperative cancel on backend
    void this.notifyBackendCancel(operationId)
  }

  cleanupOperation(operationId: string, removeState = false): void {
    this.clearRuntime(operationId)
    if (removeState) {
      this.states.delete(operationId)
      this.emitChange()
    }
  }

  /**
   * Subscribe to backend SSE stream with automatic controlled polling fallback.
   */
  subscribeToBackendProgress(operationId: string, expectedNonce?: number): () => void {
    const runtime = this.runtimes.get(operationId)
    if (!runtime) return () => {}
    if (expectedNonce !== undefined && runtime.runNonce !== expectedNonce) {
      return () => {}
    }

    runtime.streamAbortController?.abort()
    const streamController = new AbortController()
    runtime.streamAbortController = streamController

    const runStream = async () => {
      try {
        const apiUrl = await getApiUrl()
        const token = getAuthToken()
        const headers: Record<string, string> = {
          Accept: 'text/event-stream',
        }
        if (token) {
          headers.Authorization = `Bearer ${token}`
        }

        const resp = await fetch(
          `${apiUrl}/api/progress/${encodeURIComponent(operationId)}/stream`,
          {
            method: 'GET',
            headers,
            signal: streamController.signal,
          },
        )

        if (!resp.ok || !resp.body) {
          this.startPollingFallback(operationId, runtime.runNonce)
          return
        }

        const reader = resp.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''

        while (true) {
          if (streamController.signal.aborted) break
          const { done, value } = await reader.read()
          if (done) break

          buffer += decoder.decode(value, { stream: true })
          const { events, remainder } = parseSseDataBlocks(buffer)
          buffer = remainder

          for (const raw of events) {
            try {
              const evt = JSON.parse(raw) as BackendProgressEvent
              this.applyBackendEvent(operationId, evt, runtime.runNonce)
              if (isTerminalLifecycle(evt.lifecycle)) {
                return
              }
            } catch {
              // Ignore malformed heartbeat comments or non-JSON SSE frames
            }
          }
        }

        const latest = this.states.get(operationId)
        if (latest && !isTerminalLifecycle(latest.lifecycle) && !streamController.signal.aborted) {
          this.startPollingFallback(operationId, runtime.runNonce)
        }
      } catch {
        if (!streamController.signal.aborted) {
          const latest = this.states.get(operationId)
          if (latest && !isTerminalLifecycle(latest.lifecycle)) {
            this.startPollingFallback(operationId, runtime.runNonce)
          }
        }
      }
    }

    void runStream()

    return () => {
      streamController.abort()
      if (runtime.pollTimer) {
        clearTimeout(runtime.pollTimer)
        runtime.pollTimer = undefined
      }
    }
  }

  applyBackendEvent(
    operationId: string,
    evt: BackendProgressEvent,
    expectedNonce?: number,
  ): void {
    const current = this.states.get(operationId)
    const runtime = this.runtimes.get(operationId)
    if (!current || (expectedNonce !== undefined && runtime && runtime.runNonce !== expectedNonce)) {
      return
    }
    if (isTerminalLifecycle(current.lifecycle)) return

    if (typeof evt.seq === 'number' && runtime) {
      if (evt.seq <= runtime.lastBackendSeq) return
      runtime.lastBackendSeq = evt.seq
    }

    if (evt.lifecycle === 'completed') {
      this.completeOperation(
        operationId,
        evt.stage_label || 'Completed',
        evt.description ?? undefined,
        evt.result_id ?? undefined,
        expectedNonce,
      )
      return
    }
    if (evt.lifecycle === 'failed') {
      this.failOperation(
        operationId,
        evt.error || evt.description || 'Operation failed',
        evt.stage_label || 'Failed',
        expectedNonce,
      )
      return
    }
    if (evt.lifecycle === 'cancelled') {
      this.cancelOperation(operationId, evt.description || 'Operation cancelled')
      return
    }

    const incomingPercent =
      evt.mode === 'indeterminate'
        ? current.percent
        : Math.max(current.percent, evt.percent ?? current.percent)

    this.updateOperation(
      operationId,
      {
        lifecycle: evt.lifecycle,
        mode: evt.mode,
        percent: incomingPercent,
        stage: evt.stage,
        stageLabel: evt.stage_label,
        description: evt.description ?? undefined,
        stageMin: evt.stage_min ?? undefined,
        stageMax: evt.stage_max ?? undefined,
        resultId: evt.result_id ?? undefined,
      },
      expectedNonce,
    )
  }

  private startPollingFallback(operationId: string, runNonce: number): void {
    const runtime = this.runtimes.get(operationId)
    if (!runtime || runtime.runNonce !== runNonce || runtime.pollTimer) return

    let attempts = 0
    const poll = async () => {
      const current = this.states.get(operationId)
      const rt = this.runtimes.get(operationId)
      if (!current || !rt || rt.runNonce !== runNonce || isTerminalLifecycle(current.lifecycle)) {
        return
      }
      attempts += 1
      try {
        const apiUrl = await getApiUrl()
        const token = getAuthToken()
        const headers: Record<string, string> = {}
        if (token) headers.Authorization = `Bearer ${token}`
        const resp = await fetch(`${apiUrl}/api/progress/${encodeURIComponent(operationId)}`, {
          headers,
          signal: rt.abortController?.signal,
        })
        if (resp.ok) {
          const evt = (await resp.json()) as BackendProgressEvent
          this.applyBackendEvent(operationId, evt, runNonce)
        }
      } catch {
        // Keep backing off silently while backend operation is running
      }

      const after = this.states.get(operationId)
      if (!after || isTerminalLifecycle(after.lifecycle) || rt.runNonce !== runNonce) {
        rt.pollTimer = undefined
        return
      }
      const nextDelay = Math.min(4000, 1200 + attempts * 200)
      rt.pollTimer = setTimeout(() => {
        void poll()
      }, nextDelay)
    }

    runtime.pollTimer = setTimeout(() => {
      void poll()
    }, 1000)
  }

  private ensureEstimatorTimer(operationId: string, runtime: OperationRuntime): void {
    const state = this.states.get(operationId)
    const needsEstimator =
      state &&
      !isTerminalLifecycle(state.lifecycle) &&
      state.mode === 'stage_estimated' &&
      typeof state.stageMax === 'number' &&
      state.stageMax > state.percent

    if (!needsEstimator) {
      if (runtime.estimateTimer) {
        clearInterval(runtime.estimateTimer)
        runtime.estimateTimer = undefined
      }
      return
    }

    if (runtime.estimateTimer) return

    runtime.estimateTimer = setInterval(() => {
      const current = this.states.get(operationId)
      if (
        !current ||
        isTerminalLifecycle(current.lifecycle) ||
        current.mode !== 'stage_estimated' ||
        typeof current.stageMax !== 'number'
      ) {
        if (runtime.estimateTimer) {
          clearInterval(runtime.estimateTimer)
          runtime.estimateTimer = undefined
        }
        return
      }

      // Asymptotically approach (stageMax - 0.5), strictly < 100%
      const ceiling = Math.min(98.5, Math.max(current.percent, current.stageMax - 0.5))
      const remaining = ceiling - current.percent
      if (remaining <= 0.15) return

      const step = Math.max(0.25, remaining * 0.12)
      const nextPercent = Math.min(ceiling, current.percent + step)
      const rounded = clampPercent(nextPercent, current.lifecycle)
      if (rounded > current.percent) {
        this.states.set(operationId, {
          ...current,
          percent: rounded,
          updatedAt: Date.now(),
          seq: current.seq + 1,
        })
        this.emitChange()
      }
    }, 450)
  }

  private async notifyBackendCancel(operationId: string): Promise<void> {
    try {
      const apiUrl = await getApiUrl()
      const token = getAuthToken()
      const headers: Record<string, string> = {}
      if (token) headers.Authorization = `Bearer ${token}`
      await fetch(`${apiUrl}/api/progress/${encodeURIComponent(operationId)}/cancel`, {
        method: 'POST',
        headers,
      })
    } catch {
      // Ignore best-effort backend cancel failures
    }
  }

  private clearTimersAndStreams(operationId: string): void {
    const runtime = this.runtimes.get(operationId)
    if (!runtime) return
    if (runtime.streamAbortController && !runtime.streamAbortController.signal.aborted) {
      runtime.streamAbortController.abort()
    }
    if (runtime.pollTimer) {
      clearTimeout(runtime.pollTimer)
      runtime.pollTimer = undefined
    }
    if (runtime.estimateTimer) {
      clearInterval(runtime.estimateTimer)
      runtime.estimateTimer = undefined
    }
  }

  private clearRuntime(operationId: string): void {
    const runtime = this.runtimes.get(operationId)
    if (!runtime) return
    if (runtime.abortController && !runtime.abortController.signal.aborted) {
      runtime.abortController.abort()
    }
    this.clearTimersAndStreams(operationId)
    this.runtimes.delete(operationId)
  }
}

export const progressManager = new ProgressManager()
