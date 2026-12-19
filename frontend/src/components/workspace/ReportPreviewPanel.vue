<script setup lang="ts">
import { computed } from 'vue'
import EmptyState from '@/components/EmptyState.vue'
import ReportSections from '@/components/report/ReportSections.vue'
import { useCaseReport } from '@/composables/useCaseReport'
import { workspaceNavForTarget, type WorkspaceNavigate } from '@/components/workspace/workspaceNav'
import type { AnalysisCase, Customer } from '@/types/api'

/** 报告预览面板（G10 同页拆分；客户工作区批 2 由页面抽出、批 4 去薄壳页模式）：八章节内容预览 +
 *  版本切换 + 草稿生成入口。当前客户 / AI分析由客户工作区从 URL 参数解析后给定；
 *  「去审核发布」与门禁「前往处理」经 navigate 事件交工作区切 Tab（不跳路由）；审核发布 / 客户链接在「审核发布」面板。 */
const props = defineProps<{
  customer: Customer | null
  case: AnalysisCase | null
}>()
const emit = defineEmits<{
  /** 草稿生成成功后通知调用方（工作区刷新徽标） */
  changed: []
  /** 页内引导：请工作区切到指定 Tab（不跳路由） */
  navigate: [target: WorkspaceNavigate]
}>()

const {
  generating,
  result,
  viewVersionNo,
  latest,
  gate,
  stateGatePassed,
  formatDateTime,
  gateTargetLabel,
  switchVersion,
  handleGenerate,
} = useCaseReport({
  caseId: () => props.case?.id ?? null,
  onChanged: () => emit('changed'),
})

/** 发布门禁「前往处理」：工作区内切 Tab（OCR 校验 / AI 分析对应内层 Tab） */
function goTarget(target: string): void {
  emit('navigate', workspaceNavForTarget(target))
}

/** 轻量版本切换：null（最新）映射为最新版本号；选中最新等价回到 null */
const versionSelect = computed<number | null>({
  get: () => viewVersionNo.value ?? latest.value?.version_no ?? null,
  set: (value) => {
    void switchVersion(value !== null && value === latest.value?.version_no ? null : value)
  },
})

function versionLabel(status: string, time: string | null): string {
  return `${status === 'published' ? '已发布' : '草稿'} · ${formatDateTime(time).slice(0, 10)}`
}

function goPublish(): void {
  emit('navigate', { tab: 'publish' })
}
</script>

<template>
  <div class="report-page">
    <el-alert type="warning" :closable="false" show-icon class="demo-banner">
      <template #title>{{ result?.template.note ?? '报告结构为演示模板（is_demo）' }}</template>
    </el-alert>

    <template v-if="!stateGatePassed">
      <div class="hssm-card">
        <EmptyState
          title="尚未完成 AI 分析"
          desc="报告章节使用已落库的系统状态、异常指标、解读、风险与干预结果。请先完成 OCR 校验并运行 AI 分析。"
        >
          <el-button
            v-for="g in gate.filter((i) => !i.passed)"
            :key="g.key"
            @click="goTarget(g.target)"
          >
            前往{{ gateTargetLabel(g.target) }}
          </el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else>
      <!-- 轻量版本切换（完整版本历史在「审核发布」Tab） -->
      <div v-if="result && result.versions.length" class="version-bar">
        <span class="version-bar-label">预览版本</span>
        <el-select v-model="versionSelect" size="small" class="version-select">
          <el-option
            v-for="v in result.versions"
            :key="v.version_no"
            :value="v.version_no"
            :label="`v${v.version_no} · ${versionLabel(v.status, v.status === 'published' ? v.published_at : v.generated_at)}`"
          />
        </el-select>
        <span v-if="viewVersionNo !== null" class="version-bar-hint">
          正在查看历史版本（只读），发布与链接管理请前往「审核发布」
        </span>
        <!-- 「生成 / 重新生成草稿」落在版本行右端 -->
        <el-button
          v-if="stateGatePassed"
          class="version-generate"
          type="primary"
          size="small"
          :loading="generating"
          @click="handleGenerate"
        >
          {{ latest?.status === 'draft' ? '重新生成草稿' : '生成报告草稿' }}
        </el-button>
      </div>

      <!-- 报告内容（预览主体，自然高度） -->
      <div v-if="latest" class="hssm-card content-card">
        <div class="card-title">
          报告内容 · v{{ latest.version_no }}
          <el-tag size="small" :type="latest.status === 'published' ? 'success' : 'info'">
            {{ latest.status === 'published' ? '已发布（固化）' : '草稿（可重建）' }}
          </el-tag>
        </div>
        <ReportSections :content="latest.content" />
      </div>

      <div v-else class="hssm-card">
        <EmptyState
          title="尚未生成报告"
          desc="全链路结果就绪后点击「生成报告草稿」，预览八章节快照；审核与发布在「审核发布」Tab"
        >
          <el-button type="primary" :loading="generating" @click="handleGenerate">
            生成报告草稿
          </el-button>
          <el-button @click="goPublish">去审核发布</el-button>
        </EmptyState>
      </div>
    </template>
  </div>
</template>

<style scoped>
.demo-banner { margin-bottom: 12px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: var(--hssm-radius-card); padding: 16px; margin-bottom: 12px; }
.card-title { font-size: 15px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.version-bar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.version-bar-label { font-size: 13px; color: var(--hssm-text-secondary, #758394); }
.version-select { width: 240px; }
.version-bar-hint { font-size: 12px; color: var(--hssm-text-secondary, #758394); }
.version-generate { margin-left: auto; }
</style>
