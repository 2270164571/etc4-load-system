/** Unified HTTP client and portable API URL builder for the Exam Workbench frontend. */

export class ApiError extends Error {
  status: number
  detail: unknown

  constructor(message: string, status: number, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export function apiUrl(path: string): string {
  const clean = path.startsWith('/') ? path : `/${path}`
  return clean.startsWith('/api/') || clean === '/api' ? `.${clean}` : `./api${clean}`
}

export interface RequestOptions {
  method?: string
  body?: unknown
  headers?: Record<string, string>
  signal?: AbortSignal
  fallbackError?: string
}

async function parseErrorDetail(response: Response, fallback: string): Promise<{ message: string; detail: unknown }> {
  const contentType = (response.headers.get('content-type') || '').toLowerCase()
  if (contentType.includes('application/json')) {
    try {
      const payload = await response.json()
      if (payload && typeof payload === 'object' && 'detail' in payload) {
        const d = (payload as { detail: unknown }).detail
        const msg = typeof d === 'string' ? d : JSON.stringify(d)
        return { message: msg || fallback, detail: d }
      }
    } catch {
      // Fall through to generic fallback message
    }
  }
  return { message: fallback || `HTTP ${response.status}`, detail: undefined }
}

export async function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method, body, headers = {}, signal, fallbackError } = options
  const isFormData = typeof FormData !== 'undefined' && body instanceof FormData
  const finalHeaders: Record<string, string> = { ...headers }

  let finalBody: BodyInit | undefined
  if (body !== undefined) {
    if (isFormData) {
      finalBody = body as FormData
    } else if (body instanceof Blob) {
      finalBody = body as BodyInit
    } else if (typeof body === 'string') {
      if (!('Content-Type' in finalHeaders) && !('content-type' in finalHeaders)) {
        finalHeaders['Content-Type'] = 'application/json'
      }
      finalBody = body
    } else {
      if (!('Content-Type' in finalHeaders) && !('content-type' in finalHeaders)) {
        finalHeaders['Content-Type'] = 'application/json'
      }
      finalBody = JSON.stringify(body)
    }
  }

  const response = await fetch(apiUrl(path), {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    headers: Object.keys(finalHeaders).length ? finalHeaders : undefined,
    body: finalBody,
    signal,
  })

  if (!response.ok) {
    const parsed = await parseErrorDetail(response, fallbackError || `请求失败（HTTP ${response.status}）`)
    throw new ApiError(parsed.message, response.status, parsed.detail)
  }

  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}

export async function requestBlob(path: string, options: RequestOptions = {}): Promise<Blob> {
  const { method, body, headers = {}, signal, fallbackError } = options
  const finalHeaders: Record<string, string> = { ...headers }
  let finalBody: BodyInit | undefined
  if (body !== undefined) {
    if (typeof body === 'string' || body instanceof Blob || body instanceof FormData) {
      finalBody = body as BodyInit
    } else {
      if (!('Content-Type' in finalHeaders) && !('content-type' in finalHeaders)) {
        finalHeaders['Content-Type'] = 'application/json'
      }
      finalBody = JSON.stringify(body)
    }
  }

  const response = await fetch(apiUrl(path), {
    method: method ?? (body === undefined ? 'GET' : 'POST'),
    headers: Object.keys(finalHeaders).length ? finalHeaders : undefined,
    body: finalBody,
    signal,
  })
  if (!response.ok) {
    const parsed = await parseErrorDetail(response, fallbackError || `请求失败（HTTP ${response.status}）`)
    throw new ApiError(parsed.message, response.status, parsed.detail)
  }
  return response.blob()
}
