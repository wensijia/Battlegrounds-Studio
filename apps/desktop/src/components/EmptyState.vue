<script setup lang="ts">
withDefaults(
  defineProps<{
    icon?: string
    title: string
    message?: string
  }>(),
  { icon: '◇', message: '' },
)
</script>

<template>
  <div class="empty">
    <div class="empty-icon">{{ icon }}</div>
    <strong>{{ title }}</strong>
    <span v-if="message" class="muted">{{ message }}</span>
    <slot name="action" />
  </div>
</template>
