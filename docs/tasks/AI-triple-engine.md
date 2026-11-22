# 任务卡：AI-triple-engine（三引擎 AI 分析 · 后端）

- 任务卡 ID／名称：AI-triple-engine
- 设计依据：`docs/plans/2026-11-22-ai-triple-engine-design.md`（十项拍板+全部技术细节）；关联登记 D13（方向二）/D15（评分）/D16（框架）/D11（外发）
- 业务场景与目标：业务方确认三引擎（State/Knowledge/Decision）全部 AI 实现，一次 AI 分析同时产出三类内容；本卡实现后端全链路（编排/契约/校验/落库/评分/迁移/旧端点退役），完成后系统即刻可端到端（旧五页自动显示 AI 结论）。
- 对应 PRD V1.1 章节：2.2 八大系统、8.1 四级状态、风险与干预章节——**与基线存在已登记冲突（D13），凭证齐前全链路演示态**
- 对应 Master Prompt 章节：五/六（结构化结论边界）——同上，已登记冲突走 D13 凭证制
- 当前关卡与前置能力：G1～G11 关闭 + OCR-real-engine + Admin-console 收官；本卡为非能力关卡大卡（同 Admin-console 先例）
- 已有代码（盘点）：
  - `app/ai/`：provider 协议 + deepseek/local_demo + service.run_task（读 DB active 模板 + prompt_versions 追溯 + 表空回退）
  - `app/rules/`：三引擎纯函数（保留，admin 试算依赖）+ fixtures
  - `app/services/`：state/risk/intervention_service（写四张结果表的模式参考）、prompt_service
  - 结论表模型：system_state_results / risk_results / intervention_results / ai_explanations / knowledge_citations
  - 检索：knowledge_chunk pgvector + citation_snapshot 构造（G6 引用接地）
  - admin：规则版本化/试算（纯函数引擎，不受本卡影响）
- 允许修改的范围：`app/ai/`（编排层+契约+校验）、三张结果表加列、`ai_analysis_tasks` 扩展、新表 `ai_agent_steps`、迁移 0012、三 calculate 路由退役、报告门禁判据、相关测试、pyproject 新增 pydantic-ai 依赖
- 明确不做／禁止改动：**前端零改动（归卡 2）**；规则引擎代码不删；`doctor_final_*` 医生覆盖机制不动；GET 查询端点不动；admin console 不动；`ai_analysis_versions` 医生编辑层退役但表保留（历史数据）；禁词/完整性校验不得移入可编辑模板
- 输入与输出（示例合成）：输入=已确认指标（标准名+数值+单位+参考范围+方向）+ text_blocks + 性别/年龄；输出=三段 JSON（契约见设计文档第四节，真实枚举）+ 评分 + 落库行
- API／数据表／迁移影响：`POST /api/v1/cases/{id}/ai-analysis` 新增；任务查询扩展 analysis_type+阶段进度；`POST /state|/risk|/interventions/calculate` → 410；迁移 0012（任务表 6 列 / ai_agent_steps 新表 / 三结果表 source+ai_task_id / system_state_results 补 is_demo / elevated→high 数据映射 / prompt 三 key 种子）
- UI 操作路径：本卡无前端；验证经 API + 旧五页自动展示（读同表）
- 异步或外部系统依赖：Dramatiq worker（**改动须重启 worker**——10-25 教训）；DeepSeek 真实 API（dev 默认）；Pydantic AI 新依赖（D16 白名单）
- 医学规则、引用和审核门禁：三凭证（D13）齐前一切结论演示态；输出校验墙四层（结构/拒答/禁词/重试失败）不可绕过；评分公式版本化（D15）；agent 工具全只读；轨迹全量留痕；is_demo OR 三链（provider/知识/规则）

## 可复现验收用例

1. 正常路径：mock provider（脚本化轨迹）跑通 full_analysis → 四表落库（source='ai'、is_demo 正确、hit_rule_codes ⊆ 装载集）+ score 正确 + ai_agent_steps 轨迹完整 + input_snapshot/raw 三段可回放。
2. 错误输入／权限异常：契约违规（枚举越界/条数不符/引用编造/必填缺失）→ 带纠正重试一次 → 仍败 failed（错误如实记录）；越权案例 404；轮次/预算超限 failed；白名单外工具调用拒绝。
3. 数据追溯与版本：同结论同分（评分确定性）；prompt_versions 落三 key；模型版本留任务；轨迹逐轮可查。
4. 医学/证据不足：无肝功能指标输入 → 肝脏 unassessed_reason 必填；无白名单 → 补剂类 no_recommendation+empty_reason；无检索依据维度 → insufficient 固定文案不经 LLM；禁词文本 → failed。
5. 旧端点：三 calculate 410；GET 全部 200 不变；报告门禁新判据（full_analysis 成功）生效、旧判据路径不再放行。
6. 迁移：0012 upgrade/downgrade 于测试库通过；存量 elevated → high 映射核验。
7. is_demo OR：真实 provider 配置 + 演示知识 → 任务演示态（集成测试锁定）。

## 完成定义

[ ] 读过现有源码且避免重复代码（编排层复用 service.run_task 模式）
[ ] API/数据模型实际可用（含 410 退役）
[ ] 迁移 0012 测试库通过（升级+回滚）
[ ] pytest 全量真实运行（新增：护栏/契约/评分/注入/端到端；改写：旧 calculate 集成测试）并记录结果
[ ] dev 库真实 DeepSeek 端到端一次（任务成功、四表落库、报告链路走通、演示标注正确）
[ ] 安全和医学边界复核（校验墙四层/工具只读/is_demo OR/外发清单与 D11 登记一致）
[ ] `docs/workflow/current-status.md` 已更新
[ ] 本轮停止，卡 2（AI-analysis-page）不自动开工

## 验证结果

- 实际命令：（待执行填写）
- 真实输出摘要：（待执行填写）
- 未运行项与原因：
- 修改文件／API／数据表：
- 新阻塞、下一建议：
