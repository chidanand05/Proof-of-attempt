const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api'

async function apiRequest<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
  })

  const data = await response.json()

  if (!response.ok) {
    throw new Error(data.error || `API request failed: ${response.status}`)
  }

  return data as T
}

export type PortalStatus = {
  portal_id: string
  name: string
  url: string
  current_status: string
  last_checked: string | null
  last_available: string | null
  consecutive_failures: number
  history: Array<{
    observed_at: string
    is_available: boolean
    http_status: number | null
    response_ms: number | null
    simulated: boolean
  }>
  note?: string
}

export type StatusResponse = {
  portals: PortalStatus[]
  as_of: string
  window_mins: number
  note: string
}

export type CreateReportRequest = {
  portal_id: string
  incident_type: string
  incident_timestamp: string
  description: string
}

export type CreateReportResponse = {
  receipt_id: string
  record_hash: string
  sequence_number: number
  report_timestamp: string
  portal_id: string
  portal_name: string
  incident_type: string
  incident_timestamp: string
  portal_status_at_time: string
  monitoring_evidence: unknown[]
  verification_url: string
  note: string
}

export const api = {
  getStatus: () =>
    apiRequest<StatusResponse>('/status'),

  createReport: (data: CreateReportRequest) =>
    apiRequest<CreateReportResponse>('/report', {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  getReceipt: (id: string) =>
    apiRequest<Record<string, unknown>>(
      `/receipt/${encodeURIComponent(id)}`
    ),

  verifyReceipt: (id: string) =>
    apiRequest<Record<string, unknown>>(
      `/verify/${encodeURIComponent(id)}`
    ),
}