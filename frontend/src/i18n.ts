// Each file in ./locales is a language: add one more JSON file and it appears in the menu.
import { ref, watchEffect } from 'vue'
import en from './locales/en.json'
import { load, save } from './storage'

type Messages = Record<string, string>
const files = import.meta.glob<Messages>('./locales/*.json', { eager: true, import: 'default' })
const messages: Record<string, Messages> = Object.fromEntries(
  Object.entries(files).map(([path, data]) => [path.slice('./locales/'.length, -'.json'.length), data]),
)

export const languages = Object.keys(messages)
  .sort((a, b) => Number(b === 'en') - Number(a === 'en') || a.localeCompare(b))
  .map((code) => ({ code, name: messages[code]['language.name'] }))

const stored = load('lang', 'en')
export const locale = ref(stored in messages ? stored : 'en')

export function setLocale(code: string) {
  if (!(code in messages)) return
  locale.value = code
  save('lang', code)
}

export function t(key: string, params: Record<string, unknown> = {}): string {
  const text = messages[locale.value][key] ?? (en as Messages)[key] ?? key
  return text.replace(/\{(\w+)\}/g, (match, name) => String(params[name] ?? match))
}

watchEffect(() => { document.documentElement.lang = locale.value })
