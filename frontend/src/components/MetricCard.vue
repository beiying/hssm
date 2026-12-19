<script setup lang="ts">
import type { Component } from 'vue'

withDefaults(
  defineProps<{
    icon: Component
    value: string | number
    label: string
    delta?: string
  }>(),
  { delta: '' }
)
</script>

<template>
  <div class="metric-card hssm-card">
    <div class="top">
      <div class="icon-box">
        <el-icon :size="18"><component :is="icon" /></el-icon>
      </div>
    </div>
    <div class="value num">{{ value }}</div>
    <div class="label">{{ label }}</div>
    <div v-if="delta" class="delta">{{ delta }}</div>
  </div>
</template>

<style scoped>
.metric-card {
  flex: 1;
  min-width: 180px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}

.icon-box {
  width: 32px;
  height: 32px;
  border-radius: var(--hssm-radius-btn);
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.value {
  font-size: 24px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.label {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.delta {
  font-size: 12px;
  color: var(--hssm-text-muted);
}
</style>
