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
          path: 'customers/:id',
          component: () => import('@/views/CustomerDetailView.vue'),
          meta: { title: '客户详情', context: '' },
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
          path: 'state-overview',
          component: () => import('@/views/StateOverviewView.vue'),
          meta: { title: '系统总览', context: 'AI 辅助分析 / 系统总览' },
        },
        {
          path: 'abnormal-indicators',
          component: () => import('@/views/AbnormalIndicatorsView.vue'),
          meta: { title: '异常指标', context: 'AI 辅助分析 / 异常指标' },
        },
        {
          path: 'ai-analysis',
          component: () => import('@/views/AiAnalysisView.vue'),
          meta: { title: 'AI 分析解读', context: 'AI 辅助分析 / AI 分析解读' },
        },
        {
          path: 'risk',
          component: () => import('@/views/RiskAnalysisView.vue'),
          meta: { title: '疾病风险', context: 'AI 辅助分析 / 疾病风险' },
        },
        {
          path: 'interventions',
          component: () => import('@/views/InterventionsView.vue'),
          meta: { title: '干预总览', context: '结构化干预 / 五大干预总览' },
        },
        {
          path: 'customer-intake',
          component: () => import('@/views/CustomerIntakeView.vue'),
          meta: { title: '客户信息', context: '客户数据上传 / 新客户建档' },
        },
        {
          path: 'report-upload',
          component: () => import('@/views/ReportUploadView.vue'),
          meta: { title: '报告上传', context: '客户数据上传 / 报告上传' },
        },
        {
          path: 'report-preview',
          component: () => import('@/views/ReportPreviewView.vue'),
          meta: { title: '报告预览', context: '标准化报告生成 / 报告预览' },
        },
        {
          path: 'report-publish',
          component: () => import('@/views/ReportPublishView.vue'),
          meta: { title: '审核发布', context: '标准化报告生成 / 审核发布' },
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
})

export default router
