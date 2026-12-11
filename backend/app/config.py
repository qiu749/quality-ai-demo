"""应用配置。密钥只从环境变量读取，绝不写进仓库或日志。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    data_source: str = Field(default="mock", description="mock 或 real，禁止真实失败时偷偷回退到 mock")
    timezone: str = "Asia/Shanghai"

    data_dir: Path = REPO_ROOT / "data"
    artifacts_dir: Path = REPO_ROOT / "data" / "artifacts"
    models_dir: Path = REPO_ROOT / "data" / "models"
    knowledge_dir: Path = REPO_ROOT / "backend" / "knowledge"
    mock_mom_db: Path = REPO_ROOT / "data" / "mock_mom.sqlite"
    prediction_db: Path = REPO_ROOT / "data" / "predictions.sqlite"

    mom_portal: str = "http://10.21.1.68:32080"
    mom_api_base: str = "http://10.21.1.68:30080/baiguang"
    mom_login_account: str = Field(default="", validation_alias="MOM_LOGIN_ACCOUNT")
    mom_login_password: str = Field(default="", validation_alias="MOM_LOGIN_PASSWORD")
    mom_tenant_id: str = Field(
        default="092577ecddb54106a886650f21a033a9",
        validation_alias="MOM_TENANT_ID",
    )
    mom_renter_id: str = Field(
        default="1971185268060794880",
        validation_alias="MOM_RENTER_ID",
    )
    mom_site_id: str = Field(
        default="1972866159767166976",
        validation_alias="MOM_SITE_ID",
    )
    mom_timeout_sec: float = 20.0

    powder_base: str = "http://10.21.1.140:8888/KanBanHandler.ashx"
    powder_enabled: bool = True

    cache_ttl_sec: int = Field(default=120, validation_alias="CACHE_TTL_SEC")
    standards_cache_ttl_sec: int = Field(default=600, validation_alias="STANDARDS_CACHE_TTL_SEC")
    token_ttl_sec: int = Field(default=1200, validation_alias="TOKEN_TTL_SEC")

    llm_api_key: str = Field(default="", validation_alias="LLM_API_KEY")
    llm_base_url: str = Field(default="", validation_alias="LLM_BASE_URL")
    llm_model: str = Field(default="", validation_alias="LLM_MODEL")
    llm_context_window: int = Field(default=1_000_000, validation_alias="LLM_CONTEXT_WINDOW")
    llm_compact_trigger_ratio: float = Field(default=0.75, validation_alias="LLM_COMPACT_TRIGGER_RATIO")
    llm_keep_tail_ratio: float = Field(default=0.25, validation_alias="LLM_KEEP_TAIL_RATIO")
    llm_max_output_tokens: int = Field(default=8192, validation_alias="LLM_MAX_OUTPUT_TOKENS")

    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:8000,http://127.0.0.1:8000"
    )
    # 办公网试用来源（localhost / 10.x 内网）。同端口前后端同源时浏览器通常不走 CORS。
    cors_origin_regex: str = r"https?://(localhost|127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3})(:\d+)?"

    # 可选局域网安全加固配置：
    # - ADMIN_API_TOKEN 为空时保持本机单人零门槛模式；配置后敏感技能操作需携带 X-Admin-Token 请求头
    # - SKILL_SCRIPTS_ENABLED=false 时全局禁止任何技能脚本授权与执行（产线高安全模式）
    admin_api_token: str = Field(default="", validation_alias="ADMIN_API_TOKEN")
    skill_scripts_enabled: bool = Field(default=True, validation_alias="SKILL_SCRIPTS_ENABLED")

    # 生产服务器多用户与中间件配置（默认保持本机单人零依赖模式）：
    # AUTH_MODE: off（本机免登）| local（强制账号密码登录 + RBAC + 审计）
    auth_mode: str = Field(default="off", validation_alias="AUTH_MODE")
    session_cookie_name: str = Field(default="qai_session", validation_alias="SESSION_COOKIE_NAME")
    session_ttl_hours: int = Field(default=24, validation_alias="SESSION_TTL_HOURS")
    session_cookie_secure: bool = Field(default=False, validation_alias="SESSION_COOKIE_SECURE")
    bootstrap_admin_username: str = Field(default="admin", validation_alias="BOOTSTRAP_ADMIN_USERNAME")
    bootstrap_admin_password: str = Field(default="Admin@123456", validation_alias="BOOTSTRAP_ADMIN_PASSWORD")

    # 存储与队列中间件：留空使用本机 SQLite + 内存有界线程池；配置后自动切换 PostgreSQL + Redis
    database_url: str = Field(default="", validation_alias="DATABASE_URL")
    redis_url: str = Field(default="", validation_alias="REDIS_URL")
    job_broker: str = Field(default="auto", validation_alias="JOB_BROKER")
    run_scheduler: bool = Field(default=True, validation_alias="RUN_SCHEDULER")

    # 多用户并发护栏（防 MOM / LLM / PDF OCR 被同时压垮）
    max_analysis_concurrency: int = Field(default=8, validation_alias="MAX_ANALYSIS_CONCURRENCY")
    max_user_concurrency: int = Field(default=2, validation_alias="MAX_USER_CONCURRENCY")
    max_doc_concurrency: int = Field(default=2, validation_alias="MAX_DOC_CONCURRENCY")
    mom_max_concurrency: int = Field(default=12, validation_alias="MOM_MAX_CONCURRENCY")

    @property
    def auth_enabled(self) -> bool:
        return self.auth_mode.strip().lower() in {"local", "sso"}

    @property
    def is_postgres(self) -> bool:
        url = (self.database_url or "").strip().lower()
        return url.startswith("postgresql://") or url.startswith("postgres://")

    @property
    def effective_broker(self) -> str:
        mode = (self.job_broker or "auto").strip().lower()
        if mode in {"memory", "redis"}:
            return mode
        return "redis" if (self.redis_url or "").strip() else "memory"

    @property
    def is_real(self) -> bool:
        return self.data_source.strip().lower() == "real"

    @property
    def source_code(self) -> str:
        return "real" if self.is_real else "mock"

    @property
    def source_label(self) -> str:
        return "真实 MOM（只读）" if self.is_real else "模拟 MOM"


@lru_cache
def get_settings() -> Settings:
    return Settings()
