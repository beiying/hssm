<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowDown, Bell, Search, SwitchButton, UserFilled } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import { usePageContext } from '@/composables/usePageContext'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { pageContext } = usePageContext()

const keyword = ref('')

const roleLabel = computed(() => {
  if (auth.user?.role === 'admin') return '管理员'
  return auth.user?.role === 'health_manager' ? '健康管理师' : '医生'
})
const initial = computed(() => auth.user?.display_name?.charAt(0) ?? '用')

// 路由默认标题 → 页面可通过 usePageContext 覆盖
watch(
  () => route.path,
  () => {
    pageContext.title = typeof route.meta.title === 'string' ? route.meta.title : ''
    pageContext.context =
      typeof route.meta.context === 'string' ? route.meta.context : ''
  },
  { immediate: true }
)

function handleSearch(): void {
  const q = keyword.value.trim()
  void router.push({ path: '/customers', query: q ? { search: q } : {} })
  keyword.value = ''
}

function notifyPending(): void {
  ElMessage.info('通知中心待实现')
}

function handleUserCommand(cmd: string): void {
  if (cmd === 'logout') {
    auth.logout()
    void router.push('/login')
    return
  }
  ElMessage.info('个人中心待实现')
}
</script>

<template>
  <header class="app-header">
    <div class="left">
      <span class="page-title">{{ pageContext.title }}</span>
      <span v-if="pageContext.context" class="context-chip">
        {{ pageContext.context }}
      </span>
    </div>

    <div class="right">
      <el-input
        v-if="route.path !== '/customers'"
        v-model="keyword"
        class="search"
        placeholder="搜索客户"
        :prefix-icon="Search"
        @keyup.enter="handleSearch"
      />
      <button type="button" class="icon-btn" title="通知中心待实现" @click="notifyPending">
        <el-icon :size="18"><Bell /></el-icon>
      </button>
      <div class="v-div" />
      <el-dropdown @command="handleUserCommand">
        <button type="button" class="user-btn">
          <div class="avatar">{{ initial }}</div>
          <div class="user-col">
            <span class="name">{{ auth.user?.display_name ?? '未登录' }}</span>
            <span class="role">{{ roleLabel }}</span>
          </div>
          <el-icon :size="14" color="var(--hssm-text-muted)"><ArrowDown /></el-icon>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item :icon="UserFilled">个人中心（待实现）</el-dropdown-item>
            <el-dropdown-item :icon="SwitchButton" divided command="logout">
              退出登录
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<style scoped>
.app-header {
  height: var(--hssm-header-h);
  flex-shrink: 0;
  background: var(--hssm-surface);
  border-bottom: 1px solid var(--hssm-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 20px;
}

.left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.page-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--hssm-text-primary);
  white-space: nowrap;
}

.context-chip {
  background: var(--hssm-surface-alt);
  border-radius: var(--hssm-radius-sm);
  padding: 4px 10px;
  font-size: 12px;
  color: var(--hssm-text-secondary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 420px;
}

.right {
  display: flex;
  align-items: center;
  gap: 14px;
}

.search {
  width: 200px;
}

.icon-btn {
  width: 32px;
  height: 32px;
  border: none;
  background: transparent;
  color: var(--hssm-text-secondary);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}

.v-div {
  width: 1px;
  height: 24px;
  background: var(--hssm-border);
}

.user-btn {
  display: flex;
  align-items: center;
  gap: 6px;
  border: none;
  background: transparent;
  cursor: pointer;
  padding: 0;
}

.avatar {
  width: 32px;
  height: 32px;
  border-radius: 16px;
  background: var(--hssm-primary-tint);
  color: var(--hssm-primary);
  font-size: 12px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}

.user-col {
  display: flex;
  flex-direction: column;
  gap: 1px;
  text-align: left;
}

.user-col .name {
  font-size: 12px;
  font-weight: 600;
  color: var(--hssm-text-primary);
}

.user-col .role {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

@media (max-width: 900px) {
  .search {
    width: 140px;
  }
}
</style>
