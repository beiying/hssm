import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { AnalysisCase } from '@/types/api'

const STORAGE_KEY = 'hssm_last_case_id'

/**
 * 跨页案例上下文：任一页面切换案例后，其他页面进入时默认沿用同一案例。
 * localStorage 落盘（刷新后仍保持）；解析时校验案例仍存在于当前列表，
 * 失效（如被删除）则回退列表第一个。显式 query.caseId 跳转优先于上次选择。
 */
export const useCaseContextStore = defineStore('caseContext', () => {
  const lastCaseId = ref<number | null>(null)
  try {
    const stored = Number(localStorage.getItem(STORAGE_KEY))
    if (Number.isFinite(stored) && stored > 0) lastCaseId.value = stored
  } catch {
    // localStorage 不可用（隐私模式等）时仅内存态
  }

  function remember(caseId: number | null): void {
    if (caseId === null) return
    lastCaseId.value = caseId
    try {
      localStorage.setItem(STORAGE_KEY, String(caseId))
    } catch {
      // 同上，忽略写入失败
    }
  }

  /** 进入页面时应选中的案例：显式 query.caseId > 上次选择（仍存在）> 列表第一个 */
  function resolve(cases: AnalysisCase[], fromQuery: number): number | null {
    if (cases.length === 0) return null
    if (Number.isFinite(fromQuery) && cases.some((c) => c.id === fromQuery)) {
      return fromQuery
    }
    if (lastCaseId.value !== null && cases.some((c) => c.id === lastCaseId.value)) {
      return lastCaseId.value
    }
    return cases[0].id
  }

  return { lastCaseId, remember, resolve }
})
