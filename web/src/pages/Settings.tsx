import { LogOut } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api, message } from '../lib/api'
import { applyTheme, getTheme, useSession, useUser, type Theme } from '../lib/store'
import type { User } from '../lib/types'
import { Button, Field, Notice, PageHead, useNotify, useTitle } from '../ui/kit'
import { PasswordField, useForm } from './Auth'
import { LanguageChoice, RoleChoice } from './Welcome'

const Part = ({ title, detail, children }: { title: string; detail: string; children: ReactNode }) => (
  <section className="border-line grid gap-x-12 gap-y-5 border-t py-9 lg:grid-cols-[15rem_minmax(0,34rem)]">
    <div><h2 className="heading">{title}</h2><p className="text-muted mt-1 text-sm">{detail}</p></div>
    <div>{children}</div>
  </section>
)

export function Settings() {
  useTitle('Settings')
  const { logOut } = useSession()
  const user = useUser()
  const notify = useNotify()
  const [leaving, setLeaving] = useState(false)
  const leave = async () => {
    setLeaving(true)
    try {
      await logOut()
    } catch (error) {
      notify(message(error), 'error')
      setLeaving(false)
    }
  }
  return (
    <>
      <PageHead title="Settings" action={<Button icon={LogOut} busy={leaving} onClick={leave}>Log out</Button>}>{user.email}</PageHead>
      <Profile />
      <Appearance />
      <Password />
    </>
  )
}

function Profile() {
  const user = useUser()
  const { setUser } = useSession()
  const notify = useNotify()
  const { problem, busy, submit } = useForm()
  const [name, setName] = useState(user.name)
  const [role, setRole] = useState(user.role!)
  const [language, setLanguage] = useState(user.language)
  const changed = name.trim() !== user.name || role !== user.role || language !== user.language
  return (
    <Part title="Profile" detail="Your role sets how answers are written, and which tools and questions come first.">
      <form className="space-y-6" onSubmit={submit(() => ({}), async () => {
        const saved = await api<User>('PATCH', '/auth/me', { name, role, language })
        setUser(saved)
        setName(saved.name)
        notify('Profile saved')
      })}>
        <Field label="Name" autoComplete="name" maxLength={60} value={name} onChange={(event) => setName(event.target.value)} />
        <LanguageChoice value={language} onChange={setLanguage} />
        <fieldset><legend className="mb-1.5 text-sm font-semibold">How you use this app</legend><RoleChoice value={role} onChange={setRole} /></fieldset>
        {problem && <Notice kind="error">{problem}</Notice>}
        <Button type="submit" look="primary" busy={busy} disabled={!changed}>Save profile</Button>
      </form>
    </Part>
  )
}

function Appearance() {
  const [theme, setTheme] = useState(getTheme)
  const choices: [Theme, string][] = [['light', 'Light'], ['dark', 'Dark'], ['system', 'Same as this device']]
  return (
    <Part title="Appearance" detail="Saved on this device.">
      <fieldset><legend className="sr-only">Appearance</legend>
        <div className="flex flex-wrap gap-x-7 gap-y-3">
          {choices.map(([value, label]) => (
            <label key={value} className="flex items-center gap-2.5"><input type="radio" name="theme" className="accent-brand size-4.5" checked={theme === value} onChange={() => { setTheme(value); applyTheme(value) }} />{label}</label>
          ))}
        </div>
      </fieldset>
    </Part>
  )
}

function Password() {
  const notify = useNotify()
  const { errors, problem, busy, submit } = useForm()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  return (
    <Part title="Password" detail="Changing it logs you out on every other device.">
      <form noValidate className="space-y-5" onSubmit={submit(
        () => ({ current: current ? '' : 'Enter your current password.', next: next.length >= 10 ? '' : `Use at least 10 characters. This has ${next.length}.` }),
        async () => {
          await api('POST', '/auth/password', { current_password: current, new_password: next })
          setCurrent('')
          setNext('')
          notify('Password changed')
        },
      )}>
        {problem && <Notice kind="error">{problem}</Notice>}
        <PasswordField label="Current password" value={current} onChange={setCurrent} error={errors.current} />
        <PasswordField label="New password" value={next} onChange={setNext} error={errors.next} isNew />
        <Button type="submit" busy={busy}>Change password</Button>
      </form>
    </Part>
  )
}
