import { createI18n } from 'vue-i18n'
import enUS from './en-US'
import zhCN from './zh-CN'
import { setFormatLocale } from '../utils/format'

export const SUPPORTED_LOCALES = [
  { value: 'zh-CN', label: '中文' },
  { value: 'en-US', label: 'English' },
] as const

export type AppLocale = (typeof SUPPORTED_LOCALES)[number]['value']

const STORAGE_KEY = 'bgs.locale'

export function isSupportedLocale(value: string): value is AppLocale {
  return SUPPORTED_LOCALES.some((locale) => locale.value === value)
}

function readStoredLocale(): AppLocale {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (stored && isSupportedLocale(stored)) return stored
  } catch {
    // Storage may be unavailable; fall back to the default locale.
  }
  return 'zh-CN'
}

export const i18n = createI18n({
  legacy: false,
  locale: readStoredLocale(),
  fallbackLocale: 'en-US',
  messages: {
    'zh-CN': zhCN,
    'en-US': enUS,
  },
})

export function setLocale(locale: AppLocale): void {
  i18n.global.locale.value = locale
  setFormatLocale(locale)
  document.documentElement.lang = locale
  try {
    window.localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    // Persisting the preference is best-effort.
  }
}

// Keep date, duration and relative-time formatting in sync with the initial locale.
setFormatLocale(readStoredLocale())
document.documentElement.lang = readStoredLocale()
