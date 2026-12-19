import os
from typing import Self

from pydantic import BaseModel, Field, SecretStr, model_validator

from .schemas import Lat, Lon


class Settings(BaseModel):
    database_url: str = "sqlite:///./kite.db"
    demo: bool = False
    regional_sources: bool = False
    open_meteo_api_key: SecretStr = SecretStr("")
    admin_token: str = ""
    ingestion_interval: int = Field(default=0, ge=0, le=86400)
    area: str = Field(
        default="Port Harcourt", min_length=1, max_length=120, pattern=r"^[\w .,'-]+$"
    )
    lat: Lat = 4.81
    lon: Lon = 7.02
    radius_m: int = Field(default=6000, ge=100, le=10000)
    max_body_bytes: int = Field(default=32768, ge=1024, le=1048576)
    classification_threshold: float = Field(default=0.60, gt=0, le=1)
    cache_seconds: int = Field(default=900, ge=0, le=86400)
    stale_seconds: int = Field(default=86400, ge=0, le=604800)
    report_limit: int = Field(default=5, ge=1, le=100)
    report_window_seconds: int = Field(default=3600, ge=1, le=86400)
    cors_origins: str = (
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if 0 < self.ingestion_interval < 60:
            raise ValueError("ingestion interval must be zero or at least 60 seconds")
        if self.stale_seconds < self.cache_seconds:
            raise ValueError("stale_seconds must be at least cache_seconds")
        return self

    @classmethod
    def from_env(cls) -> Self:
        return cls.model_validate(
            {
                name: os.environ[f"KITE_{name.upper()}"]
                for name in cls.model_fields
                if f"KITE_{name.upper()}" in os.environ
            }
        )
