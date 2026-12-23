import { BRAND } from '../brand'

/**
 * A page held by legal tape. Briefs are traditionally tied with pink tape. Here the tape folds
 * around the corner of the page, and forms the L.
 */
export function Mark({ size = 28, onDark = false }: { size?: number; onDark?: boolean }) {
  return (
    <svg width={size} height={size} viewBox="4 4 24 24" aria-hidden="true" className="shrink-0">
      <path d="M14 6h9l3 3v10H14z" fill={onDark ? '#f3f7f4' : 'var(--c-brand)'} />
      <path d="M6 6h6v14l-6 6z" fill="#e2668a" />
      <path d="M12 20h14l-3 3 3 3H6z" fill="#c53a63" />
    </svg>
  )
}

export function Logo({ size = 28, onDark = false }: { size?: number; onDark?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <Mark size={size} onDark={onDark} />
      <span
        className={`font-serif leading-none font-semibold tracking-[-0.025em] ${onDark ? 'text-white' : 'text-ink'}`}
        style={{ fontSize: size * 0.86 }}
      >
        {BRAND}
      </span>
    </span>
  )
}
