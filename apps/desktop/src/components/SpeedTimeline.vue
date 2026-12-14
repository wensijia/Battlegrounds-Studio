<script setup lang="ts">
import { computed } from 'vue'
import type { PlaybackSegment } from '../api/types'

const props = defineProps<{
  segments: PlaybackSegment[]
  selected: number | null
}>()

const emit = defineEmits<{ select: [index: number] }>()

const total = computed(() =>
  Math.max(
    1,
    props.segments.reduce(
      (sum, segment) => sum + (segment.output_end_ms - segment.output_start_ms),
      0,
    ),
  ),
)

function percent(segment: PlaybackSegment): number {
  const duration = segment.output_end_ms - segment.output_start_ms
  return Math.max(0.4, (duration / total.value) * 100)
}

function color(type: string): string {
  switch (type) {
    case 'RECRUIT_KEY':
      return 'var(--accent)'
    case 'RECRUIT_NORMAL':
      return '#4a7fb5'
    case 'RECRUIT_THINKING':
      return '#6f5fb5'
    case 'IDLE':
      return '#5b616e'
    case 'FINAL_COMBAT':
      return '#d4643f'
    case 'COMBAT_KEY':
      return '#a44b3a'
    case 'COMBAT_NORMAL':
      return '#8a3f34'
    case 'COMBAT_RESULT':
      return '#6d4a3f'
    default:
      return '#4a5568'
  }
}
</script>

<template>
  <div class="speed-timeline" role="list">
    <button
      v-for="segment in segments"
      :key="segment.index"
      class="speed-cell"
      :class="{ active: selected === segment.index, protected: segment.protected }"
      type="button"
      role="listitem"
      :style="{ width: `${percent(segment)}%`, background: color(segment.segment_type) }"
      :title="`${segment.segment_type} · ${segment.speed}x · ${segment.source_start_ms}–${segment.source_end_ms} ms`"
      :aria-label="`${segment.segment_type} ${segment.speed}x`"
      @click="emit('select', segment.index)"
    >
      <span v-if="percent(segment) > 6">{{ segment.speed }}x</span>
    </button>
  </div>
</template>

<style scoped>
.speed-timeline {
  display: flex;
  width: 100%;
  height: 38px;
  overflow: hidden;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--bg-elevated);
}
.speed-cell {
  position: relative;
  height: 100%;
  min-width: 2px;
  border: 0;
  padding: 0;
  color: #fff;
  font-size: 10px;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
  opacity: 0.82;
  border-right: 1px solid rgba(0, 0, 0, 0.25);
}
.speed-cell:hover {
  opacity: 1;
}
.speed-cell.protected {
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.35);
}
.speed-cell.active {
  outline: 2px solid var(--text);
  outline-offset: -2px;
  opacity: 1;
}
</style>
