import { locale, t } from './i18n'

// Group names from public playlists often end with the site they came from: "80S Radio - example.com".
const SITE_TAIL = /\s*[-–—|•]\s*(https?:\/\/)?[\w-]+(\.[\w-]+)+\/?\s*$/
export const cleanGroup = (group: string) => group.replace(SITE_TAIL, '').replace(/_/g, ' ') || group

// Monday is 0; 1 January 2024 was a Monday.
export const weekday = (day: number) =>
  new Date(2024, 0, 1 + day).toLocaleDateString(locale.value, { weekday: 'short' })

export const repeatText = (days: number[], time: string) =>
  `${days.length === 7 ? t('rec.daily') : days.map(weekday).join(', ')} ${t('rec.at', { time })}`
