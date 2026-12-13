<script setup lang="ts">
defineProps<{
  /** 与顶部 AppHeader 路由标题重复时可省略，只留副标题 / 操作区 */
  title?: string
  subtitle?: string
}>()
</script>

<template>
  <div class="page-header">
    <div class="text">
      <h1 v-if="title" class="title">{{ title }}</h1>
      <p v-if="subtitle" class="subtitle" :class="{ 'subtitle-only': !title }">{{ subtitle }}</p>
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

.subtitle-only {
  margin: 0;
}

.actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
</style>
