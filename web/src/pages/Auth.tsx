import { Eye, EyeOff } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, message, openSession } from '../lib/api'
import { useSession } from '../lib/store'
import type { Options } from '../lib/types'
import { Button, Field, Notice, useNotify, useTitle } from '../ui/kit'
import { Logo } from '../ui/Logo'

/** The product in one picture: an answer, tied to the words it came from. The tape is the logo's L. */
function Exhibit() {
  const area = useRef<HTMLDivElement>(null)
  const from = useRef<HTMLSpanElement>(null)
  const to = useRef<HTMLSpanElement>(null)
  const [tape, setTape] = useState<{ x: number; top: number; end: number; y: number } | null>(null)
  useEffect(() => {
    const measure = () => {
      const base = area.current?.getBoundingClientRect()
      const start = from.current?.getBoundingClientRect()
      const line = to.current?.getClientRects()[0]
      if (!base || !start || !line) return // hidden on small screens, or already gone
      setTape({ x: start.left - base.left, top: start.bottom - base.top, end: line.left - base.left, y: line.top - base.top + line.height / 2 })
    }
    const watch = new ResizeObserver(measure)
    watch.observe(area.current!)
    void document.fonts.ready.then(measure)
    return () => watch.disconnect()
  }, [])
  const WIDTH = 24
  return (
    <div className="bg-rail flex flex-col justify-center overflow-hidden px-14 py-12 text-white max-lg:hidden xl:px-20">
      <p className="max-w-[19ch] font-serif text-[2.6rem] leading-[1.1] font-medium tracking-[-0.02em] xl:text-[3.1rem]">Every answer, tied to the page it came from.</p>
      <div ref={area} aria-hidden="true" className="relative mt-14 max-w-[36rem]">
        <p className="font-serif text-[1.35rem] leading-relaxed">
          Either party may end the lease with<br />60 days notice
          <span ref={from} className="ml-1.5 inline-flex size-6 items-center justify-center rounded-t-[4px] bg-[#e2668a] align-[0.05em] font-sans text-sm font-bold text-[#2b0a15]">1</span>
        </p>
        <div className="mt-9 ml-52 rounded-[4px] bg-[#f3f7f4] px-9 py-8 font-serif text-[1.02rem] leading-relaxed text-[#14221e]">
          <p className="font-semibold">8. Termination</p>
          <p className="mt-2"><span ref={to} className="bg-[#f8cfdb]">Either party may end this lease with 60 days written notice.</span> Notice is given when it is delivered to the address in clause 1.</p>
          <p className="mt-2 text-[#53655e]">On the last day of the term the tenant returns the keys and leaves the premises clean.</p>
        </div>
        {tape && (
          <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
            <path fill="#e2668a" d={`M${tape.x} ${tape.top - 1}h${WIDTH}V${tape.y - WIDTH / 2}L${tape.x} ${tape.y + WIDTH / 2}z`} />
            <path className="tape-draw" style={{ transformOrigin: `${tape.x}px 0` }} fill="#c53a63"
              d={`M${tape.x + WIDTH} ${tape.y - WIDTH / 2}H${tape.end - 4}l-8 ${WIDTH / 2} 8 ${WIDTH / 2}H${tape.x}z`} />
          </svg>
        )}
      </div>
    </div>
  )
}

function Frame({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  useTitle(title)
  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(26rem,2fr)_3fr]">
      <main className="bg-surface flex flex-col px-6 py-8 sm:px-12">
        <Link to="/login" className="self-start rounded"><Logo size={30} /></Link>
        <div className="mx-auto my-auto w-full max-w-[24rem] py-12">
          <h1 className="title">{title}</h1>
          {intro && <p className="text-muted mt-2">{intro}</p>}
          <div className="mt-8">{children}</div>
        </div>
        <p className="text-muted text-sm">Explains documents. Not legal advice.</p>
      </main>
      <Exhibit />
    </div>
  )
}

const MIN = 10
const badEmail = (email: string) => (/^\S+@\S+\.\S+$/.test(email.trim()) ? '' : 'Enter an email address, such as name@example.com.')
const badPassword = (password: string) => (password.length >= MIN ? '' : `Use at least ${MIN} characters. This has ${password.length}.`)

export function PasswordField({ label = 'Password', value, onChange, error, isNew = false, action }: {
  label?: string
  value: string
  onChange: (value: string) => void
  error?: string
  isNew?: boolean
  action?: ReactNode
}) {
  const [shown, setShown] = useState(false)
  const Icon = shown ? EyeOff : Eye
  return (
    <Field label={label} type={shown ? 'text' : 'password'} value={value} maxLength={128} error={error}
      hint={isNew ? `At least ${MIN} characters. A few unrelated words work well.` : undefined}
      autoComplete={isNew ? 'new-password' : 'current-password'} onChange={(event) => onChange(event.target.value)}
      action={
        <span className="flex items-center gap-4 text-sm">
          {action}
          <button type="button" aria-pressed={shown} onClick={() => setShown(!shown)} className="text-muted hover:text-ink inline-flex items-center gap-1.5 rounded">
            <Icon size={15} aria-hidden="true" />{shown ? 'Hide' : 'Show'}<span className="sr-only"> {label.toLowerCase()}</span>
          </button>
        </span>
      } />
  )
}

const LINK = 'text-brand font-semibold underline-offset-4 hover:underline rounded'

/** Shared by the forms: checks first, then sends, and shows what went wrong. */
export function useForm() {
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [problem, setProblem] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = (checks: () => Record<string, string>, work: () => Promise<void>) => async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = event.currentTarget
    const found = checks()
    setErrors(found)
    setProblem('')
    if (Object.values(found).some(Boolean)) {
      requestAnimationFrame(() => form.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus())
      return
    }
    setBusy(true)
    try {
      await work()
    } catch (error) {
      setProblem(message(error))
    } finally {
      setBusy(false)
    }
  }
  return { errors, problem, busy, submit }
}

function Credentials({ kind }: { kind: 'login' | 'register' }) {
  const { setUser } = useSession()
  const { errors, problem, busy, submit } = useForm()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const creating = kind === 'register'
  return (
    <form noValidate className="space-y-5" onSubmit={submit(
      () => ({ email: badEmail(email), password: creating ? badPassword(password) : password ? '' : 'Enter your password.' }),
      async () => setUser(await openSession(kind, email.trim(), password)),
    )}>
      {problem && <Notice kind="error">{problem}</Notice>}
      <Field label="Email" type="email" autoComplete="email" autoFocus value={email} error={errors.email} onChange={(event) => setEmail(event.target.value)} />
      <PasswordField value={password} onChange={setPassword} error={errors.password} isNew={creating}
        action={!creating && <Link to="/forgot-password" className={LINK}>Forgot password?</Link>} />
      <Button type="submit" look="primary" busy={busy} className="min-h-11 w-full">{creating ? 'Create account' : 'Log in'}</Button>
    </form>
  )
}

export const Login = () => (
  <Frame title="Log in">
    <Credentials kind="login" />
    <p className="text-muted mt-7">New here? <Link to="/register" className={LINK}>Create an account</Link></p>
  </Frame>
)

export const Register = () => (
  <Frame title="Create your account" intro="Your documents are private to this account.">
    <Credentials kind="register" />
    <p className="text-muted mt-7">Already have an account? <Link to="/login" className={LINK}>Log in</Link></p>
  </Frame>
)

export function ForgotPassword() {
  const { errors, problem, busy, submit } = useForm()
  const [email, setEmail] = useState('')
  const [result, setResult] = useState<Options | null>(null)
  if (result) {
    return (
      <Frame title={result.reset_email ? 'Check your email' : 'Ask for a reset link'}>
        {result.reset_email ? (
          <p>If <strong>{email.trim()}</strong> has an account, a link to choose a new password is on its way. Check the spam folder if it does not arrive in a few minutes.</p>
        ) : (
          <div className="space-y-4">
            <p>Email is not set up on this installation, so no message was sent. The person who runs it can make a link for you with this command:</p>
            <pre className="bg-sunken rounded-control p-3 text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">python -m legalmind reset-link {email.trim()}</pre>
          </div>
        )}
        <Link to="/login" className="btn btn-plain mt-7">Back to log in</Link>
      </Frame>
    )
  }
  return (
    <Frame title="Reset your password" intro="Enter the email you use here, and we will help you choose a new password.">
      <form noValidate className="space-y-5" onSubmit={submit(
        () => ({ email: badEmail(email) }),
        async () => setResult(await api<Options>('POST', '/auth/password/forgot', { email: email.trim() })),
      )}>
        {problem && <Notice kind="error">{problem}</Notice>}
        <Field label="Email" type="email" autoComplete="email" autoFocus value={email} error={errors.email} onChange={(event) => setEmail(event.target.value)} />
        <Button type="submit" look="primary" busy={busy} className="min-h-11 w-full">Get a reset link</Button>
      </form>
      <p className="mt-7"><Link to="/login" className={LINK}>Back to log in</Link></p>
    </Frame>
  )
}

export function ResetPassword() {
  const { errors, problem, busy, submit } = useForm()
  const { setUser } = useSession()
  const notify = useNotify()
  const navigate = useNavigate()
  // Read once and removed from the address, so it does not stay in the browser history.
  const [token] = useState(() => {
    const value = location.hash.slice(1)
    if (value) history.replaceState(history.state, '', location.pathname)
    return value || resetToken
  })
  resetToken = token
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  if (!token) {
    return (
      <Frame title="This link is not complete" intro="Open the link from your email again, or ask for a new one.">
        <Link to="/forgot-password" className="btn btn-primary">Get a reset link</Link>
      </Frame>
    )
  }
  return (
    <Frame title="Choose a new password" intro="This logs you out on every device.">
      <form noValidate className="space-y-5" onSubmit={submit(
        () => ({ password: badPassword(password), again: again === password ? '' : 'The two passwords are different.' }),
        async () => {
          await api('POST', '/auth/password/reset', { token, password })
          resetToken = ''
          setUser(null)
          notify('Password changed. Log in with the new one.')
          navigate('/login', { replace: true })
        },
      )}>
        {problem && <Notice kind="error" action={<Link to="/forgot-password" className="font-semibold underline">Get a new link</Link>}>{problem}</Notice>}
        <PasswordField label="New password" value={password} onChange={setPassword} error={errors.password} isNew />
        <PasswordField label="New password again" value={again} onChange={setAgain} error={errors.again} />
        <Button type="submit" look="primary" busy={busy} className="min-h-11 w-full">Change password</Button>
      </form>
    </Frame>
  )
}
/** Outlives a remount of the page, because the address no longer has it. */
let resetToken = ''
