<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Apple,
  CircleCheck,
  Cpu,
  Document,
  DocumentChecked,
  Files,
  FirstAidKit,
  Food,
  Grid,
  MagicStick,
  Monitor,
  Odometer,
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
  /** 功能在别处入口：点击跳转 path 并提示操作指引（不伪装为独立页面） */
  goHint?: { path: string; message: string }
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

const roleLabel = computed(() =>
  auth.user?.role === 'health_manager' ? '健康管理师' : '医生'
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
      {
        label: '客户信息',
        icon: Files,
        goHint: {
          path: '/customers',
          message: '客户基础档案在「客户列表 / 客户详情」维护；问卷信息模块待业务输入（D03）',
        },
      },
      {
        label: '报告上传',
        icon: Upload,
        goHint: {
          path: '/customers',
          message: '上传入口：进入客户详情 →「上传报告」（需挂到具体分析案例）',
        },
      },
      { label: 'OCR 校验', icon: DocumentChecked, to: '/ocr-review' },
    ],
  },
  {
    title: 'AI 辅助分析',
    items: [
      { label: '系统总览', icon: Monitor, to: '/state-overview' },
      { label: '异常指标', icon: Warning, to: '/abnormal-indicators' },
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
      // G10：两项同页（/report-preview），审核发布锚定发布门禁面板
      { label: '报告预览', icon: Document, to: '/report-preview' },
      {
        label: '审核发布',
        icon: CircleCheck,
        to: '/report-preview',
        query: { view: 'publish' },
      },
    ],
  },
]

function isActive(item: NavItem): boolean {
  if (!item.to) return false
  if (item.to === '/') return route.path === '/'
  const onPage = route.path === item.to || route.path.startsWith(`${item.to}/`)
  // 同页多锚点（结构化干预六项）：仅 query.group 匹配或均无 group 时高亮
  if (onPage && item.to === '/interventions') {
    const group = route.query.group
    if (item.query?.group) return group === item.query.group
    return group === undefined
  }
  // 报告预览/审核发布同页（G10）：query.view 匹配或均无 view 时高亮
  if (onPage && item.to === '/report-preview') {
    const view = route.query.view
    if (item.query?.view) return view === item.query.view
    return view === undefined
  }
  return onPage
}

function handleNav(item: NavItem): void {
  if (item.to) {
    void router.push({ path: item.to, query: item.query })
    return
  }
  if (item.goHint) {
    ElMessage.info(item.goHint.message)
    void router.push(item.goHint.path)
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
      <div v-for="(group, gi) in navGroups" :key="gi" class="nav-group">
        <div v-if="group.title" class="group-title">{{ group.title }}</div>
        <button
          v-for="item in group.items"
          :key="item.label"
          type="button"
          class="nav-item"
          :class="{ active: isActive(item), pending: !item.to && !item.goHint }"
          :title="
            item.to || item.goHint
              ? item.label
              : `待实现（${item.pending ?? '后续关卡'}）`
          "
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
          <span class="role">医生 / 健康管理师 · {{ roleLabel }}</span>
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
