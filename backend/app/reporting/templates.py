"""报告 HTML 模板（PRD 13.2 章节基线，演示结构 is_demo）。

纯函数：输入八章节快照 dict，输出完整 HTML 文档（PDF 渲染用；客户 H5
页面按同一章节结构渲染）。静态文案不出现禁词（概率/确诊/治愈/疗效保证/
一定/必然），测试锁定。
"""
import html as _html
from typing import Any

_STYLE = """
body { font-family: 'PingFang SC', 'Hiragino Sans GB', 'Noto Sans SC', sans-serif;
       color: #171C24; font-size: 12px; margin: 32px 36px; }
h1 { font-size: 20px; text-align: center; margin-bottom: 2px; }
.sub { text-align: center; color: #758394; font-size: 11px; margin-bottom: 18px; }
h2 { font-size: 14px; border-left: 4px solid #0DB5A7; padding-left: 8px;
     margin: 18px 0 8px; }
table { width: 100%; border-collapse: collapse; margin-bottom: 6px; }
th, td { border: 1px solid #E5EAF0; padding: 4px 6px; text-align: left; }
th { background: #F5F7FA; font-weight: 600; }
.tag { display: inline-block; border: 1px solid #E5EAF0; border-radius: 4px;
       padding: 0 4px; font-size: 10px; color: #758394; }
.quote { border-left: 3px solid #0DB5A7; background: #F5F7FA; padding: 4px 8px;
         margin: 4px 0; color: #47505C; }
.note { color: #758394; font-size: 11px; margin: 4px 0; }
.disclaimer { border: 1px dashed #E5EAF0; border-radius: 6px; padding: 8px;
              margin-top: 16px; color: #758394; font-size: 11px; }
.footer { margin-top: 14px; color: #9AA6B2; font-size: 10px;
          border-top: 1px solid #E5EAF0; padding-top: 6px; }
.muted { color: #758394; }
"""

_STATE_LABELS = {
    "stable": "稳态",
    "subhealth": "亚健康",
    "risk": "风险",
    "imbalance": "失衡",
    "not_calculated": "未评估",
    "no_input": "未评估",
    "no_active_rules": "未评估",
}
_MARK_LABELS = {
    "normal": "正常",
    "borderline": "临界",
    "abnormal": "异常",
    "low_confidence": "低置信",
    "unrecognized": "未映射",
    "not_comparable": "无法比较",
}
_DIMENSION_LABELS = {"clinical": "临床解释", "functional": "功能医学解释", "longevity": "长寿医学解释"}
# 引用来源前缀（医学依据章）与依据类型标签（Knowledge-evidence-mode）
_FROM_LABELS = {"ai": "AI", "risk": "风险", "state": "状态", "intervention": "干预"}
_KIND_LABELS = {
    "rule_state": "状态规则",
    "rule_risk": "风险规则",
    "rule_intervention": "干预规则",
    "literature": "文献",
}


def _e(value: Any) -> str:
    return _html.escape("" if value is None else str(value))


def _state_label(value: str | None) -> str:
    if value is None:
        return "未评估"
    return _STATE_LABELS.get(value, value)


def _mark_label(value: str | None) -> str:
    if value is None:
        return "—"
    return _MARK_LABELS.get(value, value)


def _kind_label(value: str | None) -> str:
    """依据类型标签；旧快照引用无 kind → 空串（不渲染类型）。"""
    return _KIND_LABELS.get(value, value) if value else ""


def _cites_inline(citations: list) -> str:
    """段落内依据行素材：「[类型] 标题（版本）」以分号相连。"""
    parts = []
    for c in citations:
        tag = _kind_label(c.get("kind"))
        prefix = f"<span class=\"tag\">{_e(tag)}</span> " if tag else ""
        parts.append(f"{prefix}{_e(c['title'])}（{_e(c['version'])}）")
    return "；".join(parts)


def _customer_section(c: dict) -> str:
    rows = "".join(
        f"<tr><td>{_e(s['file_name'])}</td></tr>" for s in c["data_sources"]
    )
    return f"""
<h2>一、客户基本信息与数据来源</h2>
<table>
  <tr><th>客户</th><td>{_e(c['name'])}</td><th>性别</th><td>{_e(c['gender'] or '—')}</td></tr>
  <tr><th>AI分析</th><td>{_e(c['case_name'])}</td><th>检测日期</th><td>{_e(c['case_date'])}</td></tr>
</table>
<p class="note">数据来源：</p>
<table>{rows}</table>
"""


def _state_section(s: dict) -> str:
    rows = "".join(
        f"<tr><td>{_e(r['system_name'])}</td>"
        f"<td>{_e(_state_label(r['algorithm_state']))}</td>"
        f"<td>{_e(_state_label(r['doctor_final_state']) if r['doctor_final_state'] else '—')}</td>"
        f"<td>{_e(_state_label(r['display_state']))}"
        f" <span class=\"tag\">{_e('医生' if r['display_source'] == 'doctor' else '算法' if r['display_source'] else '未评估')}</span></td></tr>"
        for r in s["systems"]
    )
    # 系统结论依据（知识模式 AI 行引用；rule 模式 / 旧快照无引用不出行）
    cites = "".join(
        f"<p class=\"note\"><b>{_e(r['system_name'])}</b> 依据：{_cites_inline(r['citations'])}</p>"
        for r in s["systems"]
        if r.get("citations")
    )
    return f"""
<h2>二、健康状态摘要（八大系统）</h2>
<table>
  <tr><th>系统</th><th>算法结论</th><th>医生结论</th><th>报告展示</th></tr>
  {rows}
</table>
<p class="note">展示结论优先取医生复核，未复核时展示算法结论（发布医生整体签发）。</p>
{cites}
"""


def _indicator_section(s: dict) -> str:
    rows = "".join(
        f"<tr><td>{_e(r['name'])}</td><td>{_e(r['value'])} {_e(r['unit'] or '')}</td>"
        f"<td>{_e(r['reference_range'] or '—')}</td>"
        f"<td>{_e(_mark_label(r['display_mark']))}"
        f" <span class=\"tag\">{_e('医生' if r['doctor_mark'] else '系统')}</span></td></tr>"
        for r in s["rows"]
    )
    return f"""
<h2>三、异常指标</h2>
<table>
  <tr><th>指标</th><th>数值</th><th>参考范围</th><th>标记</th></tr>
  {rows}
</table>
<p class="note">三态标记为数据层几何比较（非医学结论）；{_e(s['borderline_rule']['note'])}</p>
"""


def _ai_section(s: dict) -> str:
    if not s["analyzed"]:
        return "<h2>四、AI 辅助解释</h2><p class=\"muted\">尚未进行 AI 分析。</p>"
    blocks = []
    for exp in s["explanations"]:
        cites = "".join(
            f"<div class=\"quote\">{_e(c['title'])}（{_e(c['version'])}）：{_e(c['quote'])}</div>"
            for c in exp["citations"]
        )
        blocks.append(
            f"<p><b>{_e(exp['system_name'])} · {_e(_DIMENSION_LABELS.get(exp['dimension'], exp['dimension']))}</b>"
            f"（{_e('有依据' if exp['evidence_status'] == 'supported' else '证据不足')}）</p>"
            f"<p>{_e(exp['content'])}</p>{cites}"
        )
    draft = (
        f"<p class=\"note\">医生端话术草稿（已随版本留痕）。</p>"
        if s["customer_draft"]
        else ""
    )
    return (
        "<h2>四、AI 辅助解释</h2>"
        + "".join(blocks)
        + draft
        + "<p class=\"note\">AI 内容经医生审核后随报告发布（版本快照固化）。</p>"
    )


def _risk_section(s: dict) -> str:
    if not s["calculated"]:
        return "<h2>五、疾病/健康风险提示</h2><p class=\"muted\">尚未计算疾病风险。</p>"
    rows = "".join(
        f"<tr><td>{_e(r['name'])}</td><td>{_e(r['display_status'])}"
        + (f"（{_e(r['display_level'])}）" if r["display_level"] else "")
        + "</td><td>"
        + _e("医生复核" if r["doctor_final_status"] else "算法评估")
        + "</td></tr>"
        for r in s["results"]
    )
    return f"""
<h2>五、疾病/健康风险提示</h2>
<table>
  <tr><th>风险类别</th><th>评估结果</th><th>结论来源</th></tr>
  {rows}
</table>
<p class="note">仅覆盖业务确认的风险白名单；无数据类别如实呈现拒答，不猜测。</p>
"""


def _intervention_section(s: dict) -> str:
    if not s["calculated"]:
        return "<h2>六、干预建议</h2><p class=\"muted\">尚未计算结构化干预。</p>"
    blocks = []
    for cat in s["categories"]:
        # 类别级依据（知识模式 AI 行引用；rule 模式 / 旧快照无引用不出行）
        cites = cat.get("citations") or []
        cite_line = (
            f"<p class=\"note\">依据：{_cites_inline(cites)}</p>" if cites else ""
        )
        if cat["items"]:
            items = "".join(
                f"<li>{_e(i['name'])}（{_e(i['priority_label'])}）——{_e(i['reason'])}"
                + ("；须医生确认" if i["require_review"] else "")
                + "</li>"
                for i in cat["items"]
            )
            blocks.append(
                f"<p><b>{_e(cat['category_name'])}</b></p><ul>{items}</ul>{cite_line}"
            )
        else:
            blocks.append(
                f"<p><b>{_e(cat['category_name'])}</b>"
                f"<span class=\"muted\">（暂无推荐：{_e(cat['empty_reason_text'] or cat['empty_reason'] or '无适用条目')}）</span></p>"
                f"{cite_line}"
            )
    reviews = "".join(
        f"<li>{_e(r['name'])}（{_e(r['priority_label'])}，周期 {_e(r['period_demo'])}）</li>"
        for r in s["review_recommendations"]
    )
    return (
        "<h2>六、干预建议</h2>"
        + "".join(blocks)
        + (f"<p><b>复查建议</b></p><ul>{reviews}</ul>" if reviews else "")
        + "<p class=\"note\">建议由规则引擎生成并经医生确认；无白名单类别不推荐。</p>"
    )


def _citations_section(citations: list) -> str:
    if not citations:
        return "<h2>七、医学依据</h2><p class=\"muted\">本次报告无引用。</p>"

    def _item(c: dict) -> str:
        kind = _kind_label(c.get("kind"))
        meta = f"证据等级 {_e(c['evidence_level'])}" + (f" · {_e(kind)}" if kind else "")
        return (
            f"<li>[{_e(_FROM_LABELS.get(c['from'], c['from']))}] {_e(c['title'])}"
            f"（{_e(c['version'])}，{meta}）"
            f"<div class=\"quote\">{_e(c['quote'])}</div></li>"
        )

    items = "".join(_item(c) for c in citations)
    return f"<h2>七、医学依据</h2><ul>{items}</ul>"


def _review_section(r: dict) -> str:
    return f"""
<h2>八、医生审核意见与报告版本</h2>
<table>
  <tr><th>医生审核意见</th><td>{_e(r['doctor_review_note'] or '（待发布时填写）')}</td></tr>
  <tr><th>报告版本</th><td>v{_e(r['version_no'])}</td></tr>
  <tr><th>生成时间</th><td>{_e(r['generated_at'])}</td></tr>
  <tr><th>发布时间</th><td>{_e(r['published_at'] or '未发布')}</td></tr>
</table>
<div class="disclaimer">{_e(r['disclaimer'])}</div>
"""


def build_report_html(content: dict, case_name: str = "") -> str:
    """八章节快照 → 完整 HTML 文档（PDF 渲染输入）。"""
    r = content["review"]
    title = f"{_e(content['customer']['name'])} · 健康分析报告"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>{title}</title><style>{_STYLE}</style></head>
<body>
<h1>{title}</h1>
<p class="sub">{_e(case_name)} · v{_e(r['version_no'])} · 演示报告（非医学诊断）</p>
{_customer_section(content['customer'])}
{_state_section(content['state_summary'])}
{_indicator_section(content['indicators'])}
{_ai_section(content['ai_explanations'])}
{_risk_section(content['risk'])}
{_intervention_section(content['interventions'])}
{_citations_section(content['citations'])}
{_review_section(r)}
<p class="footer">HSSM 演示报告 · 数据快照固化于发布时点 · 报告结构为演示模板（D09 转正前 is_demo）</p>
</body></html>
"""
