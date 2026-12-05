/** AI 分析面板的内层五 Tab（客户工作区批 2 抽取）：键、文案与归一化供面板与薄壳页共用——
 *  薄壳页把它与 `?tab=` 同步；工作区把它与 `?section=` 同步（外层 Tab 与内层不再撞名） */
export const ANALYSIS_TAB_KEYS = ['indicators', 'systems', 'risk', 'interpretation', 'interventions'] as const

export type AnalysisTabKey = (typeof ANALYSIS_TAB_KEYS)[number]

export const ANALYSIS_TAB_LABELS: Record<AnalysisTabKey, string> = {
  indicators: '指标',
  systems: '八大系统',
  risk: '疾病风险',
  interpretation: '专业解读',
  interventions: '结构化干预',
}

export const DEFAULT_ANALYSIS_TAB: AnalysisTabKey = 'systems'

export function normalizeAnalysisTab(value: unknown): AnalysisTabKey {
  return typeof value === 'string' && (ANALYSIS_TAB_KEYS as readonly string[]).includes(value)
    ? (value as AnalysisTabKey)
    : DEFAULT_ANALYSIS_TAB
}
