'use client'

import { useEffect, useRef } from 'react'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'

gsap.registerPlugin(ScrollTrigger)

interface MaskedScrollExpandProps {
  background: React.ReactNode
  children: React.ReactNode
}

export function MaskedScrollExpand({ background, children }: MaskedScrollExpandProps) {
  const triggerRef = useRef<HTMLDivElement>(null)
  const portalRef = useRef<HTMLDivElement>(null)
  const wordRef = useRef<HTMLDivElement>(null)
  const glowRef = useRef<HTMLDivElement>(null)
  const contentRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const trigger = triggerRef.current
    const portal = portalRef.current
    const word = wordRef.current
    const glow = glowRef.current
    const content = contentRef.current
    if (!trigger || !portal || !word || !glow || !content) return

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    if (reduceMotion) {
      gsap.set([portal, glow], { autoAlpha: 0 })
      gsap.set(content, { autoAlpha: 1, scale: 1 })
      return
    }

    const ctx = gsap.context(() => {
      gsap.set(content, { autoAlpha: 0, scale: 0.94 })
      gsap.set(word, { scale: 1, transformOrigin: '50% 50%' })
      gsap.set([portal, glow], { autoAlpha: 1 })

      const tl = gsap.timeline({
        scrollTrigger: {
          trigger,
          start: 'top top',
          end: '+=200%',
          pin: true,
          scrub: 0.9,
          anticipatePin: 1,
          invalidateOnRefresh: true,
        },
      })

      // 1. Expand the masked typography + center pixel continuously into the viewport
      tl.to(
        word,
        {
          scale: 130,
          force3D: false,
          ease: 'power3.in',
          duration: 0.75,
        },
        0
      )

      // 2. Fade the subtle backlight glow as the pixel opens into the full video
      tl.to(
        glow,
        {
          autoAlpha: 0,
          ease: 'power2.out',
          duration: 0.35,
        },
        0.25
      )

      // 3. Reveal and settle the hero UI inside the expanded pixel
      tl.to(
        content,
        {
          autoAlpha: 1,
          scale: 1,
          ease: 'power3.out',
          duration: 0.4,
        },
        0.45
      )

      // 4. Hide portal once the center pixel already covers 100% of the screen
      tl.set(portal, { autoAlpha: 0 }, 0.76)

      // Hold the fully revealed hero before unpinning into lower sections
      tl.to({}, { duration: 0.15 }, 0.85)
    }, triggerRef)

    return () => ctx.revert()
  }, [])

  return (
    <div ref={triggerRef} className="expand-stage">
      {/* Full-bleed video + Hero UI */}
      <div className="hero-viewport">
        {background}
        <div ref={glowRef} className="mask-glow" aria-hidden="true" />
        <div ref={contentRef} className="expand-content">
          {children}
        </div>
      </div>

      {/* Masked Heading Portal (mix-blend-mode: multiply punches video through white text + center pixel) */}
      <div ref={portalRef} className="mask-portal" aria-hidden="true">
        <div ref={wordRef} className="mask-word">
          <span className="mask-nova" />
          <span className="mask-pixel" />
          <span className="mask-study" />
        </div>
      </div>
    </div>
  )
}
