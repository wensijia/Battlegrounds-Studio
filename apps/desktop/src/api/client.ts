import type { ApiErrorBody } from './types'

/**
 * In the browser (Vite dev or the SPA served by FastAPI) the API is same-origin.
 * Inside the Tauri shell the page runs on `tauri://localhost`, so the local API
 * must be addressed explicitly.
 */
export const apiOrigin: string =
  typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
    ? 'http://127.0.0.1:8787'
    : ''

export const apiBase = `${apiOrigin}/api/v1`
export const wsUrl = `${apiOrigin.replace(/^http/, 'ws')}/api/v1/ws`

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: Record<string, unknown> | null
  readonly requestId: string | null

  constructor(
    message: string,
    status: number,
    code = 'REQUEST_FAILED',
    details: Record<string, unknown> | null = null,
    requestId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
    this.requestId = requestId
  }
}

interface RequestOptions {
  method?: string
  body?: unknown
  signal?: AbortSignal
  raw?: boolean
}

async function parseError(response: Response): Promise<ApiError> {
  let body: ApiErrorBody | null = null
  try {
    body = (await response.json()) as ApiErrorBody
  } catch {
    body = null
  }
  return new ApiError(
    body?.error?.message ?? `Request failed with status ${response.status}`,
    response.status,
    body?.error?.code ?? 'HTTP_ERROR',
    body?.error?.details ?? null,
    body?.request_id ?? null,
  )
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  let body: BodyInit | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }
  let response: Response
  try {
    response = await fetch(`${apiBase}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body,
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError(
      'The local API is not reachable. Start it with scripts\\dev-api.ps1.',
      0,
      'API_UNREACHABLE',
    )
  }
  if (!response.ok) {
    throw await parseError(response)
  }
  if (options.raw) {
    return response as unknown as T
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

export async function requestWithTotal<T>(
  path: string,
): Promise<{ items: T; total: number }> {
  const response = await fetch(`${apiBase}${path}`, {
    headers: { Accept: 'application/json' },
  })
  if (!response.ok) {
    throw await parseError(response)
  }
  const total = Number(response.headers.get('X-Total-Count') ?? '0')
  const items = (await response.json()) as T
  return { items, total }
}
