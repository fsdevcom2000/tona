import type { Source } from './api'

// The first keyword found in the playlist name decides its icon.
const RULES: [RegExp, string][] = [
  [/80|retro|disco/i, 'disc-3'], [/90|oldies/i, 'clock'], [/rock|metal/i, 'guitar'], [/pop|top|hit/i, 'star'],
  [/arab|world|latin/i, 'globe'], [/chill|lounge|ambient|relax/i, 'moon'], [/classic/i, 'piano'],
  [/electro|dance|house|techno|trance/i, 'cpu'], [/hip.?hop|rap/i, 'mic-vocal'], [/jazz|blues/i, 'martini'],
]

export function sourceIcon(source: Source): string {
  const match = RULES.find(([pattern]) => pattern.test(source.name))
  if (match) return match[1]
  if (source.type === 'folder') return 'folder'
  return source.type === 'stream' ? 'audio-lines' : 'list-music'
}
