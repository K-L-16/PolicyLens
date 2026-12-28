from pathlib import Path
from typing import Literal

from pydantic import Field, PostgresDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 以当前文件为基准，向上找到项目根目录
APP_ROOT = Path(__file__).resolve().parents[2]


class EnvSettings(BaseSettings):
    """公共 Settings 配置"""

    model_config = SettingsConfigDict(
        env_file=(APP_ROOT / ".env",),
        env_file_encoding="utf-8",
        extra="ignore",
    )


class AppSettings(EnvSettings):
    """应用相关配置"""

    name: str = Field(alias="APP_NAME")
    host: str = Field(alias="APP_HOST", default="127.0.0.1")
    port: int = Field(alias="APP_PORT", default=8001)
    debug: bool = Field(
        alias="APP_DEBUG",
        default=False,
        description="是否开启 FastAPI 的 DEBUG 模式",
    )


class DatabaseSettings(EnvSettings):
    """数据库相关配置"""

    host: str = Field(alias="DB_HOST", default="localhost")
    port: int = Field(alias="DB_PORT", default=5432)
    name: str = Field(alias="DB_NAME", default="insurance")
    user: str = Field(alias="DB_USER", default="insurance")
    password: str = Field(alias="DB_PASSWORD")
    echo: bool = Field(alias="DB_ECHO", default=False)
    pool_size: int = Field(alias="DB_POOL_SIZE", default=5)
    max_overflow: int = Field(alias="DB_MAX_OVERFLOW", default=10)
    pool_recycle: int = Field(alias="DB_POOL_RECYCLE", default=1800)

    def build_url(self, scheme: str):
        # 自动拼接URL路径
        return PostgresDsn.build(
            scheme=scheme,
            host=self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            path=self.name,
        ).encoded_string()

    @computed_field
    @property
    def url(self) -> str:
        """自动拼接 PostgreSQL 数据库连接 URL"""

        return PostgresDsn.build(
            scheme="postgresql+asyncpg",
            host=self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            path=self.name,
        ).encoded_string()

    @computed_field
    @property
    def checkpointer_url(self) -> str:
        # 自动拼接URL路径
        return self.build_url("postgresql")


class LLMSettings(EnvSettings):
    """模型相关配置"""

    api_key: str = Field(alias="DEEPSEEK_API_KEY")
    chat_model: str = Field(
        alias="CHAT_MODEL",
        default="deepseek:deepseek-chat",
    )


class RAGSettings(EnvSettings):
    pdf_parser: Literal["docling", "pypdf"] = "docling"
    embedding_model: str = "text-embedding-3-small"
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_api_key: str = Field(min_length=1)
    milvus_collection: str = "canada_insurance_en_v1"

    """RAG相关配置"""

    # Docling
    docling_device: str = Field(default="cpu", alias="DOCLING_DEVICE")

    docling_num_threads: int = Field(default=4, alias="DOCLING_NUM_THREADS")

    # Milvus
    milvus_host: str = Field(default="127.0.0.1", alias="MILVUS_HOST")

    milvus_port: int = Field(default=19530, alias="MILVUS_PORT")

    reranker_api_key: str = Field(alias="RERANKER_API_KEY")

    reranker_model: str = Field(default="rerank-v3.5", alias="RERANKER_MODEL")

    @computed_field
    @property
    def url(self) -> str:
        return f"http://{self.milvus_host}:{self.milvus_port}"


class LoggingSettings(EnvSettings):
    """日志相关配置"""

    level: str = Field(alias="LOGGING_LEVEL", default="INFO")


class Settings(BaseSettings):
    app: AppSettings = Field(default_factory=AppSettings)
    db: DatabaseSettings = Field(default_factory=DatabaseSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    rag: RAGSettings = Field(default_factory=RAGSettings)


# 项目启动时初始化配置
settings = Settings()
