"""应用配置：环境变量优先，其次 backend/.env。"""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-insecure-secret-key"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: str = "dev"  # dev / test / prod
    database_url: str = "postgresql+psycopg://localhost/hssm_dev"
    secret_key: str = _DEV_SECRET
    access_token_expire_minutes: int = 720  # 12 小时工作时段
    db_schema: str | None = None  # 测试隔离用：设置后引擎 search_path 指向该 schema
    cors_origins: str = "http://localhost:5173"
    # 对象存储（G2）：local=本地目录模拟，S3 实现待云凭据后接入
    storage_backend: str = "local"
    storage_local_root: str = "var/storage"
    redis_url: str = "redis://localhost:6379/0"
    # OCR 任务执行模式：queue=Dramatiq+Redis 异步；inline=进程内同步（测试/无 worker 环境）
    ocr_worker_mode: str = "queue"
    # OCR 引擎（OCR-real-engine 卡）：mock=演示引擎；rapidocr=本地真实识别
    # （RapidOCR/RapidTable，零外发；D01 验收前全链路 is_demo 演示态）
    ocr_provider: str = "mock"
    # 行置信度低于该值 → needs_review 人工校验（D01 验收口径交付前可调）
    ocr_review_conf_threshold: float = 0.85
    # 单文件解析超时（秒）：超时 → failed → 既有重试链路
    ocr_timeout_seconds: int = 120
    # PDF 页数上限：上传时超出 → 422 提示拆分
    ocr_max_pages: int = 30
    max_upload_mb: int = 20
    # 嵌入提供方（G5）：local_hash=本地确定性演示嵌入（离线零外发，词面重叠近似）；
    # openai_compatible=真实语义 embedding（国内 OpenAI 兼容 /embeddings，D11 登记：
    # 知识文本分块外发至服务商）——密钥仅存 backend/.env，不入库不入日志
    embedding_provider: str = "local_hash"
    embedding_base_url: str = ""
    embedding_model: str = ""
    embedding_api_key: str = ""
    # 向量维度必须等于 knowledge_chunks.embedding 列维度（1024）；
    # 非 1024 维模型须另立迁移重建向量列，工厂会拒绝不等配置
    embedding_dimension: int = 1024
    # 单次请求的文本条数（设计默认 32）；厂商上限不同须按文档调整
    # （阿里百炼 text-embedding-v4 单次 ≤10，超限 HTTP 400）
    embedding_batch_size: int = 32
    # 知识检索最低余弦相似度（低于该值的命中不返回）：默认 0.1 按 local_hash 标定
    # （相关 ≥0.19 / 无关 ≤0.05）；真实 embedding 分布不同，须用真实文档重新标定
    knowledge_min_score: float = 0.1
    # 知识导入嵌入执行模式（异步嵌入）：queue=Dramatiq 异步（状态 embedding→active）；
    # inline=导入请求内同步嵌入（测试 / 无 worker 环境）
    knowledge_worker_mode: str = "queue"
    # AI 分析任务执行模式（G6）：queue=Dramatiq+Redis 异步；inline=进程内同步（测试）
    ai_worker_mode: str = "queue"
    # LLM 提供方（G6）：local_demo=本地确定性演示实现（离线零外发）；
    # deepseek=真实在线 LLM（OpenAI 兼容）——密钥仅存 backend/.env，不入库不入日志
    ai_provider: str = "local_demo"
    # DeepSeek（OpenAI 兼容 /chat/completions）；正式使用前须完成 D11 法域与外发评估
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"
    # 在线 LLM 单次请求超时（秒）与输出校验失败重试次数（0=不重试）
    ai_llm_timeout_seconds: int = 120
    ai_llm_max_retries: int = 1
    # full_analysis Agent 护栏（AI-triple-engine）：单阶段轮次上限与
    # 单任务 token 预算；超限任务 failed 如实记录（不静默截断）。
    # 预算按真实 DeepSeek 用量标定（规则全量语料 × 三段 × 历史累积 ≈ 150k~300k），
    # 防失控护栏而非成本优化；调参留 .env AI_TASK_TOKEN_BUDGET
    ai_agent_max_turns: int = 16
    ai_task_token_budget: int = 400_000
    # AI 依据模式（Knowledge-evidence-mode 卡 A）：rule_corpus=三张规则表全量装载
    # （默认，现状零变化）；knowledge_only=依据由知识库提供（规则型文档全量 +
    # 文献向量检索），规则语料暂停装载、代码保留可逆。非法值在 Settings 构造期
    # 即被拒绝（应用无法启动）
    ai_evidence_mode: Literal["rule_corpus", "knowledge_only"] = "rule_corpus"
    # 每系统文献向量检索 top-k（原编排层写死 3；默认相同故 rule 模式零变化，
    # 知识模式 dev 验证建议 8，以真实 token 用量复核预算）
    ai_knowledge_top_k: int = Field(default=3, ge=1)
    # LLM 可观测性（Langfuse 自托管/OTLP 旁路监测，默认关闭）：
    # 仅作只读观测，不替代数据库留痕；任一上报失败均故障隔离、不影响业务任务。
    # 密钥仅存 backend/.env 或部署 env，严禁入库或写入日志。
    langfuse_enabled: bool = False
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = ""
    langfuse_capture_content: bool = True
    # G11：SPA 静态托管——指向前端构建产物目录（frontend/dist）时启用同源部署；
    # 空（默认）= 不挂载，本地 dev/测试零行为变化
    static_dist_dir: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def validate_runtime(self) -> None:
        """生产环境禁止使用开发默认密钥。"""
        if self.env == "prod" and self.secret_key == _DEV_SECRET:
            raise RuntimeError("生产环境必须通过 SECRET_KEY 提供独立密钥")


@lru_cache
def get_settings() -> Settings:
    return Settings()
