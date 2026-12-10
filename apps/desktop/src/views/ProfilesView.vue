<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { storeToRefs } from 'pinia'
import EmptyState from '../components/EmptyState.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusPill from '../components/StatusPill.vue'
import { ApiError, profileApi } from '../api'
import type { ProfileList } from '../api/types'
import { useAppStore } from '../stores/app'
import { formatDateTime } from '../utils/format'

const { t } = useI18n()
const store = useAppStore()
const { actionPending } = storeToRefs(store)

const data = ref<ProfileList | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const newName = ref('')
const editingId = ref<string | null>(null)
const editingName = ref('')
const busy = ref<string | null>(null)

async function load(): Promise<void> {
  loading.value = true
  error.value = null
  try {
    data.value = await profileApi.list()
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('profiles.loadFailed')
  } finally {
    loading.value = false
  }
}

async function create(): Promise<void> {
  const name = newName.value.trim()
  if (!name) return
  busy.value = 'create'
  try {
    await profileApi.create(name)
    newName.value = ''
    await load()
    await store.refreshDashboard(true)
    store.notify(t('profiles.createdToast', { name }), 'success')
  } catch (err) {
    store.notify(
      err instanceof ApiError ? err.message : t('profiles.createFailed'),
      'error',
    )
  } finally {
    busy.value = null
  }
}

async function activate(id: string): Promise<void> {
  busy.value = id
  try {
    await profileApi.activate(id)
    await load()
    await store.refreshDashboard(true)
    store.notify(t('profiles.activatedToast'), 'success')
  } catch (err) {
    store.notify(
      err instanceof ApiError ? err.message : t('profiles.activateFailed'),
      'error',
    )
  } finally {
    busy.value = null
  }
}

function startRename(id: string, current: string): void {
  editingId.value = id
  editingName.value = current
}

async function saveRename(): Promise<void> {
  if (!editingId.value) return
  const name = editingName.value.trim()
  if (!name) return
  busy.value = editingId.value
  try {
    await profileApi.rename(editingId.value, name)
    editingId.value = null
    await load()
    store.notify(t('profiles.renamedToast'), 'success')
  } catch (err) {
    store.notify(
      err instanceof ApiError ? err.message : t('profiles.renameFailed'),
      'error',
    )
  } finally {
    busy.value = null
  }
}

async function remove(id: string, name: string): Promise<void> {
  if (!window.confirm(t('profiles.deleteConfirm', { name }))) return
  busy.value = id
  try {
    await profileApi.remove(id)
    await load()
    await store.refreshDashboard(true)
    store.notify(t('profiles.deletedToast'), 'success')
  } catch (err) {
    store.notify(
      err instanceof ApiError ? err.message : t('profiles.deleteFailed'),
      'error',
    )
  } finally {
    busy.value = null
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <PageHeader
    :eyebrow="t('profiles.eyebrow')"
    :title="t('profiles.title')"
    :subtitle="t('profiles.subtitle')"
  />

  <div v-if="error" class="notice notice-error">{{ error }}</div>

  <section class="card">
    <div class="card-head">
      <h2>{{ t('profiles.newProfile') }}</h2>
      <span class="spacer" />
      <span class="faint">
        {{
          data
            ? t('profiles.used', { used: data.items.length, max: data.max_profiles })
            : '—'
        }}
      </span>
    </div>
    <form class="row" @submit.prevent="create">
      <input
        v-model="newName"
        class="input"
        style="max-width: 320px"
        maxlength="80"
        :placeholder="t('profiles.placeholder')"
        :aria-label="t('profiles.newNameAria')"
      />
      <button
        class="btn btn-primary"
        type="submit"
        :disabled="
          !newName.trim() ||
          busy === 'create' ||
          (data?.items.length ?? 0) >= (data?.max_profiles ?? 8)
        "
      >
        {{ t('profiles.create') }}
      </button>
    </form>
  </section>

  <div v-if="loading" class="profile-grid">
    <div v-for="n in 3" :key="n" class="skeleton" style="height: 180px" />
  </div>

  <EmptyState
    v-else-if="!data?.items.length"
    icon="◉"
    :title="t('profiles.empty')"
    :message="t('profiles.emptyHint')"
  />

  <div v-else class="profile-grid">
    <article
      v-for="profile in data.items"
      :key="profile.id"
      class="card profile-card"
      :class="{ active: profile.is_active }"
    >
      <div class="row">
        <div class="profile-avatar">{{ profile.display_name.charAt(0).toUpperCase() }}</div>
        <div style="min-width: 0; flex: 1">
          <template v-if="editingId === profile.id">
            <input
              v-model="editingName"
              class="input"
              maxlength="80"
              :aria-label="t('profiles.nameAria')"
              @keyup.enter="saveRename"
              @keyup.escape="editingId = null"
            />
          </template>
          <template v-else>
            <strong style="font-size: 15px">{{ profile.display_name }}</strong>
            <div class="faint mono">{{ profile.id }}</div>
          </template>
        </div>
        <StatusPill v-if="profile.is_active" :label="t('profiles.active')" tone="ok" />
      </div>

      <div class="faint">{{ t('profiles.created', { date: formatDateTime(profile.created_at) }) }}</div>

      <div class="row" style="margin-top: auto">
        <template v-if="editingId === profile.id">
          <button
            class="btn btn-sm btn-primary"
            type="button"
            :disabled="busy === profile.id"
            @click="saveRename"
          >
            {{ t('profiles.save') }}
          </button>
          <button class="btn btn-sm btn-ghost" type="button" @click="editingId = null">
            {{ t('common.cancel') }}
          </button>
        </template>
        <template v-else>
          <button
            v-if="!profile.is_active"
            class="btn btn-sm btn-primary"
            type="button"
            :disabled="busy === profile.id"
            @click="activate(profile.id)"
          >
            {{ t('common.activate') }}
          </button>
          <button
            class="btn btn-sm"
            type="button"
            :disabled="busy === profile.id"
            @click="startRename(profile.id, profile.display_name)"
          >
            {{ t('common.rename') }}
          </button>
          <button
            class="btn btn-sm btn-danger"
            type="button"
            :disabled="busy === profile.id || !!actionPending"
            @click="remove(profile.id, profile.display_name)"
          >
            {{ t('common.delete') }}
          </button>
        </template>
      </div>
    </article>
  </div>

  <div class="notice">
    <span>{{ t('profiles.softDelete') }}</span>
  </div>
</template>
