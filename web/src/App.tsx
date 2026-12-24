import { Navigate, Route, Routes, useLocation } from 'react-router'
import { SessionProvider, useSession, WorkspaceProvider } from './lib/store'
import { Analyse } from './pages/Analyse'
import { Ask } from './pages/Ask'
import { ForgotPassword, Login, Register, ResetPassword } from './pages/Auth'
import { DocumentPage, Documents } from './pages/Documents'
import { Home } from './pages/Home'
import { Landing } from './pages/Landing'
import { LawyerBrowse, LawyerChat, LawyerPage, LawyerRequests } from './pages/Lawyers'
import { SearchPage } from './pages/Search'
import { Settings } from './pages/Settings'
import { Welcome } from './pages/Welcome'
import { Button, Empty, Notice, ToastProvider, useNotify, useTitle } from './ui/kit'
import { Mark } from './ui/Logo'
import { Shell } from './ui/Shell'

const Loading = () => (
  <div role="status" aria-label="Loading" className="flex h-dvh items-center justify-center"><span className="breathe"><Mark size={52} /></span></div>
)

export function App() {
  return (
    <ToastProvider>
      <SessionProvider loading={<Loading />} failed={(text, retry) => (
        <div className="mx-auto flex h-dvh max-w-lg flex-col justify-center gap-6 px-4">
          <Mark size={44} />
          <Notice kind="error" title="The app could not start" action={<Button onClick={retry}>Try again</Button>}>{text}</Notice>
        </div>
      )}>
        <Pages />
      </SessionProvider>
    </ToastProvider>
  )
}

function Pages() {
  const { user } = useSession()
  const notify = useNotify()
  const location = useLocation()
  if (!user) {
    return (
      <Routes>
        <Route index element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="*" element={<Navigate to="/login" replace state={{ from: location.pathname }} />} />
      </Routes>
    )
  }
  if (location.pathname === '/reset-password') return <ResetPassword />
  if (!user.role) return <Welcome />
  const back = (location.state as { from?: string } | null)?.from ?? '/'
  return (
    // The key makes sure that nothing of one account stays in memory for the next.
    <WorkspaceProvider key={user.id} notify={notify}>
      <Routes>
        {['/login', '/register', '/forgot-password'].map((path) => <Route key={path} path={path} element={<Navigate to={back} replace />} />)}
        <Route element={<Shell />}>
          <Route index element={<Home />} />
          <Route path="ask/:id?" element={<Ask />} />
          <Route path="documents" element={<Documents />} />
          <Route path="documents/:id" element={<DocumentPage />} />
          <Route path="analyse/:task?" element={<Analyse />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="lawyers" element={<LawyerChat />} />
          <Route path="lawyers/browse" element={<LawyerBrowse />} />
          <Route path="lawyers/requests" element={<LawyerRequests />} />
          <Route path="lawyers/:id" element={<LawyerPage />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Missing />} />
        </Route>
      </Routes>
    </WorkspaceProvider>
  )
}

function Missing() {
  useTitle('Page not found')
  return <Empty title="There is no page at this address">Use the menu to find what you were looking for.</Empty>
}
