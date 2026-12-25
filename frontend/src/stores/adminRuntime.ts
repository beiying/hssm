import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { getAiConfig } from '@/api/admin'
import type { AdminAiConfig, EvidenceMode } from '@/types/api'

/** 管理台运行时依据配置：侧栏 / 规则页与总览共用，保存后无需整页刷新。 */
export const useAdminRuntimeStore = defineStore('adminRuntime', () => {
  const config = ref<AdminAiConfig | null>(null)
  const evidenceMode = computed<EvidenceMode>(
    () => config.value?.evidence_mode ?? 'rule_corpus',
  )
  const knowledgeMode = computed(() => evidenceMode.value === 'knowledge_only')

  function apply(next: AdminAiConfig): void {
    config.value = next
  }

  async function refresh(): Promise<void> {
    try {
      apply(await getAiConfig())
    } catch {
      config.value = null
    }
  }

  return { config, evidenceMode, knowledgeMode, apply, refresh }
})
