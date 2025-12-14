import { useState, useEffect } from 'react'
import './App.css'

const API_BASE = 'http://localhost:8000'

interface FormField {
  id: string
  label: string
  field_type: string
  x: number
  y: number
  width: number
  height: number
  page: number
  label_position?: string
  suggested_value?: string
  source?: string
}

interface AnalyzeResponse {
  fields: FormField[]
  page_count: number
  page_width: number
  page_height: number
  email_subject: string
  sender_name: string
  sender_email: string
  pdf_id: string
}

interface UserProfile {
  email: string
  name?: string
  phone?: string
  address?: string
  city?: string
  state?: string
  zip_code?: string
  date_of_birth?: string
}

interface KnowledgeSummary {
  contact_count: number
  entity_count: number
  email_count: number
}

type View = 'home' | 'profile' | 'form'

// Icons
const InteractionLogo = () => (
  <img src="/logo.svg" alt="Ink" style={{ width: 28, height: 28 }} />
)

const FormIcon = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <path d="M14 2v6h6" />
    <line x1="16" y1="13" x2="8" y2="13" />
    <line x1="16" y1="17" x2="8" y2="17" />
    <line x1="10" y1="9" x2="8" y2="9" />
  </svg>
)

const ProfileIcon = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
    <circle cx="12" cy="7" r="4" />
  </svg>
)

const SyncIcon = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8" />
    <path d="M3 3v5h5" />
    <path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16" />
    <path d="M16 16h5v5" />
  </svg>
)

const GoogleIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
    <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"/>
    <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
    <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
    <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
  </svg>
)

const ArrowLeft = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
    <path d="M19 12H5M12 19l-7-7 7-7"/>
  </svg>
)

function App() {
  const [user, setUser] = useState<string | null>(null)
  const [userName, setUserName] = useState<string | null>(null)
  const [isConnecting, setIsConnecting] = useState(false)
  const [profile, setProfile] = useState<UserProfile | null>(null)
  const [properties, setProperties] = useState<Record<string, string>>({})
  const [summary, setSummary] = useState<KnowledgeSummary | null>(null)
  const [isIngesting, setIsIngesting] = useState(false)
  const [view, setView] = useState<View>('home')
  const [emailJson, setEmailJson] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [analysisResult, setAnalysisResult] = useState<AnalyzeResponse | null>(null)
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({})
  const [pdfPreview, setPdfPreview] = useState<string | null>(null)
  const [formStep, setFormStep] = useState<'input' | 'edit' | 'download'>('input')

  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const userParam = params.get('user')
    const nameParam = params.get('name')
    const status = params.get('status')
    const errorParam = params.get('error')

    if (errorParam) setError(decodeURIComponent(errorParam))

    if (status === 'connected' && userParam) {
      setUser(userParam)
      setUserName(nameParam)
      window.history.replaceState({}, '', window.location.pathname)
      loadProfile(userParam)
    }

    const savedUser = localStorage.getItem('user')
    if (savedUser) {
      setUser(savedUser)
      setUserName(localStorage.getItem('userName'))
      loadProfile(savedUser)
    }
  }, [])

  useEffect(() => {
    if (user) {
      localStorage.setItem('user', user)
      if (userName) localStorage.setItem('userName', userName)
    }
  }, [user, userName])

  const loadProfile = async (userId: string) => {
    try {
      const response = await fetch(`${API_BASE}/api/profile?user_id=${encodeURIComponent(userId)}`)
      if (response.ok) {
        const data = await response.json()
        setProfile(data.profile)
        setProperties(data.properties || {})
        setSummary(data.summary)
      }
    } catch (e) {
      console.error('Failed to load profile:', e)
    }
  }

  const handleConnectGmail = async () => {
    setIsConnecting(true)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/api/auth/login`)
      if (!response.ok) throw new Error('Failed to start OAuth')
      const { auth_url } = await response.json()
      window.location.href = auth_url
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to connect')
      setIsConnecting(false)
    }
  }

  const handleLogout = async () => {
    if (user) {
      await fetch(`${API_BASE}/api/auth/logout?user_id=${encodeURIComponent(user)}`, { method: 'POST' })
    }
    setUser(null)
    setUserName(null)
    setProfile(null)
    setProperties({})
    setSummary(null)
    localStorage.removeItem('user')
    localStorage.removeItem('userName')
    setView('home')
  }

  const handleTriggerIngestion = async () => {
    if (!user) return
    setIsIngesting(true)
    try {
      await fetch(`${API_BASE}/api/ingest?user_id=${encodeURIComponent(user)}`, { method: 'POST' })
      setTimeout(() => loadProfile(user), 5000)
    } catch (e) {
      console.error('Ingestion error:', e)
    } finally {
      setIsIngesting(false)
    }
  }

  const handleUpdateProfile = async (field: string, value: string) => {
    if (!user || !profile) return
    try {
      await fetch(`${API_BASE}/api/profile?user_id=${encodeURIComponent(user)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ [field]: value }),
      })
      setProfile({ ...profile, [field]: value })
    } catch (e) {
      console.error('Update error:', e)
    }
  }

  const handleAnalyze = async () => {
    setLoading(true)
    setError(null)
    try {
      const parsed = JSON.parse(emailJson)
      let url = `${API_BASE}/api/analyze`
      if (user) url += `?user_id=${encodeURIComponent(user)}`

      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email_json: parsed }),
      })

      if (!response.ok) {
        const err = await response.json()
        throw new Error(err.detail || 'Failed to analyze')
      }

      const result: AnalyzeResponse = await response.json()
      setAnalysisResult(result)

      const initialValues: Record<string, string> = {}
      result.fields.forEach((f) => { initialValues[f.id] = f.suggested_value || '' })
      setFieldValues(initialValues)
      setFormStep('edit')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to analyze')
    } finally {
      setLoading(false)
    }
  }

  const handlePreview = async () => {
    if (!analysisResult) return
    setLoading(true)
    try {
      const fields = analysisResult.fields.map((f) => ({
        id: f.id, value: fieldValues[f.id] || '', x: f.x, y: f.y,
        width: f.width, height: f.height, page: f.page,
        field_type: f.field_type, label_position: f.label_position || 'below',
      }))

      const response = await fetch(`${API_BASE}/api/preview`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          pdf_id: analysisResult.pdf_id, fields,
          page_width: analysisResult.page_width, page_height: analysisResult.page_height,
        }),
      })

      if (!response.ok) throw new Error('Failed to preview')
      const result = await response.json()
      setPdfPreview(result.pdf_base64)
      setFormStep('download')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed')
    } finally {
      setLoading(false)
    }
  }

  const handleDownload = async () => {
    if (!analysisResult) return
    const fields = analysisResult.fields.map((f) => ({
      id: f.id, value: fieldValues[f.id] || '', x: f.x, y: f.y,
      width: f.width, height: f.height, page: f.page,
      field_type: f.field_type, label_position: f.label_position || 'below',
    }))

    const response = await fetch(`${API_BASE}/api/fill`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        pdf_id: analysisResult.pdf_id, fields,
        page_width: analysisResult.page_width, page_height: analysisResult.page_height,
      }),
    })

    if (response.ok) {
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'filled_form.pdf'
      a.click()
      URL.revokeObjectURL(url)
    }
  }

  const handleReset = () => {
    setFormStep('input')
    setEmailJson('')
    setAnalysisResult(null)
    setFieldValues({})
    setPdfPreview(null)
    setError(null)
  }

  const getGreeting = () => {
    const hour = new Date().getHours()
    if (hour < 12) return 'Good morning'
    if (hour < 18) return 'Good afternoon'
    return 'Good evening'
  }

  const getDate = () => {
    return new Date().toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' })
  }

  // Landing page (not logged in)
  if (!user) {
    return (
      <div className="app">
        <div className="landing">
          <div className="login-card">
            <div className="brand">
              <InteractionLogo />
              <div className="brand-text">
                <strong>Ink</strong> by Interaction
              </div>
            </div>

            <p className="login-subtitle">Automatically fill forms with your data</p>

            {error && <div className="error-banner">{error}</div>}

            <button className="google-btn" onClick={handleConnectGmail} disabled={isConnecting}>
              <GoogleIcon />
              {isConnecting ? 'Connecting...' : 'Continue with Google'}
            </button>
          </div>
        </div>
      </div>
    )
  }

  // Profile view
  if (view === 'profile') {
    return (
      <div className="app">
        <div className="dashboard-container">
          <div className="profile-view">
            <div className="profile-card">
              <div className="form-header">
                <h2>Profile</h2>
                <button className="back-btn" onClick={() => setView('home')}>
                  <ArrowLeft /> Back
                </button>
              </div>

              <div className="profile-header">
                <div className="profile-avatar">
                  {(userName || user || '?')[0].toUpperCase()}
                </div>
                <div className="profile-info">
                  <h2>{userName || 'User'}</h2>
                  <p>{user}</p>
                </div>
              </div>

              {summary && (
                <div className="stats-row">
                  <div className="stat-item">
                    <div className="stat-value">{summary.contact_count}</div>
                    <div className="stat-label">Contacts</div>
                  </div>
                  <div className="stat-item">
                    <div className="stat-value">{summary.email_count}</div>
                    <div className="stat-label">Emails</div>
                  </div>
                  <div className="stat-item">
                    <div className="stat-value">{summary.entity_count}</div>
                    <div className="stat-label">Entities</div>
                  </div>
                </div>
              )}

              <div className="profile-section">
                <h3>Personal Information</h3>
                <div className="profile-grid">
                  {[
                    { key: 'name', label: 'Full Name' },
                    { key: 'phone', label: 'Phone' },
                    { key: 'address', label: 'Address' },
                    { key: 'city', label: 'City' },
                    { key: 'state', label: 'State' },
                    { key: 'zip_code', label: 'ZIP' },
                    { key: 'date_of_birth', label: 'Date of Birth' },
                  ].map(({ key, label }) => (
                    <div key={key} className="profile-field">
                      <label>{label}</label>
                      <input
                        type="text"
                        value={(profile as any)?.[key] || ''}
                        onChange={(e) => handleUpdateProfile(key, e.target.value)}
                        placeholder={label}
                      />
                    </div>
                  ))}
                </div>
              </div>

              <button className="btn btn-secondary btn-full" onClick={handleLogout}>
                Sign Out
              </button>
            </div>
          </div>
        </div>
      </div>
    )
  }

  // Form view
  if (view === 'form') {
    return (
      <div className="app">
        <div className="dashboard-container">
          <div className="form-view">
            <div className="form-card">
              <div className="form-header">
                <h2>{formStep === 'input' ? 'Fill Form' : formStep === 'edit' ? 'Review Fields' : 'Preview'}</h2>
                <button className="back-btn" onClick={formStep === 'input' ? () => setView('home') : handleReset}>
                  <ArrowLeft /> {formStep === 'input' ? 'Back' : 'Start Over'}
                </button>
              </div>

              {error && <div className="error-banner">{error}</div>}

              {formStep === 'input' && (
                <>
                  <textarea
                    className="json-input"
                    value={emailJson}
                    onChange={(e) => setEmailJson(e.target.value)}
                    placeholder='Paste email JSON here...'
                  />
                  <button className="btn btn-primary btn-full" onClick={handleAnalyze} disabled={!emailJson.trim() || loading}>
                    {loading ? 'Analyzing...' : 'Analyze'}
                  </button>
                </>
              )}

              {formStep === 'edit' && analysisResult && (
                <div className="fields-section">
                  <div className="email-summary">
                    <h3>{analysisResult.email_subject}</h3>
                    <p>From: {analysisResult.sender_name}</p>
                  </div>

                  <div className="fields-grid">
                    {analysisResult.fields.map((field) => (
                      <div key={field.id} className="field-item">
                        <div className="field-label">
                          {field.label}
                          <span className="field-badge">{field.field_type}</span>
                          {field.source && <span className="field-source">✓ auto-filled</span>}
                        </div>
                        <input
                          className="field-input"
                          type="text"
                          value={fieldValues[field.id] || ''}
                          onChange={(e) => setFieldValues({ ...fieldValues, [field.id]: e.target.value })}
                        />
                      </div>
                    ))}
                  </div>

                  <button className="btn btn-primary btn-full" onClick={handlePreview} disabled={loading}>
                    {loading ? 'Generating...' : 'Generate PDF'}
                  </button>
                </div>
              )}

              {formStep === 'download' && pdfPreview && (
                <>
                  <div className="pdf-preview">
                    <iframe src={`data:application/pdf;base64,${pdfPreview}`} title="Preview" />
                  </div>
                  <div className="actions">
                    <button className="btn btn-secondary" onClick={() => setFormStep('edit')}>Edit</button>
                    <button className="btn btn-primary" onClick={handleDownload}>Download</button>
                  </div>
                </>
              )}
            </div>
          </div>
        </div>
      </div>
    )
  }

  // Dashboard (logged in, home view)
  return (
    <div className="app">
      <div className="dashboard-container">
        <div className="main-card">
          <div className="card-header">
            <div className="card-logo">
              <InteractionLogo />
            </div>
            <div className="card-date">{getDate()}</div>
            <div className="user-avatar" onClick={() => setView('profile')}>
              {(userName || user || '?')[0].toUpperCase()}
            </div>
          </div>

          <div className="card-content">
            <h1 className="greeting">{getGreeting()}, {userName?.split(' ')[0] || 'there'}</h1>
            <p className="greeting-sub">
              {summary ? `${summary.entity_count} data points collected` : 'Sync Gmail to get started'}
            </p>

            <div className="action-grid">
              <div className="action-row">
                <button className="action-btn" onClick={() => setView('form')}>
                  <FormIcon />
                  Fill Form
                </button>
                <button className="action-btn" onClick={() => setView('profile')}>
                  <ProfileIcon />
                  Profile
                </button>
              </div>
              <div className="action-row">
                <button className="action-btn" onClick={handleTriggerIngestion} disabled={isIngesting}>
                  <SyncIcon />
                  {isIngesting ? 'Learning...' : 'Learn About Me'}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default App
