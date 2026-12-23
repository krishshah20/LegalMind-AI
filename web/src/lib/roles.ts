import type { Role } from './types'

export type Task = 'summary' | 'review' | 'facts' | 'compare'

export interface RoleInfo {
  label: string
  detail: string
  /** What the saved role changes in answers. Matches AUDIENCES in the API. */
  answers: string
  tasks: [Task, Task, Task]
  questions: string[]
}

export const ROLES: Record<Role, RoleInfo> = {
  lawyer: {
    label: 'Lawyer or legal professional',
    detail: 'Contracts, matters and client documents',
    answers: 'Precise legal terms, the operative wording first, then exceptions and ambiguous drafting.',
    tasks: ['review', 'compare', 'facts'],
    questions: [
      'Which clauses limit or exclude liability, and what are the exceptions?',
      'What notice is needed to terminate, and how must it be given?',
      'Which duties continue after the agreement ends?',
    ],
  },
  student: {
    label: 'Law student',
    detail: 'Cases, statutes and coursework',
    answers: 'Legal terms explained as they appear, with the reasoning shown step by step.',
    tasks: ['summary', 'facts', 'compare'],
    questions: [
      'Explain the main legal terms used in this document.',
      'Walk me through how the termination clause works.',
      'What does each party have to do, and why does it matter?',
    ],
  },
  researcher: {
    label: 'Legal researcher',
    detail: 'Many sources, read closely',
    answers: 'Thorough answers with exact quotations, noting where sources differ or stay silent.',
    tasks: ['compare', 'facts', 'summary'],
    questions: [
      'How does each document define its key terms?',
      'Where do these documents disagree on termination?',
      'Which governing law does each document name?',
    ],
  },
  business: {
    label: 'Corporate or business professional',
    detail: 'Agreements you need to act on',
    answers: 'The answer first, in plain language, then the deadlines, amounts and duties that belong to it.',
    tasks: ['summary', 'review', 'facts'],
    questions: [
      'What are we agreeing to, in plain language?',
      'Which deadlines and payments do we need to track?',
      'How can we leave this agreement, and what would it cost?',
    ],
  },
  other: {
    label: 'Something else',
    detail: 'A lease, a policy, a personal document',
    answers: 'Clear, balanced answers without assumptions about your background.',
    tasks: ['summary', 'facts', 'compare'],
    questions: [
      'What is this document, and who is it between?',
      'What do I have to do, and by when?',
      'What happens if either side ends it early?',
    ],
  },
}

export const roleInfo = (role: Role | null) => ROLES[role ?? 'other']

export const TASKS: Record<Task, { label: string; detail: string }> = {
  summary: { label: 'Summarise', detail: 'The purpose, parties, money and dates of one document' },
  review: { label: 'Review a contract', detail: 'Clauses by type, and terms that could harm a party' },
  facts: { label: 'Extract facts', detail: 'Dates, amounts, names or anything else you list' },
  compare: { label: 'Compare two documents', detail: 'A side-by-side table and the main differences' },
}
