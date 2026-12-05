<script setup lang="ts">
import OcrReviewPanel from '@/components/workspace/OcrReviewPanel.vue'

/** OCR 校验列表薄壳（客户工作区批 2）：跨客户全局队列——筛选、勾选、删除均在 OcrReviewPanel（自由模式）。
 *  侧栏保留本页作为全局入口；工作区内的「OCR 校验」Tab 用同一面板固定到当前案例（批 3）。 */
// KeepAlive 缓存本页（MainLayout include 按组件名）：筛选状态在从校验详情返回时原样保留，数据由面板在激活时刷新
defineOptions({ name: 'OcrReviewListView' })
</script>

<template>
  <OcrReviewPanel page />
</template>
