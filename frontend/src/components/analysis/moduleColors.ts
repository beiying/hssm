/** 分析页模块标题栏配色映射（通用模块色板 `--hssm-accent-{1..8}-{tint,ink}`，见 tokens.css）。
 *  跨 Tab 固定：同一系统在八大系统 / 专业解读两页同色，白名单风险类在疾病风险页固定。 */

/** 八大系统：肝青 / 血管玫红 / 肠道绿 / 代谢琥珀 / 免疫蓝 / 内分泌紫 / 神经天蓝 / 骨骼肌肉灰蓝 */
export const SYSTEM_ACCENT_STYLE: Record<string, Record<string, string>> = {
  liver: { '--mod-tint': 'var(--hssm-accent-1-tint)', '--mod-ink': 'var(--hssm-accent-1-ink)' },
  vascular: { '--mod-tint': 'var(--hssm-accent-2-tint)', '--mod-ink': 'var(--hssm-accent-2-ink)' },
  gut: { '--mod-tint': 'var(--hssm-accent-3-tint)', '--mod-ink': 'var(--hssm-accent-3-ink)' },
  metabolic: { '--mod-tint': 'var(--hssm-accent-4-tint)', '--mod-ink': 'var(--hssm-accent-4-ink)' },
  immune: { '--mod-tint': 'var(--hssm-accent-5-tint)', '--mod-ink': 'var(--hssm-accent-5-ink)' },
  endocrine: { '--mod-tint': 'var(--hssm-accent-6-tint)', '--mod-ink': 'var(--hssm-accent-6-ink)' },
  nerve: { '--mod-tint': 'var(--hssm-accent-7-tint)', '--mod-ink': 'var(--hssm-accent-7-ink)' },
  musculoskeletal: { '--mod-tint': 'var(--hssm-accent-8-tint)', '--mod-ink': 'var(--hssm-accent-8-ink)' },
}

/** 疾病风险：白名单三类固定映射（DLP 玫红 / HUA 琥珀 / GLU 紫），其余按序取色 */
const RISK_ACCENT: Record<string, number> = { DLP: 2, HUA: 4, GLU: 6 }

export function riskAccentStyle(code: string, index: number): Record<string, string> {
  const n = RISK_ACCENT[code] ?? ((index % 8) + 1)
  return { '--mod-tint': `var(--hssm-accent-${n}-tint)`, '--mod-ink': `var(--hssm-accent-${n}-ink)` }
}
