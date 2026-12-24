import type { Language } from './language'

export interface LawyerCase { id: string; area: string; title: string; year: number; court: string; outcome: string; summary: string }
export interface Lawyer {
  id: string
  name: string
  enrolment_number: string
  city: string
  state: string
  areas: string[]
  years_experience: number
  languages: string[]
  online: boolean
  free_legal_aid: boolean
  taking_clients: boolean
  open_to_law_firms: boolean
  /** Empty when the server is set not to show fees and ratings. */
  fee: number | null
  rating: number | null
  review_count: number | null
  case_count: number
  outcomes: Record<string, number>
  reasons: string[]
}
export interface LawyerProfile extends Lawyer {
  cases: LawyerCase[]
  reviews: { stars: number; text: string; year: number }[]
}
export interface LawyerReply { text: string; notice: string; lawyers: Lawyer[]; cases: LawyerCase[] }
export type Hiring = 'client' | 'firm'
export interface HireRequest { id: string; lawyer_id: string; lawyer_name: string; city: string; hiring: Hiring; about: string; created_at: string }

export type Role = 'lawyer' | 'student' | 'researcher' | 'business' | 'other'

export interface User {
  id: string
  email: string
  name: string
  role: Role | null
  language: Language
  created_at: string | null
}
export interface Options {
  reset_email: boolean
  web_search: boolean
  voice: boolean
  photo_descriptions: boolean
  max_upload_mb: number
}
export interface Doc {
  id: string
  filename: string
  file_type: string
  size: number
  status: 'processing' | 'ready' | 'failed'
  error: string | null
  warnings: string[]
  pages: number
  ocr_pages: number
  chunks: number
  created_at: string
}
export interface Section {
  page_start: number
  page_end: number
  text: string
}
export interface Citation extends Section {
  marker: string
  document_id: string
  filename: string
  url: string | null
}
export interface Conversation {
  id: string
  title: string
  created_at: string
  updated_at: string
}
export interface Answer {
  content: string
  citations: Citation[]
  notes: string[]
}
export interface Message extends Answer {
  role: 'user' | 'assistant'
  used_fallback: boolean
  approval_id: string | null
}
export interface ChatResult extends Message {
  conversation_id: string
}
export interface SearchChunk extends Section {
  document_id: string
  filename: string
  score: number
  stages: Record<string, number>
}
export interface SearchResult {
  mode: string
  seconds: Record<string, number>
  skipped: string[]
  chunks: SearchChunk[]
}
