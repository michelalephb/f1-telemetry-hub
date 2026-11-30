'use client'

import { useEffect, useRef } from 'react'

/** A silent looping sample clip that plays only while it is on screen (phones keep one decoder busy, not five). */
export default function LoopVideo({ src, poster, label, className = '' }: { src: string; poster: string; label: string; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    const v = ref.current
    if (!v || typeof IntersectionObserver === 'undefined') return
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting && !still) v.play().catch(() => {})
      else v.pause()
    }, { threshold: 0.35 })
    io.observe(v)
    return () => io.disconnect()
  }, [])
  return (
    <video ref={ref} src={src} poster={poster} aria-label={label} muted loop playsInline preload="metadata" controls={false}
      className={`aspect-[9/16] w-full rounded-xl border border-line bg-bg object-cover ${className}`} />
  )
}
