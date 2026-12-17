// Tiny fetch wrapper: JSON in and out, cookies included, ?owner= added for shared views.
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let currentOwner: string | null = null
export function setOwner(id: string | null) {
  currentOwner = id
}

export async function api<T = unknown>(path: string, opts: RequestInit & { json?: unknown; owner?: boolean } = {}): Promise<T> {
  const { json, owner = true, ...init } = opts
  let url = path
  if (owner && currentOwner) url += (url.includes('?') ? '&' : '?') + 'owner=' + encodeURIComponent(currentOwner)
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(url, {
    credentials: 'same-origin',
    ...init,
    headers,
    body: json !== undefined ? JSON.stringify(json) : init.body,
  })
  if (res.status === 204) return undefined as T
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new ApiError(res.status, typeof body.detail === 'string' ? body.detail : res.statusText)
  return body as T
}
