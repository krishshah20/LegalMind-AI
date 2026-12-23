import type { Section } from './types'

export const pages = (item: Section) =>
  item.page_start === item.page_end ? `p. ${item.page_start}` : `pp. ${item.page_start}–${item.page_end}`

export const fileSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`

export const count = (number: number, one: string) => `${number} ${one}${number === 1 ? '' : 's'}`

export function when(value: string): string {
  const date = new Date(value)
  const now = new Date()
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(date).setHours(0, 0, 0, 0)) / 86_400_000)
  if (days <= 0) return date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  if (days === 1) return 'Yesterday'
  const year = date.getFullYear() === now.getFullYear() ? undefined : 'numeric'
  return date.toLocaleDateString([], { day: 'numeric', month: 'short', year })
}

/** Text without markdown or source markers, for reading aloud. */
export const spoken = (markdown: string) =>
  markdown
    .replace(/\[S\d+\]/g, '')
    .replace(/^\|?[\s:|-]+\|?$/gm, '')
    .replace(/[*_`#>]/g, '')
    .replace(/\|/g, ', ')
