'use client'

import { useEffect, useState } from 'react'
import { cn } from '@/lib/utils'
import './pixel-loading.css'

const DIGITS = [
  ['11111', '10001', '10011', '10101', '11001', '10001', '11111'],
  ['00100', '01100', '00100', '00100', '00100', '00100', '01110'],
  ['11111', '00001', '00001', '11111', '10000', '10000', '11111'],
  ['11111', '00001', '00001', '01111', '00001', '00001', '11111'],
  ['10001', '10001', '10001', '11111', '00001', '00001', '00001'],
  ['11111', '10000', '10000', '11111', '00001', '00001', '11111'],
  ['11111', '10000', '10000', '11111', '10001', '10001', '11111'],
  ['11111', '00001', '00010', '00100', '01000', '01000', '01000'],
  ['11111', '10001', '10001', '11111', '10001', '10001', '11111'],
  ['11111', '10001', '10001', '11111', '00001', '00001', '11111'],
]

interface PixelLoadingProps {
  progress?: number
  label?: string
  className?: string
  size?: 'sm' | 'md' | 'lg'
  testId?: string
}

function DotMatrixNumber({ value }: { value: number }) {
  return (
    <span className="pixel-loading__digits" aria-hidden="true">
      {String(value).padStart(3, '0').split('').map((digit, digitIndex) => (
        <span className="pixel-loading__digit" key={`${digit}-${digitIndex}`}>
          {DIGITS[Number(digit)].flatMap((row) => row.split('')).map((active, index) => (
            <i className={active === '1' ? 'pixel-loading__dot pixel-loading__dot--active' : 'pixel-loading__dot'} key={index} />
          ))}
        </span>
      ))}
    </span>
  )
}

/** Numeric loader used for both determinate operations and unknown-duration requests. */
export function PixelLoading({ progress, label = 'Loading', className, size = 'md', testId }: PixelLoadingProps) {
  const isDeterminate = typeof progress === 'number'
  const [indeterminateProgress, setIndeterminateProgress] = useState(0)

  useEffect(() => {
    if (isDeterminate) return

    // Unknown requests approach 92% until the request resolves, so the counter
    // communicates activity without pretending to know the completion time.
    const startedAt = performance.now()
    const timer = window.setInterval(() => {
      const elapsed = performance.now() - startedAt
      setIndeterminateProgress(Math.min(92, Math.round(92 * (1 - Math.exp(-elapsed / 2600)))))
    }, 80)
    return () => window.clearInterval(timer)
  }, [isDeterminate, progress])

  const value = isDeterminate
    ? Math.max(0, Math.min(100, Math.round(progress)))
    : indeterminateProgress
  return (
    <div
      className={cn('pixel-loading', `pixel-loading--${size}`, className)}
      data-testid={testId}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
    >
      <DotMatrixNumber value={value} />
      <span className="pixel-loading__unit">%</span>
    </div>
  )
}
