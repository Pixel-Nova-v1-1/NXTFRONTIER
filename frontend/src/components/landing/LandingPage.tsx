'use client'

import { useEffect, useRef, useState } from 'react'
import { preload } from 'react-dom'
import Link from 'next/link'
import { BookOpen, Brain, FileText, GitFork, GraduationCap, Zap } from 'lucide-react'
import { MaskedScrollExpand } from './MaskedScrollExpand'
import './landing.css'

const HERO_VIDEO_URL =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260809_012548_ef22562c-c0ae-4816-ad9d-f8922af4e6a7.mp4'

const STATS = [
  { icon: '<', target: 4, suffix: '', decimals: 0, label: 'File Formats (PDF, DOCX, PPTX, MD)' },
  { icon: '%', target: 100, suffix: '%', decimals: 0, label: 'Source-Cited Answers' },
  { icon: '*', target: 24, suffix: '/7', decimals: 0, label: 'AI Tutor & Quizzes' },
  { icon: '#', target: 3, suffix: '', decimals: 0, label: 'AI Providers (Gemini, Groq, NIM)' },
]

export function LandingPage() {
  preload('/hero-poster.webp', { as: 'image', fetchPriority: 'high' })
  const [menuOpen, setMenuOpen] = useState(false)
  const statsRef = useRef<HTMLElement>(null)
  const [statDisplay, setStatDisplay] = useState<string[]>(
    STATS.map((s) => `${(0).toFixed(s.decimals)}${s.suffix}`)
  )


  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false)
    }
    const onResize = () => {
      if (window.innerWidth > 720) setMenuOpen(false)
    }
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', onResize)
    return () => {
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', onResize)
    }
  }, [])

  useEffect(() => {
    const el = statsRef.current
    if (!el) return

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let triggered = false
    const rafIds: number[] = []

    const runCountUp = () => {
      if (triggered) return
      triggered = true

      if (reduceMotion) {
        setStatDisplay(STATS.map((s) => `${s.target.toFixed(s.decimals)}${s.suffix}`))
        return
      }

      STATS.forEach((stat, index) => {
        const duration = 1500 + index * 80
        const startOffset = 480 + index * 90
        let startTime: number | null = null

        const tick = (now: number) => {
          if (startTime === null) startTime = now
          const elapsed = now - startTime - startOffset
          if (elapsed < 0) {
            rafIds[index] = requestAnimationFrame(tick)
            return
          }
          const t = Math.min(1, elapsed / duration)
          const eased = 1 - Math.pow(1 - t, 3)
          const value = (stat.target * eased).toFixed(stat.decimals) + stat.suffix

          setStatDisplay((prev) => {
            if (prev[index] === value) return prev
            const next = [...prev]
            next[index] = value
            return next
          })

          if (t < 1) {
            rafIds[index] = requestAnimationFrame(tick)
          }
        }

        rafIds[index] = requestAnimationFrame(tick)
      })
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          runCountUp()
          observer.disconnect()
        }
      },
      { threshold: 0.25 }
    )
    observer.observe(el)

    return () => {
      observer.disconnect()
      rafIds.forEach((id) => cancelAnimationFrame(id))
    }
  }, [])

  return (
    <div className="landing-shell">
      <MaskedScrollExpand
        background={
          <div className="bg" aria-hidden="true">
            <video className="bg-video" poster="/hero-poster.webp" autoPlay muted loop playsInline preload="metadata">
              <source src={HERO_VIDEO_URL} type="video/mp4" media="(prefers-reduced-motion: no-preference)" />
            </video>
          </div>
        }
      >
        <div className="page">
          <header className="header">
            <Link className="logo" href="/" aria-label="Nova Study Home">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/nova-logo-mark.png" alt="Nova Study logo" width={52} height={52} />
            </Link>

            <nav className="nav-pill" aria-label="Primary">
              <Link className="nav-link is-active" href="/">
                Home
              </Link>
              <Link className="nav-link" href="/subjects">
                Subjects
              </Link>
              <Link className="nav-link" href="/tutor">
                AI Tutor
              </Link>
              <Link className="nav-link" href="/knowledge-map">
                Knowledge Map
              </Link>
            </nav>

            <Link className="sign-in" href="/dashboard">
              Open App
            </Link>

            <button
              className="burger"
              type="button"
              aria-label="Toggle menu"
              aria-expanded={menuOpen}
              aria-controls="mobile-menu"
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              <span />
              <span />
              <span />
            </button>
          </header>

          <main className="hero">
            <div className="trust anim" style={{ ['--d' as string]: '0.05s' }}>
              <div className="trust-avatars" aria-hidden="true">
                <span className="trust-avatar a1">
                  <span className="trust-avatar-inner">
                    <Brain size="1em" strokeWidth={2} />
                  </span>
                </span>
                <span className="trust-avatar a2">
                  <span className="trust-avatar-inner">
                    <BookOpen size="1em" strokeWidth={2} />
                  </span>
                </span>
                <span className="trust-avatar a3">
                  <span className="trust-avatar-inner">
                    <GraduationCap size="1em" strokeWidth={2} />
                  </span>
                </span>
              </div>
              <span className="trust-pill">Nova Study · Adaptive Learning Workspace</span>
            </div>

            <h1 className="headline anim">
              <span className="line l1">Study Smarter</span>
              <span className="line l2">Designed To Evolve</span>
            </h1>

            <p className="subhead anim" style={{ ['--d' as string]: '0.28s' }}>
              Upload your course PDFs, slides, or notes. Map what you know, spot weak
              concepts, and study with a tutor grounded in your files.
            </p>

            <div className="cta-wrap anim" style={{ ['--d' as string]: '0.4s' }}>
              <Link className="cta" href="/dashboard">
                Open Nova Study
              </Link>
            </div>
          </main>

          <footer className="stats" ref={statsRef} aria-label="Workspace overview">
            {STATS.map((stat, idx) => (
              <div
                key={stat.label}
                className="stat anim"
                style={{ ['--d' as string]: `${0.5 + idx * 0.08}s` }}
              >
                <span className="stat-icon" aria-hidden="true">
                  {stat.icon}
                </span>
                <span className="stat-value">{statDisplay[idx]}</span>
                <span className="stat-label">{stat.label}</span>
              </div>
            ))}
          </footer>
        </div>
      </MaskedScrollExpand>

      <div className="below-fold">
        <section id="about" className="section-inner">
          <h2 className="section-title">Your syllabus, turned into a study loop.</h2>
          <p className="section-copy">
            Upload your lecture files once. Nova Study indexes every page, tracks which
            concepts you have mastered, and focuses your revision on what still needs
            work.
          </p>

          <div className="pillars-grid">
            <article className="pillar-card">
              <span className="pillar-icon" aria-hidden="true">
                <span className="pillar-icon-inner">
                  <FileText size={14} strokeWidth={2} />
                </span>
              </span>
              <h3 className="pillar-title">Upload &amp; Index</h3>
              <p className="pillar-desc">
                Add PDF, DOCX, PPTX, or markdown files per subject. Content is split
                into chunks and indexed locally with SQLite FTS5.
              </p>
            </article>

            <article className="pillar-card">
              <span className="pillar-icon" aria-hidden="true">
                <span className="pillar-icon-inner">
                  <GitFork size={14} strokeWidth={2} />
                </span>
              </span>
              <h3 className="pillar-title">Knowledge Map</h3>
              <p className="pillar-desc">
                See concept mastery across each subject—Mastered, Developing, or
                Gap—along with prerequisite topics that block progress.
              </p>
            </article>

            <article className="pillar-card">
              <span className="pillar-icon" aria-hidden="true">
                <span className="pillar-icon-inner">
                  <Zap size={14} strokeWidth={2} />
                </span>
              </span>
              <h3 className="pillar-title">Adaptive Quizzes &amp; Tutor</h3>
              <p className="pillar-desc">
                Practice with quizzes generated from your own notes and ask questions to
                an AI tutor that cites your uploaded sources.
              </p>
            </article>
          </div>
        </section>

        <section className="section-inner launch-band">
          <h2 className="section-title">Ready to study?</h2>
          <p className="section-copy">
            Open the workspace to add a subject, upload your notes, and start a session.
          </p>
          <div className="cta-wrap">
            <Link className="cta" href="/dashboard">
              Open Nova Study
            </Link>
          </div>
        </section>

        <footer className="site-footer">
          <div className="footer-top">
            <div>
              <div className="footer-brand">
                <span className="footer-logo">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src="/nova-logo-mark.png" alt="Nova Study logo" width={36} height={36} />
                </span>
                <span className="footer-brand-name">Nova Study</span>
              </div>
              <p className="footer-brand-sub">
                Adaptive AI study workspace for grounded learning and gap tracking.
              </p>
            </div>

            <div className="footer-cols">
              <div>
                <p className="footer-col-title">Workspace</p>
                <div className="footer-links">
                  <Link href="/dashboard">Dashboard</Link>
                  <Link href="/subjects">Subjects</Link>
                  <Link href="/materials">Study Materials</Link>
                </div>
              </div>
              <div>
                <p className="footer-col-title">Learning</p>
                <div className="footer-links">
                  <Link href="/tutor">AI Tutor</Link>
                  <Link href="/knowledge-map">Knowledge Map</Link>
                  <Link href="/assessments">Assessments</Link>
                </div>
              </div>
              <div>
                <p className="footer-col-title">Legal</p>
                <div className="footer-links">
                  <Link href="/privacy">Privacy Policy</Link>
                  <Link href="/terms">Terms of Service</Link>
                </div>
              </div>
            </div>
          </div>

          <div className="footer-bottom">
            <span>Nova Study</span>
            <span>Learn Smarter. Adapt Faster.</span>
          </div>
        </footer>
      </div>

      <div
        className="menu-overlay"
        id="mobile-menu"
        hidden={!menuOpen}
        onClick={(e) => {
          if (e.target === e.currentTarget) setMenuOpen(false)
        }}
      >
        <div className="menu-sheet" role="dialog" aria-modal="true" aria-label="Navigation">
          <Link
            className="menu-link is-active"
            style={{ ['--i' as string]: 0 }}
            href="/"
            onClick={() => setMenuOpen(false)}
          >
            Home
          </Link>
          <Link
            className="menu-link"
            style={{ ['--i' as string]: 1 }}
            href="/subjects"
            onClick={() => setMenuOpen(false)}
          >
            Subjects
          </Link>
          <Link
            className="menu-link"
            style={{ ['--i' as string]: 2 }}
            href="/tutor"
            onClick={() => setMenuOpen(false)}
          >
            AI Tutor
          </Link>
          <Link
            className="menu-link"
            style={{ ['--i' as string]: 3 }}
            href="/knowledge-map"
            onClick={() => setMenuOpen(false)}
          >
            Knowledge Map
          </Link>
          <Link
            className="menu-sign-in"
            style={{ ['--i' as string]: 4 }}
            href="/dashboard"
            onClick={() => setMenuOpen(false)}
          >
            Open App
          </Link>
        </div>
      </div>
    </div>
  )
}
