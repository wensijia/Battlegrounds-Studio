<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ApiError, systemApi } from '../api'
import type { BrowseEntry, BrowseListing, DriveEntry } from '../api/types'
import { formatBytes } from '../utils/format'
import {
  clearPickerHistory,
  pushPickerHistory,
  readLastDirectory,
  readPickerHistory,
  removePickerHistory,
  writeLastDirectory,
  type PickerHistoryEntry,
} from '../utils/pickerHistory'

const props = withDefaults(
  defineProps<{
    open: boolean
    title?: string
    extensions?: string
    initialPath?: string
  }>(),
  {
    title: '',
    extensions: '',
    initialPath: '',
  },
)

const emit = defineEmits<{
  close: []
  select: [path: string]
}>()

const { t } = useI18n()
const dialog = ref<HTMLElement | null>(null)
const pathInput = ref('')
const listing = ref<BrowseListing | null>(null)
const selected = ref<BrowseEntry | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const drives = ref<DriveEntry[]>([])
const drivesLoading = ref(false)
const drivesError = ref(false)
const history = ref<PickerHistoryEntry[]>([])
let previousFocus: HTMLElement | null = null

async function load(path?: string, recordHistory = true): Promise<boolean> {
  loading.value = true
  error.value = null
  try {
    const next = await systemApi.browse(path, props.extensions || undefined)
    listing.value = next
    pathInput.value = next.path
    selected.value = null
    writeLastDirectory(next.path)
    if (recordHistory) {
      history.value = pushPickerHistory(history.value, { path: next.path, kind: 'dir' })
    }
    return true
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('filePicker.loadFailed')
    return false
  } finally {
    loading.value = false
  }
}

async function loadDrives(): Promise<void> {
  drivesLoading.value = true
  drivesError.value = false
  try {
    const payload = await systemApi.drives()
    drives.value = payload.drives
  } catch {
    drives.value = []
    drivesError.value = true
  } finally {
    drivesLoading.value = false
  }
}

function openDirectory(path: string): void {
  void load(path)
}

function goParent(): void {
  const parent = listing.value?.parent
  if (parent) void load(parent)
}

function goTypedPath(): void {
  const value = pathInput.value.trim()
  if (value) void load(value)
}

function chooseFile(entry: BrowseEntry): void {
  selected.value = entry
}

function entryName(path: string): string {
  const parts = path.split(/[\\/]/).filter(Boolean)
  return parts[parts.length - 1] ?? path
}

function selectHistoryEntry(entry: PickerHistoryEntry): void {
  if (entry.kind === 'dir') {
    void load(entry.path)
    return
  }
  selected.value = { name: entryName(entry.path), path: entry.path, size: null }
}

function confirmHistoryEntry(entry: PickerHistoryEntry): void {
  if (entry.kind === 'dir') {
    void load(entry.path)
    return
  }
  confirmFile({ name: entryName(entry.path), path: entry.path, size: null })
}

function forgetHistoryEntry(path: string): void {
  history.value = removePickerHistory(history.value, path)
}

function forgetAllHistory(): void {
  clearPickerHistory()
  history.value = []
}

function confirmFile(entry: BrowseEntry | null = selected.value): void {
  if (!entry) return
  history.value = pushPickerHistory(history.value, { path: entry.path, kind: 'file' })
  emit('select', entry.path)
}

function onBackdrop(event: MouseEvent): void {
  if (event.target === event.currentTarget) emit('close')
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab' || !dialog.value) return
  const focusable = dialog.value.querySelectorAll<HTMLElement>(
    'button:not(:disabled), input:not(:disabled), [tabindex]:not([tabindex="-1"])',
  )
  if (focusable.length === 0) return
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first?.focus()
  }
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      previousFocus = document.activeElement as HTMLElement | null
      document.addEventListener('keydown', onKeydown)
      document.body.style.overflow = 'hidden'
      history.value = readPickerHistory()
      void loadDrives()
      const initial = props.initialPath.trim()
      const last = initial ? '' : readLastDirectory()
      const loaded = await load(initial || last || undefined, false)
      if (!loaded && last) await load(undefined, false)
      await nextTick()
      dialog.value?.querySelector<HTMLElement>('input')?.focus()
    } else {
      document.removeEventListener('keydown', onKeydown)
      document.body.style.overflow = ''
      previousFocus?.focus()
      previousFocus = null
      listing.value = null
      selected.value = null
      error.value = null
    }
  },
)

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKeydown)
  document.body.style.overflow = ''
})
</script>

<template>
  <Teleport to="body">
    <Transition name="dialog">
      <div v-if="open" class="dialog-backdrop" @click="onBackdrop">
        <div ref="dialog" class="dialog dialog-wide card" role="dialog" aria-modal="true">
          <header class="dialog-head">
            <div>
              <h2 class="dialog-title">{{ title || t('filePicker.title') }}</h2>
              <p class="dialog-message">{{ t('filePicker.hint') }}</p>
            </div>
          </header>

          <div class="picker-drives">
            <span class="picker-label">{{ t('filePicker.drives') }}</span>
            <div class="picker-chips">
              <button
                v-for="drive in drives"
                :key="drive.path"
                class="btn btn-ghost btn-sm picker-drive"
                type="button"
                :title="drive.label || drive.path"
                :disabled="loading"
                @click="openDirectory(drive.path)"
              >
                <span class="mono">{{ drive.name }}</span>
                <span v-if="drive.label" class="muted small picker-drive-label">{{ drive.label }}</span>
              </button>
              <span v-if="drivesLoading" class="muted small">{{ t('filePicker.drivesLoading') }}</span>
              <span v-else-if="drivesError" class="muted small">{{ t('filePicker.drivesFailed') }}</span>
              <span v-else-if="drives.length === 0" class="muted small">{{ t('filePicker.drivesEmpty') }}</span>
            </div>
          </div>

          <div class="picker-toolbar">
            <button class="btn btn-ghost btn-sm" type="button" :disabled="!listing?.parent || loading" @click="goParent">
              {{ t('filePicker.parent') }}
            </button>
            <input
              v-model="pathInput"
              class="input mono"
              type="text"
              spellcheck="false"
              :aria-label="t('filePicker.path')"
              @keydown.enter.prevent="goTypedPath"
            />
            <button class="btn btn-ghost btn-sm" type="button" :disabled="loading" @click="goTypedPath">
              {{ t('filePicker.go') }}
            </button>
          </div>

          <div v-if="error" class="notice notice-error">{{ error }}</div>

          <div v-if="history.length > 0" class="picker-history">
            <div class="picker-history-head">
              <span class="picker-label">{{ t('filePicker.recent') }}</span>
              <button class="btn btn-ghost btn-sm" type="button" @click="forgetAllHistory">
                {{ t('filePicker.clearHistory') }}
              </button>
            </div>
            <div class="picker-history-list">
              <div v-for="entry in history" :key="entry.path" class="picker-history-row">
                <button
                  class="picker-row picker-history-open"
                  :class="{ active: selected?.path === entry.path }"
                  type="button"
                  :title="entry.path"
                  @click="selectHistoryEntry(entry)"
                  @dblclick="confirmHistoryEntry(entry)"
                >
                  <span class="picker-icon" aria-hidden="true">{{ entry.kind === 'dir' ? '▸' : '♪' }}</span>
                  <span class="picker-name">{{ entry.path }}</span>
                </button>
                <button
                  class="btn btn-ghost btn-sm picker-history-remove"
                  type="button"
                  :aria-label="t('filePicker.removeHistory')"
                  :title="t('filePicker.removeHistory')"
                  @click="forgetHistoryEntry(entry.path)"
                >
                  ×
                </button>
              </div>
            </div>
          </div>

          <div class="picker-list" :aria-busy="loading">
            <div v-if="loading" class="picker-status muted">{{ t('filePicker.loading') }}</div>
            <template v-else-if="listing">
              <div v-if="listing.directories.length === 0 && listing.files.length === 0" class="picker-status muted">
                {{ t('filePicker.empty') }}
              </div>
              <button
                v-for="dir in listing.directories"
                :key="`dir-${dir.path}`"
                class="picker-row"
                type="button"
                @click="openDirectory(dir.path)"
              >
                <span class="picker-icon" aria-hidden="true">▸</span>
                <span class="picker-name">{{ dir.name }}</span>
              </button>
              <button
                v-for="file in listing.files"
                :key="`file-${file.path}`"
                class="picker-row picker-file"
                :class="{ active: selected?.path === file.path }"
                type="button"
                :title="file.path"
                @click="chooseFile(file)"
                @dblclick="confirmFile(file)"
              >
                <span class="picker-icon" aria-hidden="true">♪</span>
                <span class="picker-name">{{ file.name }}</span>
                <span class="muted small">{{ file.size ? formatBytes(file.size) : '' }}</span>
              </button>
            </template>
          </div>

          <div class="picker-selected mono">
            {{ selected ? selected.path : t('filePicker.noneSelected') }}
          </div>

          <footer class="dialog-actions">
            <button class="btn" type="button" @click="emit('close')">
              {{ t('common.cancel') }}
            </button>
            <button
              class="btn btn-primary"
              type="button"
              :disabled="!selected || loading"
              @click="confirmFile()"
            >
              {{ t('filePicker.choose') }}
            </button>
          </footer>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.dialog-wide {
  display: flex;
  flex-direction: column;
  width: min(680px, 100%);
}
.picker-label {
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--muted);
  white-space: nowrap;
}
.picker-drives {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 14px;
}
.picker-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.picker-drive {
  border: 1px solid rgba(255, 255, 255, 0.1);
}
.picker-drive-label {
  margin-left: 6px;
  max-width: 120px;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.picker-toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 16px;
}
.picker-toolbar .input {
  flex: 1;
  min-width: 0;
}
.picker-list {
  display: flex;
  flex-direction: column;
  min-height: 240px;
  max-height: 46vh;
  margin-top: 12px;
  padding: 6px;
  overflow-y: auto;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.02);
}
.picker-history {
  margin-top: 12px;
}
.picker-history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.picker-history-list {
  display: flex;
  flex-direction: column;
  max-height: 128px;
  margin-top: 4px;
  overflow-y: auto;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.02);
}
.picker-history-row {
  display: flex;
  gap: 4px;
  align-items: center;
  padding: 0 4px;
}
.picker-history-open {
  flex: 1;
  min-width: 0;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
}
.picker-history-open.active {
  border-color: rgba(232, 163, 61, 0.55);
  background: rgba(232, 163, 61, 0.12);
}
.picker-history-remove {
  flex: 0 0 auto;
}
.picker-status {
  display: grid;
  place-items: center;
  padding: 32px 12px;
  font-size: 13px;
}
.picker-row {
  display: flex;
  gap: 10px;
  align-items: center;
  width: 100%;
  padding: 8px 10px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: none;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.picker-row:hover {
  background: rgba(255, 255, 255, 0.05);
}
.picker-row.picker-file.active {
  border-color: rgba(232, 163, 61, 0.55);
  background: rgba(232, 163, 61, 0.12);
}
.picker-icon {
  flex: 0 0 16px;
  color: var(--muted);
  text-align: center;
}
.picker-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.picker-selected {
  margin-top: 10px;
  min-height: 18px;
  font-size: 12px;
  color: var(--muted);
  overflow-wrap: anywhere;
}
.small {
  font-size: 12px;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}
</style>
