/** 与后端 Pydantic 模型对应的接口类型 */
export type Gender = 'male' | 'female' | 'other'

export interface UserPublic {
  id: number
  username: string
  display_name: string
  role: string
}

export interface LoginResult {
  access_token: string
  token_type: string
  expires_in: number
  user: UserPublic
}

export interface Customer {
  id: number
  name: string
  gender: Gender | null
  birth_date: string | null
  phone: string | null
  notes: string | null
  case_count: number
  created_at: string
  updated_at: string
}

export interface CustomerCreatePayload {
  name: string
  gender?: Gender | null
  birth_date?: string | null
  phone?: string | null
  notes?: string | null
}

export interface AnalysisCase {
  id: number
  customer_id: number
  name: string
  case_date: string
  status: string
  notes: string | null
  created_at: string
  updated_at: string
}

export interface CaseCreatePayload {
  customer_id: number
  name: string
  case_date?: string
  notes?: string | null
}

export interface ListResult<T> {
  items: T[]
  total: number
}

export type OcrStatus =
  | 'pending'
  | 'parsing'
  | 'waiting_review'
  | 'confirmed'
  | 'calculable'
  | 'failed'
  | 'cancelled'

export interface OcrTaskBrief {
  id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  error: string | null
}

export interface ReportFile {
  id: number
  analysis_case_id: number
  original_filename: string
  mime: string
  size: number
  checksum: string
  notes: string | null
  created_at: string
  ocr_task: OcrTaskBrief | null
}

/** OCR 指标行的引擎原始输出快照（不可变，用于修正对照） */
export interface OcrIndicatorOriginal {
  name: string
  value: string | null
  unit: string | null
  reference_raw: string | null
  confidence: number | null
}

/** 数据层标记（非医学结论） */
export type IndicatorFlag = 'normal' | 'low_confidence' | 'unrecognized' | 'abnormal'

export interface OcrIndicator {
  id: number
  ocr_task_id: number
  raw_name: string
  raw_value: string | null
  raw_unit: string | null
  raw_reference_range: string | null
  confidence: number | null
  flag: IndicatorFlag
  needs_review: boolean
  normalized_indicator_id: number | null
  normalized_value: number | null
  normalized_unit: string | null
  ocr_original: OcrIndicatorOriginal
  edited_by: number | null
  edited_at: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  created_at: string
}

export interface IndicatorUpdatePayload {
  raw_name?: string
  raw_value?: string | null
  raw_unit?: string | null
  raw_reference_range?: string | null
  normalized_indicator_id?: number | null
  reviewed?: boolean
}

export interface OcrTaskDetail {
  id: number
  file_id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  result: {
    engine?: string
    is_demo?: boolean
    disclaimer?: string
    /** 非结构化叙述原文留痕（页级）：仅展示对照，不参与计算 */
    text_blocks?: Array<{ page: number; text: string }>
  } & Record<string, unknown> | null
  error: string | null
  started_at: string | null
  finished_at: string | null
  confirmed_by: number | null
  confirmed_at: string | null
  calculated_at: string | null
  created_at: string
  indicators: OcrIndicator[]
}

export interface OcrTaskListItem {
  id: number
  status: OcrStatus
  engine: string
  is_demo: boolean
  /** 是否参与 AI 分析（迁移 0015；仅 calculable 有意义，已校验默认选中） */
  selected_for_analysis: boolean
  error: string | null
  finished_at: string | null
  confirmed_at: string | null
  calculated_at: string | null
  created_at: string
  file: { id: number; original_filename: string; mime: string }
  case: { id: number; name: string }
  customer: { id: number; name: string }
}

export interface IndicatorDictionaryItem {
  id: number
  code: string
  standard_name: string
  aliases: string[]
  category: string
  standard_unit: string
  unit_conversion: { from_unit: string; factor: number }[] | null
  is_demo: boolean
  source: string
  version: string
  created_at: string
}

export interface ContentTokenResult {
  token: string
  url: string
  expires_in: number
}

export const GENDER_LABELS: Record<Gender, string> = {
  male: '男',
  female: '女',
  other: '其他',
}

// ---- G4：八大系统状态 ----

/** 四级一级状态（PRD 8.1）；算法侧为 null 时表示「未评估」 */
export type StateLevel = 'stable' | 'subhealth' | 'risk' | 'imbalance'

/** 八大系统（PRD 2.2；顺序即 P07 展示顺序） */
export type BodySystem =
  | 'liver'
  | 'vascular'
  | 'gut'
  | 'metabolic'
  | 'immune'
  | 'endocrine'
  | 'nerve'
  | 'musculoskeletal'

export const STATE_OVERVIEW_ORDER: BodySystem[] = [
  'liver',
  'vascular',
  'gut',
  'metabolic',
  'immune',
  'endocrine',
  'nerve',
  'musculoskeletal',
]

export const STATE_LEVEL_LABELS: Record<StateLevel, string> = {
  stable: '稳态',
  subhealth: '亚健康',
  risk: '风险',
  imbalance: '失衡',
}

/** 未评估原因（≠稳态）：无可用数据 / 有数据但无命中规则 */
export const UNASSESSED_REASON_LABELS: Record<string, string> = {
  no_input: '无可用数据，未评估',
  no_rule_hit: '有数据但无命中规则，证据不足',
}

/** 引用依据类型（Knowledge-evidence-mode）：文献 / 规则型文档三子类 */
export type CitationKind = 'literature' | 'rule_state' | 'rule_risk' | 'rule_intervention'

export const CITATION_KIND_LABELS: Record<CitationKind, string> = {
  literature: '文献',
  rule_state: '状态规则',
  rule_risk: '风险规则',
  rule_intervention: '干预规则',
}

export interface StateTraceSource {
  task_id: number
  row_id: number
  raw_name: string
  raw_value: string | null
  raw_unit: string | null
}

export interface StateTraceInput {
  code: string
  standard_name: string
  value: number
  unit: string
  source: StateTraceSource
}

/** 命中规则快照（追溯链：命中规则 → 规则版本）；suppressed 条目含 reason */
export interface StateHitRule {
  code: string
  name: string
  version: string
  condition_text: string
  action: StateLevel
  priority: number
  exclusive_group: string | null
  value: number
  unit: string
  reason?: string
}

export interface SystemStateItem {
  system: BodySystem
  system_name: string
  algorithm_state: StateLevel | null
  unassessed_reason: 'no_input' | 'no_rule_hit' | null
  hit_rule_codes: string[]
  inputs: StateTraceInput[]
  matched: StateHitRule[]
  suppressed: StateHitRule[]
  doctor_final_state: StateLevel | null
  doctor_final_reason: string | null
  doctor_final_by: number | null
  doctor_final_at: string | null
  /** 结论来源：ai=三引擎 AI 分析 / rule_engine=规则引擎期 / null=未计算 */
  source: string | null
  /** AI 行引用快照（Knowledge-evidence-mode，含 kind）；规则期 / 无引用为空 */
  citations: StateCitation[]
}

export interface StateExecutionBrief {
  id: number
  rule_set_version: string
  is_demo: boolean
  calculated_by: number
  calculated_at: string
}

export interface CaseStateResult {
  case_id: number
  case_name: string
  calculated: boolean
  is_demo: boolean
  calculable_task_count: number
  latest_execution: StateExecutionBrief | null
  systems: SystemStateItem[]
}

export interface StateCalculateResult {
  execution: StateExecutionBrief
  summary: { assessed: number; unassessed: number; by_state: Record<string, number> }
  systems: SystemStateItem[]
}

export const CASE_STATUS_LABELS: Record<string, string> = {
  created: '已创建',
}

export const OCR_STATUS_LABELS: Record<OcrStatus, string> = {
  pending: '排队中',
  parsing: '解析中',
  waiting_review: '待校验',
  confirmed: '已确认',
  calculable: '可计算',
  failed: '解析失败',
  cancelled: '已取消',
}

export const INDICATOR_FLAG_LABELS: Record<IndicatorFlag, string> = {
  normal: '正常读数',
  low_confidence: '低置信',
  unrecognized: '未映射',
  abnormal: '超出参考范围',
}

// ---------------------------------------------------------------- G6 AI 分析解读

export type AiTaskStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'failed'
  | 'cancelled'
  | 'expired'

export type AiVersionLayer = 'generated' | 'doctor_edited'
export type DoctorReviewStatus = 'pending' | 'adopted' | 'queried'
export type ExplanationDimension = 'clinical' | 'functional' | 'longevity'
export type EvidenceStatus = 'supported' | 'insufficient'
export type DoctorReviewAction = 'adopt' | 'query' | 'edit'

export const AI_DIMENSION_LABELS: Record<ExplanationDimension, string> = {
  clinical: '临床医学',
  functional: '功能医学',
  longevity: '长寿医学',
}

export const AI_TASK_STATUS_LABELS: Record<AiTaskStatus, string> = {
  pending: '排队中',
  running: '分析中',
  succeeded: '已完成',
  failed: '分析失败',
  cancelled: '已取消',
  expired: '已过期',
}

export const DOCTOR_STATUS_LABELS: Record<DoctorReviewStatus, string> = {
  pending: '待医生处理',
  adopted: '医生已采纳',
  queried: '医生存疑',
}

export const EVIDENCE_STATUS_LABELS: Record<EvidenceStatus, string> = {
  supported: '有依据支撑',
  insufficient: '证据不足',
}

/** 结论级引用快照（全字段；chunk 后续替换不影响已生成引用） */
/** 引用快照公共素材（Knowledge-evidence-mode 卡 A）：AI / 状态 / 风险表行引用与干预类别级 JSON 引用同形 */
export interface CitationSnapshot {
  source_id: number
  document_id: number
  chunk_id: number
  title: string
  version: string
  page: number
  section: string
  quote: string
  /** 依据类型：文献 / 状态规则 / 风险规则 / 干预规则（迁移 0014 回填，接口恒返回） */
  kind: CitationKind
  is_demo: boolean
}

export interface AiCitation extends CitationSnapshot {
  id: number
  explanation_id: number
}

/** 一条三维解释 = 一个结论单元，引用绑定到这里 */
export interface AiExplanation {
  id: number
  version_id: number
  system: BodySystem
  system_name: string
  dimension: ExplanationDimension
  content: string
  evidence_status: EvidenceStatus
  is_demo: boolean
  citations: AiCitation[]
}

export interface AiAnalysisVersion {
  id: number
  task_id: number
  layer: AiVersionLayer
  parent_version_id: number | null
  doctor_status: DoctorReviewStatus
  customer_draft: string | null
  edited_by: number | null
  edited_at: string | null
  edit_reason: string | null
  is_demo: boolean
  created_at: string
  explanations: AiExplanation[]
}

export interface AiAnalysisTaskBrief {
  id: number
  case_id: number
  status: AiTaskStatus
  model_version: string
  triggered_by: number
  started_at: string | null
  finished_at: string | null
  error: string | null
  rule_set_version: string | null
  knowledge_version: string | null
  is_demo: boolean
  /** AI 依据模式（Knowledge-evidence-mode）：rule_corpus 默认 / knowledge_only 知识库 */
  evidence_mode: EvidenceMode
  /** AI-triple-engine：任务类型（explanation 旧解释流 / full_analysis 三引擎） */
  analysis_type: string
  /** 三阶段进度：state / decision / knowledge / done（进行中才有值） */
  stage: string | null
  /** 确定性健康评分（仅 full_analysis 成功任务；D15 登记演示公式） */
  score: number | null
  score_formula_version: string | null
  created_at: string
}

export interface CaseAiAnalysis {
  case_id: number
  case_name: string
  analyzed: boolean
  latest_task: AiAnalysisTaskBrief | null
  current_version: AiAnalysisVersion | null
  tasks: AiAnalysisTaskBrief[]
}

/** full_analysis 三阶段进度（编排层 State→Decision→Knowledge 顺序） */
export const AI_STAGE_LABELS: Record<string, string> = {
  state: '系统状态推导',
  decision: '风险与干预决策',
  knowledge: '专业解读生成',
  done: '完成',
}

export const AI_ANALYSIS_TYPE_FULL = 'full_analysis'

/** 健康评分等级带（后端 scoring.py 同口径：≥90 优秀 / 80~89 良好 / 70~79 一般 / <70 需关注） */
export const SCORE_BANDS: { min: number; label: string }[] = [
  { min: 90, label: '优秀' },
  { min: 80, label: '良好' },
  { min: 70, label: '一般' },
  { min: 0, label: '需关注' },
]

export function scoreBandLabel(score: number): string {
  return SCORE_BANDS.find((b) => score >= b.min)?.label ?? '需关注'
}

export interface DoctorReviewPayload {
  action: DoctorReviewAction
  reason: string
  edits?: { explanation_id: number; content: string }[]
  customer_draft?: string
}

// ---------------------------------------------------------------- G7 疾病风险

/** assessed=已评估（带等级）；其余四态为拒答（无等级、不编造） */
export type RiskStatus =
  | 'assessed'
  | 'evidence_insufficient'
  | 'unable_to_determine'
  | 'need_further_examination'
  | 'need_doctor_review'

/** 风险四级（AI-triple-engine：迁移 0012 已将存量 elevated 映射为 high，输入别名在后端归一） */
export type RiskLevel = 'high' | 'moderate' | 'low' | 'no_elevation'

export const RISK_STATUS_LABELS: Record<RiskStatus, string> = {
  assessed: '已评估',
  evidence_insufficient: '证据不足',
  unable_to_determine: '暂无法判断',
  need_further_examination: '需进一步检查',
  need_doctor_review: '需医生复核',
}

export const RISK_LEVEL_LABELS: Record<RiskLevel, string> = {
  high: '升高',
  moderate: '中度升高',
  low: '轻度升高',
  no_elevation: '未升高',
}

/** 风险四级 → 徽标配色（high 红 / moderate 橙 / low 黄 / no_elevation 绿，颜色+文字双通道） */
export const RISK_LEVEL_BADGE_STATES: Record<RiskLevel, 'risk' | 'imbalance' | 'subhealth' | 'stable'> = {
  high: 'risk',
  moderate: 'imbalance',
  low: 'subhealth',
  no_elevation: 'stable',
}

export const RISK_REJECT_REASON_LABELS: Record<string, string> = {
  no_input: '缺少可用标准化指标',
  no_rule: '类别暂无生效规则',
  no_rule_hit: '有数据但无命中规则',
}

/** 白名单风险类别（恒定返回全部生效类别，白名单外永不出现） */
export interface RiskDefinitionItem {
  code: string
  name: string
  system: BodySystem
  system_name: string
  description: string
  version: string
  is_demo: boolean
}

/** 结论级引用快照（全字段；chunk 后续替换不影响已生成引用） */
export interface RiskCitation extends CitationSnapshot {
  id: number
  risk_result_id: number
}

/** 系统结论引用（AI 行 state_citations，含依据类型）；规则期 / 无引用为空 */
export interface StateCitation extends CitationSnapshot {
  id: number
  state_result_id: number
}

/** 命中风险规则快照（追溯链：命中规则 → 规则版本）；suppressed 条目含 reason */
export interface RiskHitRule {
  code: string
  name: string
  version: string
  condition_text: string
  action: string
  priority: number
  exclusive_group: string | null
  value: number
  unit: string
  reason?: string
}

export interface RiskResultItem {
  definition_code: string
  definition_name: string
  system: BodySystem
  system_name: string
  status: RiskStatus
  level: RiskLevel | null
  reject_reason: string | null
  explanation: string | null
  hit_rule_codes: string[]
  inputs: StateTraceInput[]
  matched: RiskHitRule[]
  suppressed: RiskHitRule[]
  citations: RiskCitation[]
  doctor_final_status: RiskStatus | null
  doctor_final_level: RiskLevel | null
  doctor_final_reason: string | null
  doctor_final_by: number | null
  doctor_final_at: string | null
  is_demo: boolean
  /** 结论来源：ai=三引擎 AI 分析 / rule_engine=规则引擎期 / null=未计算 */
  source: string | null
}

export interface RiskExecutionBrief {
  id: number
  rule_set_version: string
  is_demo: boolean
  calculated_by: number
  calculated_at: string
}

export interface CaseRiskResult {
  case_id: number
  case_name: string
  calculated: boolean
  is_demo: boolean
  latest_execution: RiskExecutionBrief | null
  definitions: RiskDefinitionItem[]
  results: RiskResultItem[]
}

export interface RiskCalculateResult {
  execution: RiskExecutionBrief
  summary: {
    assessed: number
    rejected: number
    by_status: Record<string, number>
    by_level: Record<string, number>
  }
  results: RiskResultItem[]
}

export interface RiskDoctorReviewPayload {
  status: RiskStatus
  level?: RiskLevel
  reason: string
}

// ---------------------------------------------------------------- G8 五类干预

/** 恒定五类（PRD 11.1）；物理修复/精准抗衰无批准白名单时恒空态 */
export type InterventionCategoryKey =
  | 'clinical'
  | 'lifestyle'
  | 'nutrition'
  | 'physical_recovery'
  | 'precision_antiaging'

export type InterventionStatus = 'recommended' | 'no_recommendation'

/** 优先级业务命名（优先/建议/可选），不使用 P0/P1/P2 */
export type InterventionPriorityLabel = 'priority' | 'recommended' | 'optional'

/** 医生复核三态 */
export type InterventionDoctorStatus = 'adopted' | 'adjusted' | 'queried'

export type InterventionEmptyReason =
  | 'no_match'
  | 'contraindicated_all'
  | 'conflict_filtered_all'
  | 'whitelist_not_delivered'

export const INTERVENTION_CATEGORY_LABELS: Record<InterventionCategoryKey, string> = {
  clinical: '临床干预',
  lifestyle: '生活方式',
  nutrition: '营养补充',
  physical_recovery: '物理修复',
  precision_antiaging: '精准抗衰',
}

export const INTERVENTION_PRIORITY_LABELS: Record<InterventionPriorityLabel, string> = {
  priority: '优先',
  recommended: '建议',
  optional: '可选',
}

export const INTERVENTION_DOCTOR_STATUS_LABELS: Record<InterventionDoctorStatus, string> = {
  adopted: '采纳',
  adjusted: '调整',
  queried: '存疑',
}

export const INTERVENTION_EMPTY_REASON_LABELS: Record<InterventionEmptyReason, string> = {
  no_match: '无匹配依据（不强行推荐）',
  contraindicated_all: '命中条目均因禁忌被过滤',
  conflict_filtered_all: '命中条目均因冲突被过滤',
  whitelist_not_delivered: '批准白名单未交付',
}

/** 干预条目快照（含确定性理由文案；剂量数字不入文案） */
export interface InterventionItem {
  definition_code: string
  name: string
  category: InterventionCategoryKey
  description: string
  priority_label: InterventionPriorityLabel
  require_review: boolean
  rule_code: string
  rule_name: string
  rule_version: string
  matched_condition: Record<string, unknown>
  matched_condition_text: string
  contraindication: Record<string, unknown> | null
  contraindication_text: string | null
  reason: string
}

/** 禁忌/冲突过滤留痕（追溯链：条目 → 规则 → 被滤原因） */
export interface InterventionFilterRecord {
  definition_code: string
  name: string
  priority_label: InterventionPriorityLabel
  rule_code: string
  rule_version: string
  reason: 'contraindication' | 'conflict'
  contraindication?: Record<string, unknown>
  contraindication_text?: string
  conflict_with?: string
}

export interface InterventionCategoryResult {
  category: InterventionCategoryKey
  category_name: string
  status: InterventionStatus | null
  empty_reason: InterventionEmptyReason | null
  empty_reason_text: string | null
  items: InterventionItem[]
  filtered: InterventionFilterRecord[]
  conflict_suppressed: InterventionFilterRecord[]
  hit_rule_codes: string[]
  doctor_final_status: InterventionDoctorStatus | null
  doctor_final_reason: string | null
  doctor_final_by: number | null
  doctor_final_at: string | null
  is_demo: boolean
  /** 结论来源：ai=三引擎 AI 分析 / rule_engine=规则引擎期 / null=未计算 */
  source: string | null
  /** 类别级引用快照（AI 行 intervention_results.citations，含 kind）；无引用为空 */
  citations: CitationSnapshot[]
}

export interface InterventionExecutionBrief {
  id: number
  rule_set_version: string
  is_demo: boolean
  calculated_by: number
  calculated_at: string
}

/** 复查建议（周期为演示示意，复查规则库待 D07 交付） */
export interface ReviewRecommendationItem {
  code: string
  name: string
  priority_label: InterventionPriorityLabel
  period_demo: string
  related_ref: string
  rule_version: string
  is_demo: boolean
}

export interface CaseInterventionsResult {
  case_id: number
  case_name: string
  calculated: boolean
  is_demo: boolean
  latest_execution: InterventionExecutionBrief | null
  categories: InterventionCategoryResult[]
  review_recommendations: ReviewRecommendationItem[]
  product_services_count: number
  product_mappings: Record<string, unknown>[]
  product_mapping_note: string
}

export interface InterventionCalculateResult {
  execution: InterventionExecutionBrief
  summary: {
    recommended: number
    no_recommendation: number
    item_count: number
    review_count: number
    by_category: Record<string, { status: string; empty_reason: string | null; items: number }>
  }
  categories: InterventionCategoryResult[]
  review_recommendations: ReviewRecommendationItem[]
  product_services_count: number
  product_mappings: Record<string, unknown>[]
  product_mapping_note: string
}

export interface InterventionDoctorReviewPayload {
  status: InterventionDoctorStatus
  reason: string
}

/** 20MB 与后端 MAX_UPLOAD_MB 对齐 */
export const MAX_UPLOAD_MB = 20

// ---------------------------------------------------------------- G9 异常指标标记

/** 系统派生六态：三态 + 数据质量透传 + 无法比较（不猜测） */
export type IndicatorMark =
  | 'normal'
  | 'borderline'
  | 'abnormal'
  | 'low_confidence'
  | 'unrecognized'
  | 'not_comparable'

/** 医生覆盖标注三态（与算法派生分存） */
export type DoctorMark = 'normal' | 'borderline' | 'abnormal'

/** 临界派生规则说明（演示参数全链路可见，非医学结论） */
export interface BorderlineRule {
  ratio: number
  is_demo: boolean
  note: string
}

/** 该指标行参与的系统与命中规则码（只读联动最新 State execution 留痕） */
export interface IndicatorStateUsage {
  system: string
  rule_codes: string[]
}

export interface IndicatorMarkRow {
  id: number
  raw_name: string
  code: string | null
  standard_name: string | null
  raw_value: string | null
  raw_unit: string | null
  normalized_value: number | null
  normalized_unit: string | null
  reference_range: string | null
  confidence: number | null
  flag: string
  derived_mark: IndicatorMark
  doctor_mark: DoctorMark | null
  doctor_note: string | null
  doctor_marked_by: number | null
  doctor_marked_by_name: string | null
  doctor_marked_at: string | null
  source_task_id: number
  source_file_name: string
  state_usage: IndicatorStateUsage[]
}

export interface CaseIndicatorsResult {
  case_id: number
  case_name: string
  borderline_rule: BorderlineRule
  calculable_task_count: number
  pending_review_task_count: number
  state_calculated: boolean
  summary: {
    total: number
    normal: number
    borderline: number
    abnormal: number
    low_confidence: number
    unrecognized: number
    not_comparable: number
    doctor_marked: number
  }
  rows: IndicatorMarkRow[]
}

export interface DoctorMarkPayload {
  mark: DoctorMark
  note?: string
}

// ---------------------------------------------------------------- G10 报告发布

export type ReportStatus = 'draft' | 'published'

export interface ReportGateItem {
  key: string
  passed: boolean
  message: string
  target: string
}

export interface ReportVersionBrief {
  id: number
  version_no: number
  status: ReportStatus
  generated_by: number
  generated_at: string
  published_by: number | null
  published_at: string | null
}

export interface ReportH5Link {
  token: string | null
  url_path: string | null
  expires_at: string
}

export interface ReportCustomerSection {
  name: string
  gender: string | null
  birth_date: string | null
  case_name: string
  case_date: string
  data_sources: { file_name: string; uploaded_at: string | null }[]
}

export interface ReportStateSystem {
  system: string
  system_name: string
  algorithm_state: StateLevel | null
  unassessed_reason: string | null
  doctor_final_state: StateLevel | null
  hit_rule_codes: string[]
  display_state: StateLevel | null
  display_source: 'doctor' | 'algorithm' | null
  /** 系统结论依据（知识模式 AI 行引用）；已发布旧快照无此键 */
  citations?: ReportCitationItem[]
}

export interface ReportStateSummary {
  calculated: boolean
  is_demo: boolean
  systems: ReportStateSystem[]
}

export interface ReportIndicatorRow {
  name: string
  raw_name: string
  value: string | null
  unit: string | null
  normalized_value: number | null
  normalized_unit: string | null
  reference_range: string | null
  derived_mark: string
  doctor_mark: string | null
  display_mark: string
  doctor_note: string | null
}

export interface ReportIndicatorsSection {
  summary: Record<string, number>
  borderline_rule: BorderlineRule
  rows: ReportIndicatorRow[]
}

export interface ReportCitationItem {
  title: string
  version: string
  quote: string
  is_demo: boolean
  /** 依据类型；已发布旧快照无此键 */
  kind?: CitationKind
}

export interface ReportAiExplanation {
  system: string
  system_name: string
  dimension: string
  content: string
  evidence_status: string
  citations: ReportCitationItem[]
}

export interface ReportAiSection {
  analyzed: boolean
  model_version: string | null
  version_id: number | null
  doctor_status: string | null
  customer_draft: string | null
  /** 当前 AI 版本行演示标注；已发布旧快照无此键 */
  is_demo?: boolean
  explanations: ReportAiExplanation[]
}

export interface ReportRiskResultRow {
  code: string
  name: string
  system: string
  system_name: string
  status: string
  level: string | null
  reject_reason: string | null
  explanation: string | null
  hit_rule_codes: string[]
  doctor_final_status: string | null
  doctor_final_level: string | null
  display_status: string
  display_level: string | null
  citations: ReportCitationItem[]
}

export interface ReportRiskSection {
  calculated: boolean
  is_demo: boolean
  results: ReportRiskResultRow[]
}

export interface ReportInterventionItem {
  definition_code: string
  name: string
  priority_label: string
  description: string
  reason: string
  require_review: boolean
}

export interface ReportInterventionCategory {
  category: string
  category_name: string
  status: string | null
  empty_reason: string | null
  empty_reason_text: string | null
  items: ReportInterventionItem[]
  doctor_final_status: string | null
  display_status: string | null
  /** 类别级依据（知识模式 AI 行引用）；已发布旧快照无此键 */
  citations?: ReportCitationItem[]
}

export interface ReportReviewRecommendation {
  code: string
  name: string
  priority_label: string
  period_demo: string
  related_ref: string
  rule_version: string
}

export interface ReportInterventionsSection {
  calculated: boolean
  is_demo: boolean
  categories: ReportInterventionCategory[]
  review_recommendations: ReportReviewRecommendation[]
}

export interface ReportCitation extends ReportCitationItem {
  from: 'ai' | 'risk' | 'state' | 'intervention'
  system?: string
  dimension?: string
  category?: string
}

/** 依据章来源前缀（与后端 templates._FROM_LABELS 同值） */
export const REPORT_CITATION_FROM_LABELS: Record<ReportCitation['from'], string> = {
  ai: 'AI',
  risk: '风险',
  state: '状态',
  intervention: '干预',
}

export interface ReportReviewSection {
  doctor_review_note: string | null
  generated_at: string | null
  published_at: string | null
  version_no: number | null
  disclaimer: string
  is_demo: boolean
}

export interface ReportContent {
  customer: ReportCustomerSection
  state_summary: ReportStateSummary
  indicators: ReportIndicatorsSection
  ai_explanations: ReportAiSection
  risk: ReportRiskSection
  interventions: ReportInterventionsSection
  citations: ReportCitation[]
  review: ReportReviewSection
}

export interface ReportLatest {
  id: number
  version_no: number
  status: ReportStatus
  content: ReportContent
  doctor_review_note: string | null
  generated_at: string
  published_at: string | null
  h5: ReportH5Link | null
  pdf_available: boolean
}

export interface ReportTemplateInfo {
  is_demo: boolean
  note: string
}

export interface CaseReportResult {
  case_id: number
  case_name: string
  generated: boolean
  versions: ReportVersionBrief[]
  latest: ReportLatest | null
  gate: ReportGateItem[]
  publishable: boolean
  template: ReportTemplateInfo
}

export interface PublishReportPayload {
  doctor_review_note: string
}

export interface H5LinkResult {
  token: string
  url_path: string
  expires_at: string
}

export interface PublicReportResult {
  version_no: number
  status: ReportStatus
  generated_at: string
  published_at: string | null
  content: ReportContent
  disclaimer: string
  is_demo: boolean
}

// ---------------- Admin-console 管理台（最小管理台，D14 登记：非 RBAC） ----------------

export type AdminRuleFamily = 'state' | 'risk' | 'intervention'

export interface AdminRuleCondition {
  indicator: string
  operator: string
  threshold: number
}

export interface AdminRuleRow {
  id: number
  code: string
  name: string
  version: string
  status: string
  embed_error: string | null
  is_demo: boolean
  source: string
  created_by: number | null
  created_at: string
  system?: string
  condition?: AdminRuleCondition
  action?: string
  priority?: number
  exclusive_group?: string | null
  definition_id?: number
  contraindication?: Record<string, unknown> | null
  priority_label?: string
  require_review?: boolean
  conflicts?: string[] | null
}

export interface AdminRuleDryRunResult {
  family: AdminRuleFamily
  rule_code: string
  rule_version: string
  rule_status: string
  case_id: number
  matched: boolean
  detail: Record<string, unknown>
}

/** AI 依据模式（Knowledge-evidence-mode 卡 A）：规则语料（默认）/ 知识库 */
export type EvidenceMode = 'rule_corpus' | 'knowledge_only'

export const EVIDENCE_MODE_LABELS: Record<EvidenceMode, string> = {
  rule_corpus: '规则语料',
  knowledge_only: '知识库',
}

/** 规则型文档子类（doc_kind 中非 literature 的三项） */
export type RuleDocKind = Exclude<CitationKind, 'literature'>

export type RuntimeSettingSource = 'env' | 'admin'

export interface AdminAiConfig {
  ai_provider: string
  /** 依据模式 AI_EVIDENCE_MODE（rule_corpus 默认；knowledge_only 时规则表不参与分析） */
  evidence_mode: EvidenceMode
  /** 知识模式每系统文献检索条数 AI_KNOWLEDGE_TOP_K */
  knowledge_top_k: number
  evidence_mode_source: RuntimeSettingSource
  knowledge_top_k_source: RuntimeSettingSource
  knowledge_min_score_source: RuntimeSettingSource
  /** active 规则型文档按子类计数（状态 / 风险 / 干预规则） */
  rule_doc_counts: Record<RuleDocKind, number>
  /** embedding 提供方设置值（local_hash / openai_compatible） */
  embedding_provider: string
  embedding_model: string
  embedding_dimension: number
  embedding_key_configured: boolean
  embedding_key_masked: string | null
  /** 知识检索最低余弦相似度（KNOWLEDGE_MIN_SCORE） */
  knowledge_min_score: number
  /** 向量空间 ≠ 当前 Provider 的文档数；embedding 配置无效（如维度≠向量列）时为 null */
  pending_reembed_count: number | null
  deepseek_model: string
  deepseek_base_url: string
  ai_llm_timeout_seconds: number
  ai_llm_max_retries: number
  deepseek_key_configured: boolean
  deepseek_key_masked: string | null
}

export interface AdminPromptSummary {
  key: string
  active_version: number | null
  is_demo: boolean
  updated_at: string | null
}

export interface AdminPromptVersion {
  id: number
  key: string
  version: number
  status: string
  is_demo: boolean
  content: string
  created_by: number | null
  activated_by: number | null
  activated_at: string | null
  created_at: string
}

export interface AdminPromptDryRunResult {
  model_version: string
  provider_is_demo: boolean
  prompt_key: string
  prompt_version: number
  output: Record<string, unknown>
}

export interface AdminKnowledgeDoc {
  id: number
  title: string
  source_name: string
  version: string
  system: string | null
  /** 文档类型：文献（默认）/ 规则型三子类 */
  doc_kind: CitationKind
  status: string
  is_demo: boolean
  /** 向量所属嵌入空间：local_hash / openai_compatible:<模型名>（Knowledge-embedding 卡 B） */
  embedding_provider: string
  /** 仅 admin 列表返回：向量空间 ≠ 当前 Provider，需全量重嵌入 */
  needs_reembed?: boolean
  chunk_count: number
  created_at: string
}

/** POST /admin/knowledge/re-embed：全量重嵌入结果（单篇失败如实进 failed 清单） */
export interface AdminReembedResult {
  embedding_provider: string
  documents: number
  chunks: number
  failed: { document_id: number; title: string; error: string }[]
}

export interface AdminKnowledgeChunk {
  seq: number
  section: string
  page: number
  content: string
}

export interface AdminKnowledgeDetail extends AdminKnowledgeDoc {
  content: string | null
  chunks: AdminKnowledgeChunk[]
}

export interface AdminKnowledgeImportPayload {
  title: string
  /** 来源名称闭集（非必填）：期刊 / 论文 / 中华医学会 / 卫健委 */
  source_name: string | null
  version: string
  system: string | null
  doc_kind: CitationKind
  text: string
}

/** 分块预览（导入页右栏）：与导入同口径校验与分块，零写入 */
export interface KnowledgeChunkPreviewItem {
  seq: number
  page: number
  section: string
  content: string
}

export interface KnowledgeChunkPreview {
  chars: number
  chunk_count: number
  chunks: KnowledgeChunkPreviewItem[]
}

export interface AdminApprovalResult {
  entity_type: string
  entity_code: string
  entity_version: string
  id: number
  is_demo: boolean
  evidence_ref: string
}

export interface DashboardOcrStatusCounts {
  pending: number
  parsing: number
  waiting_review: number
  confirmed: number
  calculable: number
  failed: number
  cancelled: number
}

export interface DashboardAiStatusCounts {
  pending: number
  running: number
  succeeded: number
  failed: number
  cancelled: number
  expired: number
}

export interface DashboardDailyCount {
  date: string
  count: number
}

export interface DashboardLatestCase {
  id: number
  name: string
  status: string
}

export interface DashboardRecentCustomer {
  id: number
  name: string
  gender: Gender | null
  created_at: string
  latest_case: DashboardLatestCase | null
}

export type DashboardTaskKind = 'ocr_review' | 'ocr_failed' | 'report_review' | 'ai_failed'

export interface DashboardPendingTask {
  kind: DashboardTaskKind
  title: string
  customer_id: number
  customer_name: string
  case_id: number
  case_name: string
  task_id: number | null
  created_at: string
}

export interface DashboardStats {
  customer_total: number
  weekly_new: number
  pending_reports: number
  uploaded_today: number
  ocr_waiting_review: number
  ocr_low_confidence_rows: number
  pending_report_review: number
  published_reports: number
  ocr_total: number
  ocr_status_counts: DashboardOcrStatusCounts
  ocr_daily: DashboardDailyCount[]
  ai_status_counts: DashboardAiStatusCounts
  pending_tasks: DashboardPendingTask[]
  recent_customers: DashboardRecentCustomer[]
}
