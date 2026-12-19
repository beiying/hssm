<script setup lang="ts">
import { ArrowRight, CircleCheck, CircleClose, Document } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import ReportSections from '@/components/report/ReportSections.vue'
import { useCaseReport } from '@/composables/useCaseReport'
import { workspaceNavForTarget, type WorkspaceNavigate } from '@/components/workspace/workspaceNav'
import type { AnalysisCase, Customer } from '@/types/api'

/** 审核发布面板（G10 拆分页；客户工作区批 2 由页面抽出、批 4 去薄壳页模式）：发布门禁 / 版本历史 /
 *  审核意见与发布 / 客户链接 / 报告内容固定视口。当前客户 / AI分析由客户工作区从 URL 参数解析后给定；
 *  「去预览」与门禁「前往处理」经 navigate 事件交工作区切 Tab（不跳路由）。 */
const props = defineProps<{
  customer: Customer | null
  case: AnalysisCase | null
}>()
const emit = defineEmits<{
  /** 发布 / 客户链接轮换成功后通知调用方（工作区刷新徽标） */
  changed: []
  /** 页内引导：请工作区切到指定 Tab（不跳路由） */
  navigate: [target: WorkspaceNavigate]
}>()

const {
  publishing,
  linking,
  result,
  viewVersionNo,
  reviewNote,
  activeToken,
  latest,
  gate,
  publishable,
  stateGatePassed,
  isDraft,
  isPublished,
  h5FullUrl,
  formatDateTime,
  gateTargetLabel,
  switchVersion,
  handlePublish,
  copyLink,
  handleRegenerateLink,
  downloadPdf,
} = useCaseReport({
  caseId: () => props.case?.id ?? null,
  onChanged: () => emit('changed'),
})

/** 发布门禁「前往处理」：工作区内切 Tab（OCR 校验 / AI 分析对应内层 Tab） */
function goTarget(target: string): void {
  emit('navigate', workspaceNavForTarget(target))
}

function goPreview(): void {
  emit('navigate', { tab: 'preview' })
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
      <!-- ① 发布门禁面板 -->
      <div class="hssm-card gate-card">
        <div class="card-title">发布门禁</div>
        <div class="gate-list">
          <div
            v-for="g in gate"
            :key="g.key"
            class="gate-item"
            :class="{ passed: g.passed }"
            role="button"
            tabindex="0"
            @click="!g.passed && goTarget(g.target)"
            @keydown.enter="!g.passed && goTarget(g.target)"
          >
            <el-icon :color="g.passed ? 'var(--hssm-primary)' : 'var(--hssm-danger)'">
              <CircleCheck v-if="g.passed" />
              <CircleClose v-else />
            </el-icon>
            <span class="gate-message">{{ g.message }}</span>
            <el-button
              v-if="!g.passed"
              class="gate-go"
              size="small"
              type="primary"
              plain
              @click.stop="goTarget(g.target)"
            >
              <el-icon class="btn-icon"><ArrowRight /></el-icon>前往处理
            </el-button>
          </div>
        </div>
        <el-tag :type="publishable ? 'success' : 'warning'" effect="plain">
          {{ publishable ? '门禁通过：可发布' : '门禁未通过' }}
        </el-tag>
      </div>

      <!-- ② 版本历史 -->
      <div v-if="result && result.versions.length" class="hssm-card version-card">
        <div class="card-title">版本历史（已发布不可覆盖）</div>
        <div class="version-list">
          <button
            v-for="v in result.versions"
            :key="v.version_no"
            class="version-chip"
            :class="{
              active: viewVersionNo === v.version_no || (viewVersionNo === null && v.id === latest?.id),
              published: v.status === 'published',
            }"
            type="button"
            @click="switchVersion(v.version_no)"
          >
            <b>v{{ v.version_no }}</b>
            <el-tag size="small" :type="v.status === 'published' ? 'success' : 'info'" effect="plain">
              {{ v.status === 'published' ? '已发布' : '草稿' }}
            </el-tag>
            <span class="version-time">
              {{ v.status === 'published' ? formatDateTime(v.published_at) : formatDateTime(v.generated_at) }}
            </span>
          </button>
          <button
            v-if="viewVersionNo !== null"
            class="version-chip active"
            type="button"
            @click="switchVersion(null)"
          >
            <b>最新</b>
          </button>
        </div>
      </div>

      <!-- ③ 审核与发布操作区（仅对最新版本生效） -->
      <div v-if="!latest" class="hssm-card">
        <EmptyState
          title="尚未生成报告"
          desc="全链路结果就绪后，在「报告预览」Tab 生成报告草稿，再回到本 Tab 审核与发布"
        >
          <el-button type="primary" @click="goPreview">
            <el-icon class="btn-icon"><Document /></el-icon>去报告预览生成草稿
          </el-button>
        </EmptyState>
      </div>
      <div v-else-if="isDraft && viewVersionNo === null" class="hssm-card action-card">
        <div class="card-title">
          审核与发布 · v{{ latest.version_no }}
          <el-tag size="small" type="info">草稿（可重建）</el-tag>
        </div>
        <el-input
          v-model="reviewNote"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
          placeholder="医生审核意见（必填，1~2000 字；随报告快照与审计留痕）"
          class="note-input"
        />
        <div class="action-row">
          <el-button type="primary" :disabled="!publishable" :loading="publishing" @click="handlePublish">
            发布报告
          </el-button>
          <span class="action-hint">
            {{ publishable ? '发布后版本固化不可修改，客户链接与 PDF 同时签发' : '门禁未全部通过，暂不可发布' }}
          </span>
        </div>
      </div>
      <div v-else-if="isPublished && viewVersionNo === null" class="hssm-card action-card">
        <div class="card-title">
          客户交付 · v{{ latest.version_no }}
          <el-tag size="small" type="success">已发布（固化）</el-tag>
        </div>
        <div class="action-row">
          <el-button v-if="activeToken" @click="copyLink">复制客户 H5 链接</el-button>
          <el-button v-if="activeToken" @click="downloadPdf">下载 PDF</el-button>
          <el-button type="primary" :loading="linking" @click="handleRegenerateLink">
            {{ activeToken ? '重新生成链接' : '生成客户链接' }}
          </el-button>
        </div>
        <p v-if="activeToken" class="h5-hint">
          客户 H5 链接（7 天内可重复访问，重新生成后旧链接失效）：
          <code>{{ h5FullUrl }}</code>
        </p>
        <p v-else class="h5-hint">
          客户链接已签发但令牌仅在签发/轮换时展示；点击「重新生成链接」获取可复制链接（旧链接立即失效）。
        </p>
      </div>
      <div v-else class="hssm-card action-card">
        <div class="card-title">历史版本只读</div>
        <p class="h5-hint">正在查看历史版本 v{{ viewVersionNo }}；审核与发布操作仅对最新版本生效。</p>
      </div>

      <!-- ④ 报告内容固定视口（供医生边看边审） -->
      <div v-if="latest" class="hssm-card content-card">
        <div class="card-title">
          正在查看：v{{ latest.version_no }}
          <el-tag size="small" :type="latest.status === 'published' ? 'success' : 'info'">
            {{ latest.status === 'published' ? '已发布（固化）' : '草稿（可重建）' }}
          </el-tag>
        </div>
        <div class="report-scroll">
          <ReportSections :content="latest.content" />
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.demo-banner { margin-bottom: 12px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: var(--hssm-radius-card); padding: 16px; margin-bottom: 12px; }
.card-title { font-size: 15px; font-weight: 600; margin-bottom: 8px; display: flex; align-items: center; gap: 8px; }
.gate-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 8px; margin-bottom: 12px; }
.gate-item { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; font-size: 13px; cursor: default; }
.gate-item:not(.passed) { cursor: pointer; background: var(--hssm-bg-light, #f5f7fa); }
.gate-go { margin-left: auto; }
.btn-icon { margin-right: 6px; }
.version-list { display: flex; gap: 8px; flex-wrap: wrap; }
.version-chip { display: inline-flex; align-items: center; gap: 6px; padding: 6px 10px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; background: #fff; font-size: 13px; cursor: pointer; }
.version-chip.active { border-color: var(--hssm-primary, #0db5a7); background: rgba(13, 181, 167, 0.06); }
.version-time { color: var(--hssm-text-secondary, #758394); font-size: 12px; }
.note-input { width: 100%; }
.action-row { display: flex; align-items: center; gap: 10px; margin-top: 10px; }
.action-hint { font-size: 12px; color: var(--hssm-text-secondary, #758394); }
.h5-hint { font-size: 12px; color: var(--hssm-text-secondary, #758394); margin: 10px 0 0; word-break: break-all; }
.h5-hint code { background: var(--hssm-bg-light, #f5f7fa); padding: 2px 6px; border-radius: 4px; }
/* 报告内容固定高度视口：可滚动查看，医生审核时保持门禁/操作区可见 */
.report-scroll { max-height: 640px; overflow-y: auto; padding-right: 6px; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 8px; background: var(--hssm-bg-light, #f9fbfc); }
.page-footer { margin-top: 16px; color: var(--hssm-text-secondary, #9aa6b2); font-size: 12px; border-top: 1px solid var(--hssm-border, #e5eaf0); padding-top: 8px; line-height: 1.8; }
</style>
