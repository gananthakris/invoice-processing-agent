import { Navigate, Route, Routes } from 'react-router'
import { useAuth } from './auth'
import { Layout } from './Layout'
import { Approvals } from './pages/Approvals'
import { Audit } from './pages/Audit'
import { Dashboard } from './pages/Dashboard'
import { InvoiceDetail } from './pages/InvoiceDetail'
import { Invoices } from './pages/Invoices'
import { Login } from './pages/Login'
import { Settings } from './pages/Settings'
import { Upload } from './pages/Upload'
import { Vendors } from './pages/Vendors'

function RequireAuth() {
  const { user, loading } = useAuth()
  if (loading) return null
  return user ? <Layout /> : <Navigate to="/login" replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth />}>
        <Route index element={<Dashboard />} />
        <Route path="approvals" element={<Approvals />} />
        <Route path="invoices" element={<Invoices />} />
        <Route path="invoices/:id" element={<InvoiceDetail />} />
        <Route path="upload" element={<Upload />} />
        <Route path="vendors" element={<Vendors />} />
        <Route path="audit" element={<Audit />} />
        <Route path="settings" element={<Settings />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
