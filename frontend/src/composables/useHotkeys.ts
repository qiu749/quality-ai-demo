import { onBeforeUnmount, onMounted, ref, type Ref } from 'vue'
import type { Router } from 'vue-router'
import { closeMobileSidebar, mobileSidebarOpen, toggleSidebar } from '../stores/ui'
import { enterDraft } from '../stores/session'
import {
  closeCommandPalette,
  paletteOpen,
  shortcutHelpOpen,
  toggleCommandPalette,
} from '../stores/commands'
import { triggerUndo } from '../stores/undo'

export function isEditableTarget(target: EventTarget | null): boolean {
  if (!target || !(target instanceof HTMLElement)) return false
  const tag = target.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true
  if (target.isContentEditable) return true
  return false
}

/**
 * Global keyboard-first controller installed once in App.vue.
 */
export function useGlobalHotkeys(router: Router) {
  let chordPrefix = ''
  let chordTimer: number | null = null

  function clearChord() {
    chordPrefix = ''
    if (chordTimer != null) {
      window.clearTimeout(chordTimer)
      chordTimer = null
    }
  }

  function onKeydown(e: KeyboardEvent) {
    const meta = e.metaKey || e.ctrlKey
    const key = e.key.toLowerCase()
    const editable = isEditableTarget(e.target)

    // 1. Cmd/Ctrl + K -> Command Palette (works everywhere, even in inputs)
    if (meta && !e.shiftKey && !e.altKey && key === 'k') {
      e.preventDefault()
      toggleCommandPalette()
      return
    }

    // 2. Cmd/Ctrl + B -> Toggle sidebar (when not in text editor)
    if (meta && !e.shiftKey && !e.altKey && key === 'b' && !editable) {
      e.preventDefault()
      toggleSidebar()
      return
    }

    // 3. Cmd/Ctrl + Shift + O -> New analysis (ChatGPT / Linear style, avoids browser Ctrl+N)
    if (meta && e.shiftKey && !e.altKey && key === 'o') {
      e.preventDefault()
      closeCommandPalette()
      enterDraft()
      router.push('/')
      return
    }

    // 4. Cmd/Ctrl + Z -> Global Undo when outside editable inputs
    if (meta && !e.shiftKey && !e.altKey && key === 'z' && !editable) {
      triggerUndo().then((didUndo) => {
        if (didUndo) e.preventDefault()
      })
      return
    }

    // 5. Escape -> close overlays cleanly
    if (key === 'escape') {
      if (paletteOpen.value) {
        e.preventDefault()
        closeCommandPalette()
        return
      }
      if (shortcutHelpOpen.value) {
        e.preventDefault()
        shortcutHelpOpen.value = false
        return
      }
      if (mobileSidebarOpen.value) {
        e.preventDefault()
        closeMobileSidebar()
        return
      }
      clearChord()
      return
    }

    // Ignore single-key shortcuts while typing or while palette/help is open
    if (editable || meta || e.altKey || paletteOpen.value) return

    // 6. '?' -> Shortcut help modal
    if (e.key === '?' || (e.shiftKey && key === '/')) {
      e.preventDefault()
      shortcutHelpOpen.value = !shortcutHelpOpen.value
      clearChord()
      return
    }

    // 7. '/' -> Focus primary search or workbench composer
    if (e.key === '/' && !e.shiftKey) {
      const searchEl = document.querySelector<HTMLElement>(
        '[data-hotkey-search] input, [data-hotkey-search] textarea, [data-hotkey-search]',
      )
      if (searchEl) {
        e.preventDefault()
        searchEl.focus()
        clearChord()
        return
      }
    }

    // 8. G + <letter> chord navigation (Linear / GitHub style)
    if (chordPrefix === 'g') {
      clearChord()
      const map: Record<string, string> = {
        a: '/',
        r: '/risks',
        s: '/schedules',
        k: '/knowledge',
        l: '/skills',
        m: '/memories',
        p: '/pull-force',
      }
      if (map[key]) {
        e.preventDefault()
        router.push(map[key])
      }
      return
    }

    if (key === 'g' && !e.shiftKey) {
      chordPrefix = 'g'
      chordTimer = window.setTimeout(clearChord, 900)
    }
  }

  onMounted(() => window.addEventListener('keydown', onKeydown))
  onBeforeUnmount(() => {
    clearChord()
    window.removeEventListener('keydown', onKeydown)
  })
}

/**
 * Keyboard J/K/Enter navigation for workspace tables and row lists.
 */
export function useListKeyboardNav<T>(
  items: Ref<T[]>,
  opts: {
    onOpen?: (item: T, index: number) => void
    enabled?: () => boolean
  } = {},
) {
  const activeIndex = ref(-1)

  function onKeydown(e: KeyboardEvent) {
    if (paletteOpen.value || shortcutHelpOpen.value) return
    if (opts.enabled && !opts.enabled()) return
    if (isEditableTarget(e.target) || e.metaKey || e.ctrlKey || e.altKey) return
    const list = items.value || []
    if (!list.length) return

    if (e.key === 'j' || e.key === 'ArrowDown') {
      e.preventDefault()
      activeIndex.value = activeIndex.value < list.length - 1 ? activeIndex.value + 1 : 0
    } else if (e.key === 'k' || e.key === 'ArrowUp') {
      e.preventDefault()
      activeIndex.value = activeIndex.value > 0 ? activeIndex.value - 1 : list.length - 1
    } else if (e.key === 'Enter' && activeIndex.value >= 0 && activeIndex.value < list.length) {
      e.preventDefault()
      opts.onOpen?.(list[activeIndex.value], activeIndex.value)
    }
  }

  onMounted(() => window.addEventListener('keydown', onKeydown))
  onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

  return { activeIndex }
}
