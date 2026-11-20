<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Apple,
  ChatDotRound,
  CircleCheck,
  Cpu,
  Document,
  DocumentChecked,
  Files,
  FirstAidKit,
  Food,
  Grid,
  List,
  MagicStick,
  Monitor,
  Odometer,
  Reading,
  Setting,
  SwitchButton,
  Timer,
  TrendCharts,
  Upload,
  User,
  UserFilled,
  Warning,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'

interface NavItem {
  label: string
  icon: unknown
  to?: string
  /** 同页分组锚点（query.group → 对应分组滚动定位） */
  query?: Record<string, string>
  /** 未实现关卡：点击仅提示，不伪装可用 */
  pending?: string
}

interface NavGroup {
  title?: string
  items: NavItem[]
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// Admin-console「系统管理」分组：仅 admin 角色渲染（最小管理台，D14 登记）
const adminGroup: NavGroup = {
  title: '系统管理',
  items: [
    { label: '管理总览', icon: Setting, to: '/admin' },
    { label: '规则管理', icon: List, to: '/admin/rules' },
    { label: '知识库管理', icon: Reading, to: '/admin/knowledge' },
    { label: 'Prompt 管理', icon: ChatDotRound, to: '/admin/prompts' },
  ],
}

const visibleGroups = computed<NavGroup[]>(() =>
  auth.user?.role === 'admin' ? [...navGroups, adminGroup] : navGroups,
)

const roleLabel = computed(() => {
  if (auth.user?.role === 'admin') return '管理员'
  return auth.user?.role === 'health_manager' ? '健康管理师' : '医生'
})

const roleScope = computed(() =>
  auth.user?.role === 'admin' ? '系统管理' : '医生 / 健康管理师',
)

const initial = computed(() => auth.user?.display_name?.charAt(0) ?? '用')

// 信息架构完整保留（对应 .pen AppSidebar）；G2+ 模块仅展示并标记待实现
const navGroups: NavGroup[] = [
  {
    items: [
      { label: 'Dashboard 工作台', icon: Odometer, to: '/' },
      { label: '客户列表', icon: User, to: '/customers' },
    ],
  },
  {
    title: '客户数据上传',
    items: [
      // 向导流程（2026-10-24）：客户信息=建档向导起点，报告上传=独立上传页（P14/P15）
      { label: '客户信息', icon: Files, to: '/customer-intake' },
      { label: '报告上传', icon: Upload, to: '/report-upload' },
      { label: 'OCR 校验', icon: DocumentChecked, to: '/ocr-review' },
    ],
  },
  {
    title: 'AI 辅助分析',
    items: [
      { label: '异常指标', icon: Warning, to: '/abnormal-indicators' },
      { label: '系统总览', icon: Monitor, to: '/state-overview' },
      { label: '疾病风险', icon: TrendCharts, to: '/risk' },
      { label: 'AI 分析解读', icon: MagicStick, to: '/ai-analysis' },
    ],
  },
  {
    title: '结构化干预',
    items: [
      // G8：六项同页（/interventions），子项带分组锚点
      { label: '干预总览', icon: Grid, to: '/interventions' },
      { label: '临床干预', icon: FirstAidKit, to: '/interventions', query: { group: 'clinical' } },
      { label: '生活方式', icon: Apple, to: '/interventions', query: { group: 'lifestyle' } },
      { label: '营养补充', icon: Food, to: '/interventions', query: { group: 'nutrition' } },
      { label: '物理修复', icon: Cpu, to: '/interventions', query: { group: 'physical_recovery' } },
      { label: '精准抗衰', icon: Timer, to: '/interventions', query: { group: 'precision_antiaging' } },
    ],
  },
  {
    title: '标准化报告生成',
    items: [
      // G10 拆分：报告预览以内容预览为主（草稿生成入口），审核发布承载门禁/审核/发布/链接
      { label: '报告预览', icon: Document, to: '/report-preview' },
      { label: '审核发布', icon: CircleCheck, to: '/report-publish' },
    ],
  },
]

function isActive(item: NavItem): boolean {
  if (!item.to) return false
  if (item.to === '/') return route.path === '/'
  // 管理总览（/admin）有子路由：仅精确匹配才高亮，不随 /admin/* 子页联动
  if (item.to === '/admin') return route.path === '/admin'
  const onPage = route.path === item.to || route.path.startsWith(`${item.to}/`)
  // 同页多锚点（结构化干预六项）：仅 query.group 匹配或均无 group 时高亮
  if (onPage && item.to === '/interventions') {
    const group = route.query.group
    if (item.query?.group) return group === item.query.group
    return group === undefined
  }
  return onPage
}

function handleNav(item: NavItem): void {
  if (item.to) {
    void router.push({ path: item.to, query: item.query })
    return
  }
  ElMessage.info(`「${item.label}」属 ${item.pending ?? '后续'} 关卡，待实现`)
}

function handleUserAction(action: 'profile' | 'logout'): void {
  if (action === 'logout') {
    auth.logout()
    void router.push('/login')
    return
  }
  ElMessage.info('个人中心待实现')
}
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <div class="logo num">H</div>
      <div class="brand-name">
        <span class="n">HSSM</span>
        <span class="s">健康决策操作系统</span>
      </div>
    </div>

    <div class="divider" />

    <nav class="nav">
      <div v-for="(group, gi) in visibleGroups" :key="gi" class="nav-group">
        <div v-if="group.title" class="group-title">{{ group.title }}</div>
        <button
          v-for="item in group.items"
          :key="item.label"
          type="button"
          class="nav-item"
          :class="{ active: isActive(item), pending: !item.to }"
          :title="item.to ? item.label : `待实现（${item.pending ?? '后续关卡'}）`"
          @click="handleNav(item)"
        >
          <el-icon :size="16"><component :is="item.icon" /></el-icon>
          <span class="label">{{ item.label }}</span>
        </button>
      </div>
    </nav>

    <div class="divider" />

    <div class="user-block">
      <div class="user-row">
        <div class="avatar">{{ initial }}</div>
        <div class="user-col">
          <span class="name">{{ auth.user?.display_name ?? '未登录' }}</span>
          <span class="role">{{ roleScope }} · {{ roleLabel }}</span>
        </div>
      </div>
      <div class="user-links">
        <button type="button" class="link" @click="handleUserAction('profile')">
          <el-icon :size="14"><UserFilled /></el-icon>个人中心
        </button>
        <button type="button" class="link" @click="handleUserAction('logout')">
          <el-icon :size="14"><SwitchButton /></el-icon>退出登录
        </button>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.sidebar {
  width: var(--hssm-sidebar-w);
  flex-shrink: 0;
  height: 100vh;
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  background: var(--hssm-surface);
}

.brand {
  height: var(--hssm-header-h);
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 20px;
  flex-shrink: 0;
}

.logo {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: var(--hssm-primary);
  color: #fff;
  font-size: 16px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}

.brand-name {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.brand-name .n {
  font-size: 15px;
  font-weight: 700;
  color: var(--hssm-text-primary);
}

.brand-name .s {
  font-size: 10px;
  color: var(--hssm-text-secondary);
}

.divider {
  height: 1px;
  background: var(--hssm-border);
  flex-shrink: 0;
}

.nav {
  flex: 1;
  overflow-y: auto;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.group-title {
  font-size: 11px;
  font-weight: 500;
  color: var(--hssm-text-muted);
  padding: 10px 0 2px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 36px;
  padding: 9px 12px;
  border: none;
  border-radius: var(--hssm-radius-btn);
  background: transparent;
  color: var(--hssm-text-secondary);
  font-size: 13px;
  font-family: var(--hssm-font-body);
  cursor: pointer;
  text-align: left;
}

.nav-item:hover {
  background: var(--hssm-surface-alt);
}

.nav-item.active {
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
}

.nav-item.pending {
  cursor: not-allowed;
  opacity: 0.7;
}

.nav-item.pending:hover {
  background: transparent;
}

.user-block {
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex-shrink: 0;
}

.user-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.avatar {
  width: 34px;
  height: 34px;
  border-radius: 17px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}

.user-col {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.user-col .name {
  font-size: 13px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.user-col .role {
  font-size: 11px;
  color: var(--hssm-text-secondary);
}

.user-links {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.link {
  display: flex;
  align-items: center;
  gap: 8px;
  border: none;
  background: transparent;
  color: var(--hssm-text-secondary);
  font-size: 12px;
  font-family: var(--hssm-font-body);
  padding: 7px 10px;
  border-radius: var(--hssm-radius-sm);
  cursor: pointer;
  width: fit-content;
}

.link:hover {
  background: var(--hssm-surface-alt);
  color: var(--hssm-text-primary);
}

@media (max-width: 900px) {
  .sidebar {
    display: none;
  }
}
</style>
