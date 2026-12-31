import { t } from './i18n'

export interface Station { id: string; source: string; url: string; name: string; group: string; logo: boolean }
export interface Page { total: number; items: Station[]; groups?: string[] }
export interface Source {
  id: string; type: 'playlist' | 'stream' | 'folder'; name: string; url: string
  error: '' | { code: string; params: Record<string, unknown> }; duplicates?: number; truncated?: number; count: number; rev: string
  mine: boolean; editable: boolean; hidden: boolean
}
export interface Library { readOnly: boolean; proxy: boolean; sources: Source[]; favorites: string[]; shared: Shared[]; hiddenShares: Person[] }
export interface StreamInfo {
  available: boolean; contentType?: string; bitrate?: string; sampleRate?: string; channels?: string
  name?: string; genre?: string; description?: string; website?: string; server?: string
}
export type RecordFormat = 'opus' | 'mp3'
export interface Recording {
  format: RecordFormat
  id: number; stationId: string; station: string; startAt: number; duration: number; length: number
  days: number[]; time: string
  bitrate: number; status: 'scheduled' | 'recording' | 'done' | 'failed'; size: number; error: string
}
export interface RecordingList {
  available: boolean; items: Recording[]; used: number; quota: number; keepDays: number; maxMinutes: number
}
export interface Person { id: number; username: string }
export interface Shared extends Person { count: number; rev: string }
export interface Shares { everyone: boolean; users: number[] }
export interface NewSource { type: Source['type']; name: string; url: string; content: string; folder: string; shared?: boolean }

export type Role = 'admin' | 'editor' | 'listener'
export interface User {
  id: number; username: string; role: Role; active: boolean; mustChange: boolean; lastLogin: number | null; language: string | null; recordBitrate: number; recordFormat: RecordFormat
}
export const ROLES: Role[] = ['admin', 'editor', 'listener']

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

async function request<T>(path: string, method = 'GET', body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, {
    method,
    headers: { 'X-Tona': '1', ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
    signal,
  }).catch((error) => {
    if (signal?.aborted) throw error // replaced by a newer request: not a failure
    throw new ApiError(t('error.offline'), 0)
  })
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event('signed-out'))
    const body = await response.json().catch(() => null)
    throw new ApiError(body?.code ? t(`error.${body.code}`, body.params) : t('error.unknown', { status: response.status }), response.status)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const api = {
  me: () => request<User>('/api/auth/me'),
  login: (username: string, password: string) => request<User>('/api/auth/login', 'POST', { username, password }),
  logout: () => request<void>('/api/auth/logout', 'POST'),
  changePassword: (current: string, next: string) => request<User>('/api/auth/password', 'POST', { current, new: next }),
  setLanguage: (language: string) => request<void>('/api/auth/language', 'PUT', { language }),
  users: () => request<User[]>('/api/users'),
  createUser: (user: { username: string; password: string; role: Role }) => request<User>('/api/users', 'POST', user),
  updateUser: (id: number, patch: { password?: string; role?: Role; active?: boolean }) =>
    request<User>(`/api/users/${id}`, 'PATCH', patch),
  deleteUser: (id: number) => request<void>(`/api/users/${id}`, 'DELETE'),
  library: () => request<Library>('/api/library'),
  add: (source: NewSource) => request<Source>('/api/sources', 'POST', source),
  refresh: (id: string) => request<Source>(`/api/sources/${id}/refresh`, 'POST'),
  remove: (id: string) => request<void>(`/api/sources/${id}`, 'DELETE'),
  removeStation: (source: string, id: string) => request<void>(`/api/sources/${source}/stations/${id}`, 'DELETE'),
  setFavorite: (id: string, on: boolean) => request<void>(`/api/favorites/${id}`, on ? 'PUT' : 'DELETE'),
  stations: (params: Record<string, string>, signal?: AbortSignal) =>
    request<Page>(`/api/stations?${new URLSearchParams(params)}`, 'GET', undefined, signal),
  station: (id: string) => request<Station>(`/api/stations/${id}`),
  people: () => request<Person[]>('/api/people'),
  shares: () => request<Shares>('/api/shares'),
  saveShares: (shares: Shares) => request<void>('/api/shares', 'PUT', shares),
  copyFavorites: (owner: number) => request<void>(`/api/favorites/copy/${owner}`, 'POST'),
  clearFavorites: () => request<void>('/api/favorites', 'DELETE'),
  info: (id: string) => request<StreamInfo>(`/api/stations/${id}/info`),
  recordings: () => request<RecordingList>('/api/recordings'),
  record: (body: { stationId: string; minutes: number; startAt: number | null; days: number[]; timezone: string }) => request<Recording>('/api/recordings', 'POST', body),
  stopRecording: (id: number) => request<void>(`/api/recordings/${id}/stop`, 'POST'),
  deleteRecording: (id: number) => request<void>(`/api/recordings/${id}`, 'DELETE'),
  setRecording: (settings: { bitrate?: number; format?: RecordFormat }) => request<void>('/api/auth/recording', 'PUT', settings),
  hideShared: (owner: number, hidden: boolean) => request<void>(`/api/shares/hidden/${owner}`, hidden ? 'PUT' : 'DELETE'),
  hideSource: (id: string, hidden: boolean) => request<void>(`/api/sources/${id}/hidden`, hidden ? 'PUT' : 'DELETE'),
  title: (id: string) => request<{ title: string }>(`/api/stations/${id}/title`),
}
