<script setup lang="ts">
import type { Component } from 'vue'

withDefaults(
  defineProps<{
    icon: Component
    value: string | number
    label: string
    delta?: string
    /** 示例标记：无真实后端数据的指标必须显式标注（不得伪装真实统计） */
    demo?: boolean
  }>(),
  { demo: false, delta: '' }
)
</script>

<template>
  <div class="metric-card hssm-card">
    <div class="top">
      <div class="icon-box">
        <el-icon :size="20"><component :is="icon" /></el-icon>
      </div>
      <span v-if="demo" class="demo-tag">示例</span>
    </div>
    <div class="value num">{{ value }}</div>
    <div class="label">{{ label }}</div>
    <div v-if="delta" class="delta">{{ delta }}</div>
  </div>
</template>

<style scoped>
.metric-card {
  flex: 1;
  min-width: 220px;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}

.icon-box {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.demo-tag {
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  font-size: 10px;
  padding: 2px 6px;
  border-radius: var(--hssm-radius-sm);
}

.value {
  font-size: 26px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.label {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.delta {
  font-size: 11px;
  color: var(--hssm-text-muted);
}
</style>
