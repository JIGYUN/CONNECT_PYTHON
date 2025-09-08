from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict  # v2 스타일

class Settings(BaseSettings):
    DB_DSN: str = "mysql+pymysql://user:password@127.0.0.1:3306/kpop_tourism?charset=utf8mb4"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5

    # ✅ .env의 다른 키(KAKAO_REST_KEY 등)는 무시
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

@lru_cache
def get_settings() -> Settings:
    return Settings()