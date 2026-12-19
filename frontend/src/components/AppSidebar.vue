<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ChatDotRound,
  DocumentChecked,
  Files,
  List,
  Odometer,
  Reading,
  Setting,
  SwitchButton,
  User,
  UserFilled,
} from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { getAiConfig } from '@/api/admin'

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

// 依据模式（Knowledge-evidence-mode 卡 A）：knowledge_only 下隐藏「规则管理」入口
// （规则表已关闸、不参与分析；直接访问 /admin/rules 仍可见页面横幅）。
// 读取失败按 rule_corpus 显示——不因配置页故障而隐藏功能。
const knowledgeMode = ref(false)

async function loadEvidenceMode(): Promise<void> {
  try {
    const config = await getAiConfig()
    knowledgeMode.value = config.evidence_mode === 'knowledge_only'
  } catch {
    knowledgeMode.value = false
  }
}

watch(
  () => auth.user?.role,
  (role) => {
    if (role === 'admin') void loadEvidenceMode()
  },
  { immediate: true },
)

// Admin-console「系统管理」分组：仅 admin 角色渲染（最小管理台，D14 登记）
const adminGroup = computed<NavGroup>(() => ({
  title: '系统管理',
  items: [
    { label: '管理总览', icon: Setting, to: '/admin' },
    { label: '规则管理', icon: List, to: '/admin/rules' },
    { label: '知识库管理', icon: Reading, to: '/admin/knowledge' },
    { label: 'Prompt 管理', icon: ChatDotRound, to: '/admin/prompts' },
  ].filter((item) => !knowledgeMode.value || item.to !== '/admin/rules'),
}))

const visibleGroups = computed<NavGroup[]>(() =>
  auth.user?.role === 'admin' ? [...navGroups, adminGroup.value] : navGroups,
)

const roleLabel = computed(() => {
  if (auth.user?.role === 'admin') return '管理员'
  return auth.user?.role === 'health_manager' ? '健康管理师' : '医生'
})

const roleScope = computed(() =>
  auth.user?.role === 'admin' ? '系统管理' : '医生 / 健康管理师',
)

const initial = computed(() => auth.user?.display_name?.charAt(0) ?? '用')

// 信息架构（customer-workspace，用户 2026-12-05 拍板）：「客户」主轴——工作台 / 客户列表 / 客户信息 / OCR 校验；
// 报告上传 / AI 分析 / 报告预览 / 审核发布并入客户工作区（/customers/:id，侧栏高亮「客户列表」）。
// 有意偏离 .pen 原型 AppSidebar 的功能模块分组（登记见设计稿第九节）；四项同组、不设分组标题（设计稿 P17 侧栏）。
const navGroups: NavGroup[] = [
  {
    items: [
      { label: '工作台', icon: Odometer, to: '/' },
      { label: '客户列表', icon: User, to: '/customers' },
      // 客户信息 = 建档向导起点（新客户）；OCR 校验 = 跨客户全局队列（工作区内另有固定到当前案例的「OCR 校验」Tab）
      { label: '客户信息', icon: Files, to: '/customer-intake' },
      { label: 'OCR 校验', icon: DocumentChecked, to: '/ocr-review' },
    ],
  },
]

function isActive(item: NavItem): boolean {
  if (!item.to) return false
  if (item.to === '/') return route.path === '/'
  // 管理总览（/admin）有子路由：仅精确匹配才高亮，不随 /admin/* 子页联动
  if (item.to === '/admin') return route.path === '/admin'
  return route.path === item.to || route.path.startsWith(`${item.to}/`)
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
  border-right: 1px solid var(--hssm-border);
}

.brand {
  height: var(--hssm-header-h);
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 16px;
  flex-shrink: 0;
}

.logo {
  width: 32px;
  height: 32px;
  border-radius: 8px;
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
  font-size: 12px;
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
  font-size: 12px;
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
  font-size: 12px;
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
