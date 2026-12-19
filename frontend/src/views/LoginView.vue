<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { AxiosError } from 'axios'
import { CircleCheck, Document, DocumentChecked } from '@element-plus/icons-vue'
import { useAuthStore } from '@/stores/auth'
import type { ApiErrorBody } from '@/api/http'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const formRef = ref<FormInstance>()
const passwordRef = ref<{ focus: () => void }>()
const loading = ref(false)
const form = ref({ username: '', password: '' })

const rules: FormRules = {
  username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

const features = [
  {
    icon: DocumentChecked,
    text: '结构化结论由规则引擎产生，输入 → 规则 → 状态全程可追溯',
  },
  { icon: Document, text: '结论级医学引用；无合格依据时明确输出「证据不足」' },
  { icon: CircleCheck, text: '医生审核后发布，已发布版本不可覆盖，修改生成新版本' },
]

async function handleLogin(): Promise<void> {
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return
  loading.value = true
  try {
    await auth.login(form.value.username, form.value.password)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.push(redirect)
  } catch (err) {
    if (err instanceof AxiosError && err.response?.status === 401) {
      const body = err.response.data as ApiErrorBody | undefined
      ElMessage.error(body?.message ?? '用户名或密码错误')
      form.value.password = ''
      passwordRef.value?.focus()
    } else {
      ElMessage.error('登录失败，请稍后重试')
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <section class="brand-panel">
      <div class="logo-row">
        <div class="logo num">H</div>
        <div class="name">
          <span class="n">HSSM 医生工作台</span>
          <span class="s">健康决策操作系统 V1.0</span>
        </div>
      </div>
      <h1 class="headline">让每一份健康数据，<br />都成为可执行的决策</h1>
      <p class="desc">
        面向医生与健康管理师的 AI
        健康决策辅助平台：报告结构化 → 八大系统状态 → 三维医学解释 → 五大干预 →
        医生审核发布标准化报告。
      </p>
      <ul class="features">
        <li v-for="f in features" :key="f.text">
          <span class="icon-box"><el-icon :size="16"><component :is="f.icon" /></el-icon></span>
          <span class="text">{{ f.text }}</span>
        </li>
      </ul>
    </section>

    <section class="form-area">
      <div class="login-card">
        <div class="card-title">登录</div>
        <div class="card-sub">使用工作台账号登录（V1 不提供注册）</div>

        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          hide-required-asterisk
          @keyup.enter="handleLogin"
        >
          <div class="field">
            <span class="label">用户名</span>
            <el-input
              v-model="form.username"
              size="large"
              placeholder="请输入用户名"
              autocomplete="username"
            />
          </div>

          <div class="field">
            <div class="label-row">
              <span class="label">密码</span>
              <span class="forgot">请联系管理员重置</span>
            </div>
            <el-input
              ref="passwordRef"
              v-model="form.password"
              size="large"
              type="password"
              show-password
              placeholder="请输入密码"
              autocomplete="current-password"
            />
          </div>

          <el-button
            type="primary"
            size="large"
            class="login-button"
            :loading="loading"
            @click="handleLogin"
          >
            {{ loading ? '登录中…' : '登 录' }}
          </el-button>
        </el-form>

        <div class="foot">
          账号由管理员创建 · 仅支持账号密码登录 · 登录与敏感操作记录审计日志
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.login-page {
  height: 100%;
  display: flex;
  background: var(--hssm-bg);
}

.brand-panel {
  width: 620px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 28px;
  padding: 0 64px;
  background: var(--hssm-primary-tint);
}

/* 原型内容在 900 高度内近似垂直居中（LogoRow y=280） */
.brand-panel > :first-child {
  margin-top: min(31vh, 280px);
}

.logo-row {
  display: flex;
  align-items: center;
  gap: 12px;
}

.logo {
  width: 44px;
  height: 44px;
  border-radius: 8px;
  background: var(--hssm-primary);
  color: #fff;
  font-size: 20px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
}

.name {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.name .n {
  font-size: 20px;
  color: var(--hssm-text-primary);
}

.name .s {
  font-size: 12px;
  color: var(--hssm-text-secondary);
}

.headline {
  margin: 0;
  max-width: 100%;
  font-size: 28px;
  line-height: 1.36;
  color: var(--hssm-text-primary);
}

.desc {
  margin: 0;
  max-width: 440px;
  font-size: 14px;
  line-height: 1.8;
  color: var(--hssm-text-secondary);
}

.features {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
  max-width: 440px;
}

.features li {
  display: flex;
  align-items: center;
  gap: 10px;
}

.icon-box {
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 8px;
  background: var(--hssm-surface);
  border: 1px solid var(--hssm-border);
  color: var(--hssm-primary);
  display: flex;
  align-items: center;
  justify-content: center;
}

.features .text {
  font-size: 13px;
  color: var(--hssm-text-primary);
}

.form-area {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.login-card {
  width: 400px;
  background: var(--hssm-surface);
  border: 1px solid var(--hssm-border);
  border-radius: var(--hssm-radius-card);
  padding: 32px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.card-title {
  font-size: 20px;
  color: var(--hssm-text-primary);
}

.card-sub {
  font-size: 12px;
  color: var(--hssm-text-secondary);
  margin-top: -12px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 18px;
}

.label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.label {
  font-size: 13px;
  color: var(--hssm-text-primary);
}

.forgot {
  font-size: 12px;
  color: var(--hssm-text-muted);
}

.login-button {
  width: 100%;
  height: 44px;
  font-size: 14px;
  letter-spacing: 0;
}

.foot {
  font-size: 12px;
  color: var(--hssm-text-muted);
  text-align: center;
}

@media (max-width: 900px) {
  .brand-panel {
    display: none;
  }
}
</style>
