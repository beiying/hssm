<script setup lang="ts">
defineProps<{
  title: string
  subtitle?: string
}>()
</script>

<template>
  <div class="page-header">
    <div class="text">
      <h1 class="title">{{ title }}</h1>
      <p v-if="subtitle" class="subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.actions" class="actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  min-height: 47px;
}

.title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.subtitle {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
</style>
