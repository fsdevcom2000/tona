// localStorage can be unavailable (private mode, blocked storage).
export function load<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(`radio:${key}`)
    return raw === null ? fallback : (JSON.parse(raw) as T)
  } catch { return fallback }
}
export function save(key: string, value: unknown): void {
  try { localStorage.setItem(`radio:${key}`, JSON.stringify(value)) } catch { /* ignore */ }
}
