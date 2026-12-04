<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

/** 两行截断文本：仅当确实被截断时通知父组件显示「展开全文」（未截断不显示，避免无意义入口）。
 *  测量时机：挂载、文本 / 展开态变化、容器宽度变化（ResizeObserver）。 */
const props = defineProps<{ text: string; expanded: boolean }>()
const emit = defineEmits<{ (e: 'clampable', value: boolean): void }>()

const el = ref<HTMLElement | null>(null)
let observer: ResizeObserver | null = null

function measure(): void {
  const node = el.value
  if (!node || props.expanded) return // 展开态无截断，保留上次结论
  emit('clampable', node.scrollHeight > node.clientHeight + 1)
}

onMounted(() => {
  measure()
  observer = new ResizeObserver(measure)
  if (el.value) observer.observe(el.value)
})
watch(
  () => [props.text, props.expanded],
  async () => {
    await nextTick()
    measure()
  },
)
onUnmounted(() => observer?.disconnect())
</script>

<template>
  <p ref="el" class="item-reason" :class="{ expanded }">{{ text }}</p>
</template>

<style scoped>
.item-reason {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--hssm-text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.item-reason.expanded {
  display: block;
  -webkit-line-clamp: unset;
  overflow: visible;
}
</style>
