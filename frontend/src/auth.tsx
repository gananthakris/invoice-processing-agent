import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, type Config, type User } from './api'

interface AuthState {
  user: User | null
  config: Config | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
  refreshConfig: () => void
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [config, setConfig] = useState<Config | null>(null)
  const [loading, setLoading] = useState(true)

  const refreshConfig = useCallback(() => { api.config().then(setConfig).catch(() => {}) }, [])

  useEffect(() => {
    refreshConfig()
    api.me().then(setUser).catch(() => setUser(null)).finally(() => setLoading(false))
    const expired = () => setUser(null)
    window.addEventListener('auth:expired', expired)
    return () => window.removeEventListener('auth:expired', expired)
  }, [refreshConfig])

  const login = async (username: string, password: string) => setUser(await api.login(username, password))
  const logout = async () => { await api.logout(); setUser(null) }

  return (
    <AuthContext.Provider value={{ user, config, loading, login, logout, refreshConfig }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth outside AuthProvider')
  return ctx
}
