from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str
    anthropic_api_key: str
    token_secret: str
    texture_base_url: str = "http://localhost:8000/textures"

    # Token lifetimes
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7

    model_config = {"env_file": ".env"}


settings = Settings()
