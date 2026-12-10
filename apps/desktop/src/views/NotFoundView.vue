<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import EmptyState from '../components/EmptyState.vue'

const { t } = useI18n()
const router = useRouter()
</script>

<template>
  <EmptyState icon="?" :title="t('notFound.title')" :message="t('notFound.message')">
    <template #action>
      <button class="btn btn-primary mt-4" type="button" @click="router.push('/')">
        {{ t('notFound.back') }}
      </button>
    </template>
  </EmptyState>
</template>
