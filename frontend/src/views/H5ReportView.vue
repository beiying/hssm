<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getPublicReport, publicPdfUrl } from '@/api/report'
import ReportSections from '@/components/report/ReportSections.vue'
import type { PublicReportResult } from '@/types/api'

/** P11 客户 H5 报告（G10）：公开签名 token 访问，无登录态、无工作台布局（390 版式） */

const route = useRoute()
const report = ref<PublicReportResult | null>(null)
const loading = ref(true)
const invalid = ref(false)

function load(): void {
  const token = String(route.params.token ?? '')
  getPublicReport(token)
    .then((data) => {
      report.value = data
    })
    .catch(() => {
      invalid.value = true // 404：无效/过期/已轮换链接
    })
    .finally(() => {
      loading.value = false
      document.title = report.value
        ? `${report.value.content.customer.name} · 健康分析报告`
        : '健康分析报告'
    })
}

function downloadPdf(): void {
  const token = String(route.params.token ?? '')
  window.open(publicPdfUrl(token), '_blank')
}

onMounted(load)
</script>

<template>
  <div class="h5-report">
    <div v-if="loading" class="h5-status">报告加载中…</div>

    <div v-else-if="invalid" class="h5-status">
      <p class="invalid-brand">HSSM 健康分析报告</p>
      <p class="invalid-title">链接无效或已失效</p>
      <p class="invalid-desc">
        该链接不存在、已过期（7 天）或已被医生重新生成。请联系您的医生获取新链接。
      </p>
    </div>

    <template v-else-if="report">
      <header class="h5-header">
        <h1>{{ report.content.customer.name }} · 健康分析报告</h1>
        <p class="h5-meta">
          版本 v{{ report.version_no }} · 检测日期 {{ report.content.customer.case_date }}
        </p>
        <!-- 演示标注跟随报告版本 is_demo（段级并集 ∨ 模板演示，D09 前恒 true）；非医学诊断常驻 -->
        <p class="h5-demo">{{ report.is_demo ? '演示报告 · ' : '' }}非医学诊断</p>
      </header>

      <ReportSections :content="report.content" compact />

      <div class="h5-actions">
        <button class="h5-btn" type="button" @click="downloadPdf">下载 PDF 报告</button>
      </div>

      <footer class="h5-footer">
        {{ report.disclaimer }}
      </footer>
    </template>
  </div>
</template>

<style scoped>
.h5-report {
  max-width: 390px;
  margin: 0 auto;
  min-height: 100vh;
  background: var(--hssm-bg-light, #f5f7fa);
  padding: 16px 14px 32px;
  box-sizing: border-box;
}
.h5-status { padding: 48px 16px; text-align: center; color: var(--hssm-text-secondary, #5b6775); }
.invalid-brand { font-size: 12px; color: var(--hssm-primary); margin: 0 0 12px; }
.invalid-title { font-size: 16px; color: var(--hssm-text-primary, #171c24); margin-bottom: 8px; }
.invalid-desc { font-size: 13px; line-height: 1.8; }
.h5-header {
  background: #fff;
  border: 1px solid var(--hssm-border, #e5eaf0);
  border-radius: var(--hssm-radius-card);
  padding: 16px;
  margin-bottom: 12px;
  text-align: center;
}
.h5-header h1 { font-size: 17px; margin: 0 0 6px; }
.h5-meta { font-size: 12px; color: var(--hssm-text-secondary, #758394); margin: 0 0 4px; }
.h5-demo {
  display: inline-block;
  border: 1px solid var(--hssm-primary, #0db5a7);
  color: var(--hssm-primary, #0db5a7);
  border-radius: 999px;
  font-size: 12px;
  padding: 1px 10px;
  margin: 2px 0 0;
}
.h5-report :deep(.r-section) {
  background: #fff;
  border: 1px solid var(--hssm-border, #e5eaf0);
  border-radius: var(--hssm-radius-card);
  padding: 12px;
}
.h5-actions { margin-top: 16px; text-align: center; }
.h5-btn {
  background: var(--hssm-primary);
  color: #fff;
  border: none;
  border-radius: var(--hssm-radius-btn);
  padding: 10px 24px;
  font-size: 14px;
  cursor: pointer;
}
.h5-footer {
  margin-top: 16px;
  color: var(--hssm-text-secondary);
  font-size: 12px;
  line-height: 1.8;
  text-align: center;
}
</style>
