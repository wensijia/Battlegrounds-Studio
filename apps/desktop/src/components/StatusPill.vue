<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string
    tone?: 'ok' | 'warn' | 'bad' | 'info' | 'neutral'
    pulse?: boolean
    dot?: boolean
  }>(),
  { tone: 'neutral', pulse: false, dot: true },
)
</script>

<template>
  <span class="pill" :class="`pill-${tone}`">
    <span v-if="dot" class="dot" :class="{ 'dot-pulse': pulse }" />
    {{ label }}
  </span>
</template>
