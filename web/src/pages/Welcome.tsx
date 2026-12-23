import { useState } from 'react'
import { BRAND } from '../brand'
import { api } from '../lib/api'
import { LANGUAGES, type Language } from '../lib/language'
import { ROLES } from '../lib/roles'
import { useSession, useUser } from '../lib/store'
import type { Role, User } from '../lib/types'
import { Button, Field, Notice, useTitle } from '../ui/kit'
import { Logo } from '../ui/Logo'
import { useForm } from './Auth'

export function RoleChoice({ value, onChange }: { value: Role | null; onChange: (role: Role) => void }) {
  return (
    <div className="border-line divide-line divide-y border-y">
      {(Object.keys(ROLES) as Role[]).map((role) => {
        const info = ROLES[role]
        const on = value === role
        return (
          <label key={role} className={`flex gap-4 px-3 py-3.5 transition-colors has-focus-visible:outline-2 ${on ? 'bg-sunken' : 'hover:bg-sunken/60'}`}>
            <input type="radio" name="role" value={role} checked={on} onChange={() => onChange(role)} className="accent-brand mt-1 size-4.5 shrink-0 outline-none" />
            <span>
              <span className="block font-semibold">{info.label}</span>
              <span className="text-muted block text-sm">{on ? info.answers : info.detail}</span>
            </span>
          </label>
        )
      })}
    </div>
  )
}

export function LanguageChoice({ value, onChange }: { value: Language; onChange: (language: Language) => void }) {
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-semibold">Language / भाषा / ભાષા</legend>
      <div className="flex flex-wrap gap-x-7 gap-y-3">
        {(Object.keys(LANGUAGES) as Language[]).map((code) => (
          <label key={code} lang={code} className="flex items-center gap-2.5"><input type="radio" name="language" className="accent-brand size-4.5" checked={value === code} onChange={() => onChange(code)} />{LANGUAGES[code]}</label>
        ))}
      </div>
    </fieldset>
  )
}

export function Welcome() {
  useTitle('Welcome')
  const user = useUser()
  const { setUser, logOut } = useSession()
  const { errors, problem, busy, submit } = useForm()
  const [name, setName] = useState(user.name)
  const [role, setRole] = useState<Role | null>(null)
  const [language, setLanguage] = useState(user.language)
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex items-center justify-between px-6 py-5 sm:px-10">
        <Logo />
        <Button look="quiet" onClick={() => void logOut()}>Log out</Button>
      </header>
      <main className="mx-auto w-full max-w-[38rem] px-4 pt-6 pb-16">
        <form className="space-y-8" noValidate onSubmit={submit(
          () => ({ role: role ? '' : 'Choose one to continue.' }),
          async () => setUser(await api<User>('PATCH', '/auth/me', { name, role, language })),
        )}>
          <LanguageChoice value={language} onChange={setLanguage} />
          <fieldset>
            <legend className="title">How will you primarily use {BRAND}?</legend>
            <p className="text-muted mt-2 mb-6">This sets how answers are written and which tools come first. You can change it in Settings.</p>
            <RoleChoice value={role} onChange={setRole} />
          </fieldset>
          <Field label="What should we call you?" hint="Optional." autoComplete="name" maxLength={60} value={name} onChange={(event) => setName(event.target.value)} />
          {(problem || (errors.role && !role)) && <Notice kind="error">{problem || errors.role}</Notice>}
          <Button type="submit" look="primary" busy={busy} className="min-h-11 px-6">Continue</Button>
        </form>
      </main>
    </div>
  )
}
