<script setup lang="ts">
import { Box } from '@element-plus/icons-vue'

withDefaults(
  defineProps<{
    title?: string
    desc?: string
  }>(),
  { title: '暂无数据', desc: '' }
)
</script>

<template>
  <div class="empty-state">
    <div class="icon-circle">
      <el-icon :size="22"><Box /></el-icon>
    </div>
    <div class="title">{{ title }}</div>
    <div v-if="desc" class="desc">{{ desc }}</div>
    <div v-if="$slots.default" class="btn-area">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 24px 20px;
}

.icon-circle {
  width: 48px;
  height: 48px;
  border-radius: 24px;
  background: var(--hssm-state-unassessed-tint);
  color: var(--hssm-state-unassessed);
  display: flex;
  align-items: center;
  justify-content: center;
}

.title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.desc {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  text-align: center;
}

.btn-area {
  margin-top: 4px;
}
</style>
