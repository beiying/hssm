<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, CircleCheck, CircleClose, Document } from '@element-plus/icons-vue'
import EmptyState from '@/components/EmptyState.vue'
import PageHeader from '@/components/PageHeader.vue'
import ReportSections from '@/components/report/ReportSections.vue'
import { useCaseReport } from '@/composables/useCaseReport'
import type { AnalysisCase, Customer } from '@/types/api'

/** 审核发布面板（G10 拆分页；客户工作区批 2 由页面抽出）：发布门禁 / 版本历史 / 审核意见与发布 / 客户链接 / 报告内容固定视口。
 *  当前客户 / AI分析由调用方给定：薄壳页来自页头案例下拉（header-select 插槽），工作区来自 URL 参数。
 *  page = 薄壳页模式：面板自渲染页头（「去预览」入口），与预览面板同一套页头约定。 */
const props = defineProps<{
  customer: Customer | null
  case: AnalysisCase | null
  page?: boolean
  /** 薄壳页：名下是否有任何AI分析（false → 页面级「暂无AI分析」空态；工作区不走该分支） */
  hasCases?: boolean
}>()
const emit = defineEmits<{
  /** 发布 / 客户链接轮换成功后通知调用方（工作区刷新徽标；薄壳页无监听） */
  changed: []
}>()

const router = useRouter()

const hasCases = computed(() => props.hasCases ?? false)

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
  goTarget,
  switchVersion,
  handlePublish,
  copyLink,
  handleRegenerateLink,
  downloadPdf,
} = useCaseReport({
  pageContextPrefix: props.page ? '标准化报告生成 / 审核发布' : '',
  caseId: () => props.case?.id ?? null,
  customerName: () => props.customer?.name ?? '—',
  onChanged: () => emit('changed'),
})

function goPreview(): void {
  void router.push({
    path: '/report-preview',
    query: props.case !== null ? { caseId: String(props.case.id) } : {},
  })
}

function goCustomers(): void {
  void router.push('/customers')
}
</script>

<template>
  <div class="report-page" :class="{ 'is-page': page }">
    <PageHeader
      v-if="page"
      title="审核发布"
      subtitle="四项发布门禁 · 医生审核意见随快照留痕 · 已发布版本不可覆盖（修改生成新版本）"
    >
      <template #actions>
        <slot name="header-select" />
        <el-button v-if="hasCases" size="large" @click="goPreview">
          <el-icon class="btn-icon"><Document /></el-icon>去预览
        </el-button>
      </template>
    </PageHeader>

    <el-alert type="warning" :closable="false" show-icon class="demo-banner">
      <template #title>{{ result?.template.note ?? '报告结构为演示模板（is_demo）' }}</template>
    </el-alert>

    <template v-if="page && !hasCases">
      <div class="hssm-card">
        <EmptyState title="暂无AI分析" desc="报告按AI分析生成：请先创建客户与AI分析">
          <el-button type="primary" @click="goCustomers">前往客户列表</el-button>
        </EmptyState>
      </div>
    </template>

    <template v-else-if="!stateGatePassed">
      <div class="hssm-card">
        <EmptyState
          title="尚未计算八大系统状态"
          desc="报告章节消费 State / 异常指标 / AI 解读 / 风险 / 干预的已落库结果，请先完成系统总览计算"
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
            <el-icon :color="g.passed ? '#0db5a7' : '#f56c6c'">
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
          desc="全链路结果就绪后，在「报告预览」页生成报告草稿，再回到本页审核与发布"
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

    <footer v-if="page" class="page-footer">
      医学边界：报告为审核后客户发布报告（单一模板）；内容快照固化于发布时点，其后源数据变化不影响已发布版本；
      已发布版本不可覆盖，修改须生成新版本；对外 AI 内容须医生审核；报告结构为演示模板（D09 转正前 is_demo）。
    </footer>
  </div>
</template>

<style scoped>
/* 整页内边距仅薄壳页模式；工作区右列内不再留白 */
.report-page.is-page { padding: 16px 24px 32px; }
.demo-banner { margin-bottom: 12px; }
.hssm-card { background: #fff; border: 1px solid var(--hssm-border, #e5eaf0); border-radius: 14px; padding: 16px; margin-bottom: 12px; }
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
