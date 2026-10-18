<script setup lang="ts">
import { computed } from 'vue'

export type StateKey =
  | 'stable'
  | 'subhealth'
  | 'risk'
  | 'imbalance'
  | 'unassessed'

const props = withDefaults(
  defineProps<{
    /** 医学状态（颜色 + 文字双表达，勿只用颜色） */
    state: StateKey
    label: string
  }>(),
  { state: 'unassessed' }
)

const palette = computed(
  () =>
    ({
      stable: { color: 'var(--hssm-state-stable)', tint: 'var(--hssm-state-stable-tint)' },
      subhealth: { color: 'var(--hssm-state-subhealth)', tint: 'var(--hssm-state-subhealth-tint)' },
      risk: { color: 'var(--hssm-state-risk)', tint: 'var(--hssm-state-risk-tint)' },
      imbalance: { color: 'var(--hssm-state-imbalance)', tint: 'var(--hssm-state-imbalance-tint)' },
      unassessed: { color: 'var(--hssm-state-unassessed)', tint: 'var(--hssm-state-unassessed-tint)' },
    })[props.state]
)
</script>

<template>
  <span
    class="status-badge"
    :style="{ background: palette.tint, color: palette.color }"
  >
    <span class="dot" :style="{ background: palette.color }" />
    {{ label }}
  </span>
</template>

<style scoped>
.status-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
  white-space: nowrap;
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}
</style>
