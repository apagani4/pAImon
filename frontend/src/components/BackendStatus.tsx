import { useCallback, useEffect, useRef, useState } from 'react'

type BackendState = 'checking' | 'available' | 'unavailable'

function isHealthy(data: unknown): data is { status: 'ok' } {
  return typeof data === 'object' && data !== null &&
    'status' in data && data.status === 'ok'
}

export default function BackendStatus() {
  const [status, setStatus] = useState<BackendState>('checking')
  const currentRequest = useRef<AbortController | null>(null)

  const checkBackend = useCallback(async () => {
    currentRequest.current?.abort()
    const controller = new AbortController()
    currentRequest.current = controller
    setStatus('checking')
    const timeout = window.setTimeout(() => controller.abort(), 8000)

    try {
      const response = await fetch('/health', { signal: controller.signal, cache: 'no-store' })
      const data: unknown = await response.json()
      if (currentRequest.current === controller) {
        setStatus(response.status === 200 && isHealthy(data) ? 'available' : 'unavailable')
      }
    } catch {
      if (currentRequest.current === controller) setStatus('unavailable')
    } finally {
      window.clearTimeout(timeout)
    }
  }, [])

  useEffect(() => {
    void checkBackend()
    return () => {
      const request = currentRequest.current
      currentRequest.current = null
      request?.abort()
    }
  }, [checkBackend])

  const label = {
    checking: 'Comprobando conexión',
    available: 'Backend disponible',
    unavailable: 'Backend no disponible',
  }[status]

  return (
    <section className="status-card" aria-labelledby="status-title">
      <div className="card-heading">
        <div>
          <p className="eyebrow">CONEXIÓN</p>
          <h2 id="status-title">Estado del backend</h2>
        </div>
        <span className="card-number" aria-hidden="true">01</span>
      </div>
      <div className="status-line" role="status" aria-live="polite">
        <span className={`status-dot ${status}`} aria-hidden="true" />
        <strong>{label}</strong>
      </div>
      <p className="status-description">
        {status === 'checking'
          ? 'Estamos comprobando si el servicio responde.'
          : status === 'available'
            ? 'El servicio responde correctamente.'
            : 'No se ha podido comprobar la conexión. Inténtalo de nuevo.'}
      </p>
      <button type="button" className="retry-button" onClick={() => void checkBackend()} disabled={status === 'checking'}>
        Volver a comprobar <span aria-hidden="true">↗</span>
      </button>
    </section>
  )
}
