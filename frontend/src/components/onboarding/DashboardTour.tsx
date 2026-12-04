'use client'

import { useEffect, useState, useCallback } from 'react'
import { Button } from '@/components/ui/button'
import { X, ArrowRight, ArrowLeft, Sparkles } from 'lucide-react'

export interface TourStep {
  target: string
  title: string
  description: string
}

const TOUR_STORAGE_KEY = 'nova_dashboard_tour_done'

const TOUR_STEPS: TourStep[] = [
  {
    target: '/dashboard',
    title: 'Dashboard',
    description:
      'Your home base: see your active subjects, uploaded sources, recommended next steps, and quick links to Studio tools.',
  },
  {
    target: '/learning-path',
    title: 'Learning Path',
    description:
      'Follow a personalized study roadmap ordered by your current mastery and weak concepts.',
  },
  {
    target: '/subjects',
    title: 'My Subjects',
    description:
      'Organize your courses and subjects, and view materials and progress grouped by each subject.',
  },
  {
    target: '/materials',
    title: 'Study Materials',
    description:
      'Upload PDFs, lecture notes, and documents. Everything you add here powers your AI Tutor, Mind Maps, and Assessments.',
  },
  {
    target: '/classroom',
    title: 'Google Classroom',
    description:
      'Connect your Google Classroom account to import course materials, notes, and assignments directly.',
  },
  {
    target: '/tutor',
    title: 'AI Tutor',
    description:
      'Chat with a subject-aware AI Tutor grounded in your uploaded sources, with citations, depth controls, and saved recent sessions.',
  },
  {
    target: '/mind-map',
    title: 'Mind Maps',
    description:
      'Generate visual mind maps from your study materials to see how key concepts connect.',
  },
  {
    target: '/assessments',
    title: 'Assessments',
    description:
      'Take AI-generated quizzes from your materials to test your understanding and track your scores.',
  },
  {
    target: '/knowledge-map',
    title: 'Knowledge Map',
    description:
      'View your concept mastery levels across subjects and quickly spot weak areas that need review.',
  },
  {
    target: '/history',
    title: 'Learning History',
    description:
      'Review your past quiz attempts, study activity, and progress over time.',
  },
]

interface Rect {
  top: number
  left: number
  width: number
  height: number
}

interface DashboardTourProps {
  userKey: string
  ready: boolean
}

export function DashboardTour({ userKey, ready }: DashboardTourProps) {
  const storageKey = `${TOUR_STORAGE_KEY}_${userKey}`
  const [active, setActive] = useState(false)
  const [stepIndex, setStepIndex] = useState(0)
  const [rect, setRect] = useState<Rect | null>(null)
  const [confirmSkip, setConfirmSkip] = useState(false)

  useEffect(() => {
    if (!ready || !userKey || typeof window === 'undefined') return
    const done = localStorage.getItem(storageKey)
    if (done !== 'true') {
      const raf = requestAnimationFrame(() => {
        const timer = setTimeout(() => setActive(true), 150)
        return () => clearTimeout(timer)
      })
      return () => cancelAnimationFrame(raf)
    }
  }, [ready, userKey, storageKey])

  const measureTarget = useCallback(() => {
    if (!active) return
    const step = TOUR_STEPS[stepIndex]
    if (!step) return
    const el = document.querySelector(`[data-tour="${step.target}"]`) as HTMLElement | null
    if (!el) {
      setRect(null)
      return
    }
    el.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' })
    const r = el.getBoundingClientRect()
    const pad = 6
    setRect({
      top: r.top - pad,
      left: r.left - pad,
      width: r.width + pad * 2,
      height: r.height + pad * 2,
    })
  }, [active, stepIndex])

  useEffect(() => {
    if (!active) return
    measureTarget()
    const onResizeOrScroll = () => measureTarget()
    window.addEventListener('resize', onResizeOrScroll)
    window.addEventListener('scroll', onResizeOrScroll, true)
    return () => {
      window.removeEventListener('resize', onResizeOrScroll)
      window.removeEventListener('scroll', onResizeOrScroll, true)
    }
  }, [active, stepIndex, measureTarget])

  const finishTour = () => {
    if (typeof window !== 'undefined') {
      localStorage.setItem(storageKey, 'true')
    }
    setConfirmSkip(false)
    setActive(false)
  }

  if (!active) return null

  const step = TOUR_STEPS[stepIndex]
  const total = TOUR_STEPS.length
  const isLast = stepIndex === total - 1

  // Position tooltip below or above the spotlighted element, clamped to viewport
  const viewportH = typeof window !== 'undefined' ? window.innerHeight : 800
  const viewportW = typeof window !== 'undefined' ? window.innerWidth : 1200
  const tooltipW = Math.min(360, viewportW - 32)

  let tooltipTop = viewportH / 2 - 110
  let tooltipLeft = viewportW / 2 - tooltipW / 2

  if (rect) {
    if (rect.left < 280 && viewportW >= 640) {
      tooltipLeft = Math.min(viewportW - tooltipW - 16, rect.left + rect.width + 16)
      tooltipTop = Math.max(16, Math.min(viewportH - 220, rect.top))
    } else {
      const spaceBelow = viewportH - (rect.top + rect.height)
      if (spaceBelow >= 210) {
        tooltipTop = rect.top + rect.height + 14
      } else if (rect.top >= 210) {
        tooltipTop = rect.top - 196
      } else {
        tooltipTop = Math.max(16, Math.min(viewportH - 220, rect.top + 16))
      }
      tooltipLeft = Math.max(16, Math.min(viewportW - tooltipW - 16, rect.left))
    }
  }

  return (
    <div className="fixed inset-0 z-50 pointer-events-auto" role="dialog" aria-modal="true">
      {/* Click-blocker backdrop when no rect is found */}
      {!rect && <div className="fixed inset-0 bg-black/75 backdrop-blur-[1px]" />}

      {/* Spotlight cutout: bright inside, dimmed everywhere else */}
      {rect && (
        <div
          className="fixed rounded-2xl ring-2 ring-primary transition-all duration-300 ease-out pointer-events-none"
          style={{
            top: rect.top,
            left: rect.left,
            width: rect.width,
            height: rect.height,
            boxShadow: '0 0 0 9999px rgba(0, 0, 0, 0.75)',
          }}
        />
      )}

      {/* Tutorial Tooltip Card */}
      <div
        className="fixed z-10 rounded-2xl border border-border bg-card p-5 shadow-2xl transition-all duration-300 ease-out"
        style={{
          top: tooltipTop,
          left: tooltipLeft,
          width: tooltipW,
        }}
      >
        <div className="flex items-center justify-between gap-2 mb-2.5">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-primary/15 px-2.5 py-0.5 text-[11px] font-semibold text-primary">
            <Sparkles className="h-3 w-3" />
            {stepIndex + 1} / {total}
          </span>
          <button
            type="button"
            onClick={() => setConfirmSkip(true)}
            className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground transition-colors"
            aria-label="Skip tutorial"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <h3 className="text-sm font-semibold text-foreground mb-1.5">{step.title}</h3>
        <p className="text-xs leading-relaxed text-muted-foreground mb-4">{step.description}</p>

        <div className="flex items-center justify-between gap-2 pt-2 border-t border-border">
          <button
            type="button"
            onClick={() => setConfirmSkip(true)}
            className="text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
          >
            Skip
          </button>

          <div className="flex items-center gap-2">
            {stepIndex > 0 && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 text-xs"
                onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
              >
                <ArrowLeft className="h-3.5 w-3.5 mr-1" />
                Back
              </Button>
            )}
            <Button
              type="button"
              size="sm"
              className="h-8 text-xs"
              onClick={() => {
                if (isLast) {
                  finishTour()
                } else {
                  setStepIndex((i) => i + 1)
                }
              }}
            >
              {isLast ? 'Finish' : 'Next'}
              {!isLast && <ArrowRight className="h-3.5 w-3.5 ml-1" />}
            </Button>
          </div>
        </div>
      </div>

      {/* Skip Confirmation Modal */}
      {confirmSkip && (
        <div className="fixed inset-0 z-20 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-sm rounded-2xl border border-border bg-card p-5 shadow-2xl space-y-3">
            <h4 className="text-sm font-semibold text-foreground">Are you sure?</h4>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Do you want to skip the dashboard tutorial? You can still explore all features from the dashboard and sidebar.
            </p>
            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-8 text-xs"
                onClick={() => setConfirmSkip(false)}
              >
                Continue Tour
              </Button>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                className="h-8 text-xs"
                onClick={finishTour}
              >
                Yes, Skip
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
