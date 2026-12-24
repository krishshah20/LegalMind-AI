import { FileText, House, MessageSquareText, Plus, Scale, ScanText, Search, type LucideIcon } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { useWords } from '../lib/language'
import { roleInfo } from '../lib/roles'
import { useUser, useWorkspace } from '../lib/store'
import { Button, Notice } from './kit'
import { Logo, Mark } from './Logo'

const NAV: { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Home', icon: House },
  { to: '/ask', label: 'Ask', icon: MessageSquareText },
  { to: '/lawyers', label: 'Lawyers', icon: Scale },
  { to: '/documents', label: 'Documents', icon: FileText },
  { to: '/analyse', label: 'Analyse', icon: ScanText },
  { to: '/search', label: 'Search', icon: Search },
]

export function Avatar({ size = 'size-9' }: { size?: string }) {
  const user = useUser()
  return <span aria-hidden="true" className={`${size} flex shrink-0 items-center justify-center rounded-full bg-[#e2668a] font-serif text-[1.05rem] font-semibold text-[#2b0a15]`}>{(user.name || user.email)[0]!.toUpperCase()}</span>
}

export function Shell() {
  const user = useUser()
  const { problem, reload, documents, conversations } = useWorkspace()
  const { pathname } = useLocation()
  const t = useWords()
  const chat = pathname.startsWith('/ask')
  return (
    <div className="flex h-dvh max-md:flex-col">
      <a href="#main" className="btn btn-primary fixed top-2 left-2 z-50 -translate-y-20 focus:translate-y-0">Skip to content</a>

      <header className="on-rail no-print bg-rail flex items-center justify-between px-4 py-2.5 md:hidden">
        <Link to="/" aria-label="Home"><Logo size={24} onDark /></Link>
        <Link to="/settings" aria-label="Settings" className="rounded-full"><Avatar /></Link>
      </header>

      <div className="on-rail no-print bg-rail text-rail-text flex w-18 shrink-0 flex-col max-md:hidden lg:w-62">
        <Link to="/" aria-label="Home" className="mx-5 mt-6 mb-7 rounded max-lg:mx-auto">
          <span className="max-lg:hidden"><Logo onDark /></span>
          <span className="lg:hidden"><Mark size={32} onDark /></span>
        </Link>
        <nav aria-label="Main" className="space-y-0.5 px-3">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === '/'} title={t(label)}
              className={({ isActive }) => `flex h-10 items-center gap-3 rounded-control px-3 font-medium transition-colors max-lg:justify-center ${isActive ? 'bg-rail-raised text-white' : 'hover:bg-rail-raised/60 hover:text-white'}`}>
              <Icon size={19} aria-hidden="true" /><span className="max-lg:sr-only">{t(label)}</span>
            </NavLink>
          ))}
        </nav>
        <section aria-label="Conversations" className="mt-7 flex min-h-0 flex-1 flex-col px-3 max-lg:invisible">
          <div className="flex items-center justify-between pr-1 pl-3">
            <h2 className="text-sm font-semibold text-white">{t('Conversations')}</h2>
            <Link to="/ask" aria-label="New conversation" title="New conversation" className="hover:bg-rail-raised rounded p-1.5 hover:text-white"><Plus size={17} /></Link>
          </div>
          <ul className="mt-1 min-h-0 flex-1 overflow-y-auto pb-2 [scrollbar-color:#3c645a_transparent] [scrollbar-width:thin]">
            {conversations?.map((item) => (
              <li key={item.id}>
                <NavLink to={`/ask/${item.id}`} title={item.title}
                  className={({ isActive }) => `block truncate rounded-control px-3 py-1.5 text-sm ${isActive ? 'bg-rail-raised text-white' : 'hover:bg-rail-raised/60 hover:text-white'}`}>
                  {item.title}
                </NavLink>
              </li>
            ))}
            {conversations?.length === 0 && <li className="px-3 py-1.5 text-sm">{t('Your questions are kept here.')}</li>}
          </ul>
        </section>
        <NavLink to="/settings" title="Settings"
          className={({ isActive }) => `m-3 flex items-center gap-3 rounded-control p-2 max-lg:justify-center ${isActive ? 'bg-rail-raised' : 'hover:bg-rail-raised/60'}`}>
          <Avatar />
          <span className="min-w-0 text-sm max-lg:sr-only">
            <span className="block truncate font-semibold text-white">{user.name || user.email}</span>
            <span className="block truncate">{user.role && user.role !== 'other' ? roleInfo(user.role).label : 'Settings'}</span>
          </span>
        </NavLink>
      </div>

      <main id="main" tabIndex={-1} className="relative min-h-0 min-w-0 flex-1 overflow-y-auto outline-none">
        {problem && (
          <div className="p-4"><Notice kind="error" title="Your documents and conversations did not load" action={<Button onClick={reload}>Try again</Button>}>{problem}</Notice></div>
        )}
        {problem && !documents && pathname !== '/settings' ? null : chat ? <Outlet /> : <div key={pathname} className="mx-auto w-full max-w-[68rem] px-10 pt-11 pb-16 max-lg:px-7 max-md:px-4 max-md:pt-7"><Outlet /></div>}
      </main>

      <nav aria-label="Main" className="no-print bg-surface border-line flex shrink-0 border-t pb-[env(safe-area-inset-bottom)] md:hidden">
        {NAV.map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => `flex min-w-0 flex-1 flex-col items-center gap-0.5 py-2 text-xs font-medium ${isActive ? 'text-brand' : 'text-muted'}`}>
            {({ isActive }) => <><Icon size={20} strokeWidth={isActive ? 2.4 : 1.8} aria-hidden="true" />{t(label)}</>}
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
