from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str
    supabase_service_key: str

    mqtt_broker_host: str = "localhost"
    mqtt_broker_port: int = 1883
    mqtt_client_id: str = "gridubuntu_backend"

    app_env: str = "development"
    secret_key: str = "change-me"

    # EMS constants
    telemetry_interval_seconds: int = 30
    offline_threshold_seconds: int = 300   # 5 minutes
    load_limit_restore_seconds: int = 60


settings = Settings()
