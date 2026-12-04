import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { ProcessingStatus } from './ProcessingStatus'
import { useOperationProgress, useOperationsList } from '@/services/progress/useOperationProgress'
import type { ProgressState } from '@/services/progress/progressTypes'

const baseState: ProgressState = {
  operationId: 'op_ui_1',
  operationType: 'document_upload',
  title: 'Processing your document...',
  lifecycle: 'processing',
  mode: 'determinate',
  percent: 67,
  stage: 'structuring',
  stageLabel: 'Structuring extracted content',
  description: 'Organizing headings and page citations...',
  startedAt: 1000,
  updatedAt: 2000,
  seq: 3,
  canCancel: true,
}

describe('ProcessingStatus', () => {
  it('displays percentage and current stage label accurately', () => {
    render(<ProcessingStatus state={baseState} />)

    expect(screen.getByText('Processing your document...')).toBeInTheDocument()
    expect(screen.getByText('67%')).toBeInTheDocument()
    expect(screen.getByText('Structuring extracted content')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '67')
  })

  it('hides numeric percentage in indeterminate mode', () => {
    render(
      <ProcessingStatus
        state={{
          ...baseState,
          mode: 'indeterminate',
          percent: 0,
          stageLabel: 'Connecting to service...',
        }}
      />,
    )

    expect(screen.getByText('Connecting to service...')).toBeInTheDocument()
    expect(screen.queryByText('0%')).not.toBeInTheDocument()
    expect(screen.getByRole('progressbar')).not.toHaveAttribute('aria-valuenow')
  })

  it('renders error details and triggers retry when failed', () => {
    const onRetry = vi.fn()
    render(
      <ProcessingStatus
        state={{
          ...baseState,
          lifecycle: 'failed',
          percent: 42,
          stageLabel: 'Extraction failed',
          error: 'Invalid PDF stream',
          canCancel: false,
        }}
        onRetry={onRetry}
      />,
    )

    expect(screen.getByText('Invalid PDF stream')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /try again/i }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('keeps useOperationsList and useOperationProgress referentially stable without infinite loops', () => {
    function Harness() {
      const list = useOperationsList([])
      const single = useOperationProgress(null)
      return <span data-testid="stable">{list.length}-{single ? 'y' : 'n'}</span>
    }

    render(<Harness />)
    expect(screen.getByTestId('stable')).toHaveTextContent('0-n')
  })
})
