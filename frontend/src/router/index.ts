import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      component: () => import('@/views/LoginView.vue'),
      meta: { public: true },
    },
    {
      path: '/',
      component: () => import('@/layouts/MainLayout.vue'),
      children: [
        {
          path: '',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '工作台', context: '医生工作台 / 今日概览' },
        },
        {
          path: 'customers',
          component: () => import('@/views/CustomersView.vue'),
          meta: { title: '客户列表', context: '我的工作区' },
        },
        {
          // 客户工作区（customer-workspace 批 3）：原客户详情页演进，路径不变（书签继续有效）
          path: 'customers/:id',
          component: () => import('@/views/CustomerWorkspaceView.vue'),
          meta: { title: '客户工作区', context: '' },
        },
        {
          path: 'ocr-review',
          component: () => import('@/views/OcrReviewListView.vue'),
          meta: { title: 'OCR 校验', context: '客户数据上传 / OCR 校验' },
        },
        {
          path: 'ocr-review/:taskId',
          component: () => import('@/views/OcrReviewDetailView.vue'),
          meta: { title: 'OCR 校验', context: '客户数据上传 / OCR 校验' },
        },
        {
          // 客户工作区（customer-workspace 批 4）：原独立页退役，路径保留为重定向薄壳——旧 ?tab= 映射为内层 Tab，
          // 四个更早的重定向（/state-overview 等）经此链式到达
          path: 'ai-analysis',
          component: () => import('@/components/workspace/LegacyRedirectView.vue'),
          props: { target: 'analysis' },
          meta: { title: 'AI 分析', context: 'AI 辅助分析 / AI 分析' },
        },
        {
          // 旧五页路由退役 → 重定向到新页对应 Tab（保留 caseId 等查询参数）
          path: 'state-overview',
          redirect: (to) => ({ path: '/ai-analysis', query: { ...to.query, tab: 'systems' } }),
        },
        {
          path: 'abnormal-indicators',
          redirect: (to) => ({ path: '/ai-analysis', query: { ...to.query, tab: 'indicators' } }),
        },
        {
          path: 'risk',
          redirect: (to) => ({ path: '/ai-analysis', query: { ...to.query, tab: 'risk' } }),
        },
        {
          path: 'interventions',
          redirect: (to) => ({ path: '/ai-analysis', query: { ...to.query, tab: 'interventions' } }),
        },
        {
          // 客户工作区批 4：带 ?customerId= 的旧链接（老客户新建AI分析）改直达工作区并自动打开「新建AI分析」对话框
          path: 'customer-intake',
          component: () => import('@/views/CustomerIntakeView.vue'),
          beforeEnter: (to) => {
            const id = Number(to.query.customerId)
            return to.query.customerId !== undefined && Number.isInteger(id) && id > 0
              ? { path: `/customers/${id}`, query: { new: '1' }, replace: true }
              : true
          },
          meta: { title: '客户信息', context: '客户数据上传 / 新客户建档' },
        },
        {
          // 客户工作区批 4：退役路径，重定向到工作区「上传报告」Tab
          path: 'report-upload',
          component: () => import('@/components/workspace/LegacyRedirectView.vue'),
          props: { target: 'upload' },
          meta: { title: '报告上传', context: '客户数据上传 / 报告上传' },
        },
        {
          // 客户工作区批 4：退役路径，重定向到工作区「报告预览」Tab
          path: 'report-preview',
          component: () => import('@/components/workspace/LegacyRedirectView.vue'),
          props: { target: 'preview' },
          meta: { title: '报告预览', context: '标准化报告生成 / 报告预览' },
        },
        {
          // 客户工作区批 4：退役路径，重定向到工作区「审核发布」Tab
          path: 'report-publish',
          component: () => import('@/components/workspace/LegacyRedirectView.vue'),
          props: { target: 'publish' },
          meta: { title: '审核发布', context: '标准化报告生成 / 审核发布' },
        },
        {
          // Admin-console（最小管理台，D14 登记）：仅 admin 角色可见可入
          path: 'admin',
          component: () => import('@/views/AdminHomeView.vue'),
          meta: { title: '系统管理', context: '系统管理 / 总览', requiresAdmin: true },
        },
        {
          path: 'admin/rules',
          component: () => import('@/views/AdminRulesView.vue'),
          meta: { title: '规则管理', context: '系统管理 / 规则管理', requiresAdmin: true },
        },
        {
          path: 'admin/knowledge',
          component: () => import('@/views/AdminKnowledgeView.vue'),
          meta: { title: '知识库管理', context: '系统管理 / 知识库管理', requiresAdmin: true },
        },
        {
          path: 'admin/knowledge/import',
          component: () => import('@/views/AdminKnowledgeImportView.vue'),
          meta: { title: '导入知识文档', context: '系统管理 / 知识库管理 / 导入', requiresAdmin: true },
        },
        {
          path: 'admin/prompts',
          component: () => import('@/views/AdminPromptsView.vue'),
          meta: { title: 'Prompt 管理', context: '系统管理 / Prompt 管理', requiresAdmin: true },
        },
      ],
    },
    {
      // P11 客户 H5 报告：公开签名 token，无登录态、脱离医生工作台布局
      path: '/h5/report/:token',
      component: () => import('@/views/H5ReportView.vue'),
      meta: { public: true, title: '健康分析报告' },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.token) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.path === '/login' && auth.token) {
    return { path: '/' }
  }
  // Admin-console 门禁：非 admin 角色访问 /admin/* 重定向工作台（后端另有 403 兜底）
  if (to.meta.requiresAdmin && auth.user?.role !== 'admin') {
    return { path: '/' }
  }
})

router.afterEach((to) => {
  const pageTitle = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = pageTitle ? `${pageTitle} · HSSM` : 'HSSM 医生工作台'
})

export default router
