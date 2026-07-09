import { useEffect, useRef, useState } from 'react'
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { COLORS, FONTS } from '../../utils/constants'

gsap.registerPlugin(ScrollTrigger)

interface Feature {
  title: string
  description: string
  iconPath: string
  iconViewBox: string
  iconLength: number
}

const FEATURES: Feature[] = [
  {
    title: 'Data Discovery',
    description: 'Auto-scan databases, file systems, cloud buckets, and SaaS apps. Nothing hides.',
    iconViewBox: '0 0 48 48',
    iconLength: 120,
    iconPath: 'M24 24m-14 0a14 14 0 1 0 28 0a14 14 0 1 0-28 0M24 24m-7 0a7 7 0 1 0 14 0a7 7 0 1 0-14 0M24 10v-4M24 42v-4M10 24H6M42 24h-4M15 15l-3-3M36 36l-3-3M33 15l3-3M12 36l3-3',
  },
  {
    title: 'Smart Classification',
    description: 'ML-powered tagging for PII, PHI, PCI, secrets, and custom data types.',
    iconViewBox: '0 0 48 48',
    iconLength: 160,
    iconPath: 'M24 8 L40 18 L40 30 L24 40 L8 30 L8 18 Z M24 8 L24 24 M40 18 L24 24 M8 18 L24 24 M40 30 L24 24 M8 30 L24 24 M24 40 L24 24',
  },
  {
    title: 'Risk Scoring',
    description: 'Every data asset scored by exposure, sensitivity, and access patterns.',
    iconViewBox: '0 0 48 48',
    iconLength: 100,
    iconPath: 'M8 36 A18 18 0 0 1 40 36 M8 36 A18 18 0 0 1 24 18 M24 36 L24 18 M14 30 L24 36 M34 30 L24 36 M24 36 m-2 0 a2 2 0 1 0 4 0 a2 2 0 1 0-4 0',
  },
  {
    title: 'Policy Engine',
    description: 'Define and enforce data handling rules. Get alerted on violations instantly.',
    iconViewBox: '0 0 48 48',
    iconLength: 130,
    iconPath: 'M10 12 h28 M10 12 v26 a2 2 0 0 0 2 2 h24 a2 2 0 0 0 2-2 V12 M16 20 h16 M16 26 h16 M16 32 h10 M30 29 l3 3 6-6',
  },
  {
    title: 'Canary Tokens',
    description: "Deploy bait files and honeypots. Know the moment someone touches what they shouldn't.",
    iconViewBox: '0 0 48 48',
    iconLength: 140,
    iconPath: 'M24 6 C14 6 8 14 8 20 C8 28 16 32 20 38 L24 44 L28 38 C32 32 40 28 40 20 C40 14 34 6 24 6 Z M24 6 v8 M18 10 l2 6 M30 10 l-2 6 M24 20 m-4 0 a4 4 0 1 0 8 0 a4 4 0 1 0-8 0',
  },
  {
    title: 'Compliance Map',
    description: 'Auto-map your posture to GDPR, HIPAA, SOC2, and ISO 27001 controls.',
    iconViewBox: '0 0 48 48',
    iconLength: 150,
    iconPath: 'M8 8 h14 v14 H8 Z M26 8 h14 v14 H26 Z M8 26 h14 v14 H8 Z M26 26 h14 v14 H26 Z M12 15 l2 2 4-4 M30 15 l2 2 4-4 M12 33 l2 2 4-4 M30 33 l2 2 4-4',
  },
]

interface FeatureCardProps {
  feature: Feature
  index: number
}

function FeatureCard({ feature, index }: FeatureCardProps) {
  const cardRef = useRef<HTMLDivElement>(null)
  const iconRef = useRef<SVGPathElement>(null)
  const [hovered, setHovered] = useState(false)
  const [iconAnimated, setIconAnimated] = useState(false)

  useEffect(() => {
    if (!cardRef.current) return

    gsap.fromTo(
      cardRef.current,
      { opacity: 0, y: 40 },
      {
        opacity: 1,
        y: 0,
        duration: 0.7,
        ease: 'power2.out',
        delay: (index % 3) * 0.1,
        scrollTrigger: {
          trigger: cardRef.current,
          start: 'top 82%',
          toggleActions: 'play none none reverse',
          onEnter: () => {
            setIconAnimated(true)
          },
        },
      }
    )
  }, [index])

  return (
    <div
      ref={cardRef}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        background: COLORS.navyMid,
        border: `1px solid ${hovered ? COLORS.accentCyan : COLORS.navyLight}`,
        borderRadius: '12px',
        padding: '32px',
        transition: 'border-color 0.3s ease, box-shadow 0.3s ease, transform 0.3s ease',
        boxShadow: hovered
          ? `0 0 30px rgba(0,229,255,0.12), 0 8px 32px rgba(0,0,0,0.3)`
          : '0 4px 16px rgba(0,0,0,0.2)',
        transform: hovered ? 'translateY(-4px)' : 'translateY(0)',
        willChange: 'transform',
        opacity: 0,
      }}
    >
      {/* Icon */}
      <div
        style={{
          width: '56px',
          height: '56px',
          marginBottom: '24px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
        }}
      >
        <svg
          viewBox={feature.iconViewBox}
          width="48"
          height="48"
          fill="none"
          aria-hidden="true"
        >
          <path
            ref={iconRef}
            d={feature.iconPath}
            stroke={COLORS.accentCyan}
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={feature.iconLength}
            strokeDashoffset={iconAnimated ? 0 : feature.iconLength}
            style={{
              transition: iconAnimated
                ? `stroke-dashoffset 1.2s ${index * 0.08}s ease`
                : 'none',
            }}
          />
        </svg>
      </div>

      {/* Title */}
      <h3
        style={{
          fontFamily: FONTS.display,
          fontSize: '19px',
          fontWeight: 600,
          color: COLORS.cloudWhite,
          marginBottom: '12px',
          letterSpacing: '0.01em',
        }}
      >
        {feature.title}
      </h3>

      {/* Description */}
      <p
        style={{
          fontFamily: FONTS.body,
          fontSize: '15px',
          lineHeight: 1.65,
          color: COLORS.cloudMuted,
          fontWeight: 400,
        }}
      >
        {feature.description}
      </p>
    </div>
  )
}

export default function FeaturesGrid() {
  const sectionRef = useRef<HTMLElement>(null)
  const labelRef = useRef<HTMLDivElement>(null)
  const headingRef = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (!sectionRef.current) return

    const ctx = gsap.context(() => {
      gsap.fromTo(
        [labelRef.current, headingRef.current],
        { opacity: 0, y: 30 },
        {
          opacity: 1,
          y: 0,
          duration: 0.8,
          stagger: 0.15,
          ease: 'power2.out',
          scrollTrigger: {
            trigger: sectionRef.current,
            start: 'top 75%',
            toggleActions: 'play none none reverse',
          },
        }
      )
    }, sectionRef)

    return () => ctx.revert()
  }, [])

  return (
    <section
      id="features"
      ref={sectionRef}
      aria-label="Platform capabilities"
      style={{
        position: 'relative',
        padding: '120px 8vw',
        background: COLORS.navyDeep,
      }}
    >
      {/* Subtle radial glow at top center */}
      <div
        aria-hidden="true"
        style={{
          position: 'absolute',
          top: 0,
          left: '50%',
          transform: 'translateX(-50%)',
          width: '600px',
          height: '300px',
          background: 'radial-gradient(ellipse at center top, rgba(0,229,255,0.03) 0%, transparent 70%)',
          pointerEvents: 'none',
        }}
      />

      <div style={{ maxWidth: '1200px', margin: '0 auto' }}>
        {/* Section header */}
        <div style={{ textAlign: 'center', marginBottom: '72px' }}>
          <div
            ref={labelRef}
            style={{
              fontFamily: FONTS.mono,
              fontSize: '12px',
              letterSpacing: '0.25em',
              textTransform: 'uppercase',
              color: COLORS.accentCyan,
              marginBottom: '16px',
              opacity: 0,
            }}
          >
            CAPABILITIES
          </div>
          <h2
            ref={headingRef}
            style={{
              fontFamily: FONTS.display,
              fontSize: 'clamp(1.8rem, 3.5vw, 48px)',
              fontWeight: 600,
              color: COLORS.cloudWhite,
              letterSpacing: '-0.01em',
              lineHeight: 1.15,
              opacity: 0,
            }}
          >
            Built for the Threats You Can't See
          </h2>
        </div>

        {/* Grid */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(3, 1fr)',
            gap: '24px',
          }}
          className="features-grid"
        >
          {FEATURES.map((feature, i) => (
            <FeatureCard key={feature.title} feature={feature} index={i} />
          ))}
        </div>
      </div>

      <style>{`
        @media (max-width: 1024px) {
          .features-grid {
            grid-template-columns: repeat(2, 1fr) !important;
          }
        }
        @media (max-width: 640px) {
          .features-grid {
            grid-template-columns: 1fr !important;
          }
        }
      `}</style>
    </section>
  )
}
