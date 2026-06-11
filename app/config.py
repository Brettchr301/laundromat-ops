from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Database
    database_url: str = "postgresql+asyncpg://laundromat:laundromat@localhost:5432/laundromat_ops"
    database_url_sync: str = "postgresql+psycopg2://laundromat:laundromat@localhost:5432/laundromat_ops"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Mailgun
    mailgun_api_key: str = ""
    mailgun_webhook_signing_key: str = ""
    mailgun_domain: str = "ingest.laundromatops.com"

    # Anthropic
    anthropic_api_key: str = ""

    # S3 / R2
    s3_endpoint_url: str = ""
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""
    s3_bucket_name: str = "laundromat-ops-raw"

    # Email Sending
    smtp_host: str = "smtp.sendgrid.net"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "reports@laundromatops.com"
    smtp_from_name: str = "LaundroMatOps"

    # App
    secret_key: str = "change-me-to-a-random-string"
    debug: bool = True

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
