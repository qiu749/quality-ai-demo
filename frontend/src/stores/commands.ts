import { ref } from 'vue'

export interface CommandItem {
  id: string
  title: string
  subtitle?: string
  group: 'context' | 'intent' | 'navigate' | 'conversation' | 'skill' | 'system'
  keywords?: string[]
  shortcut?: string[]
  badge?: string
  run: () => unknown | Promise<unknown>
}

export const paletteOpen = ref(false)
export const paletteInitialQuery = ref('')
export const shortcutHelpOpen = ref(false)

// Views can register contextual commands that appear at the top of Cmd+K while mounted
const pageCommandSets = new Map<string, () => CommandItem[]>()
export const pageCommandVersion = ref(0)

export function registerPageCommands(scopeId: string, provider: () => CommandItem[]): () => void {
  pageCommandSets.set(scopeId, provider)
  pageCommandVersion.value += 1
  return () => {
    pageCommandSets.delete(scopeId)
    pageCommandVersion.value += 1
  }
}

export function getRegisteredPageCommands(): CommandItem[] {
  const out: CommandItem[] = []
  for (const fn of pageCommandSets.values()) {
    try {
      out.push(...fn())
    } catch {
      /* ignore */
    }
  }
  return out
}

export function openCommandPalette(initialQuery = '') {
  paletteInitialQuery.value = initialQuery
  paletteOpen.value = true
}

export function closeCommandPalette() {
  paletteOpen.value = false
  paletteInitialQuery.value = ''
}

export function toggleCommandPalette() {
  if (paletteOpen.value) closeCommandPalette()
  else openCommandPalette()
}
