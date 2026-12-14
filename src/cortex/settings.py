from pydantic import SecretStr
from pydantic_settings import BaseSettings,SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    OPENAI_API_KEY: SecretStr 
    LOCALSTACK_API_KEY: SecretStr 
    TAVILY_API_KEY: SecretStr 
    POSTGRES_DB_URI: SecretStr
    VAULT_DIR: str = '/Users/manish/Manish Docs/Obsidian'
    VAULT_NAME: str = 'CortexNotes'
    EMBEDDING_MODEL: str = 'text-embedding-3-small'
    ALLOWED_FILE_TYPES : list[str] = ["pdf","docx","txt","md"]
    CHUNK_OVERLAP : int = 80
    CHUNK_SIZE : int = 500
    COLLECTION : str = "Notes"
    S3_BUCKET : str = "cortex-documents"
    AWS_ENDPOINT_URL : str = "http://localhost:4566"  # LocalStack; set it empty for real AWS
    AWS_REGION : str = "us-east-1"
    AWS_ACCESS_KEY_ID : str = "test"  # LocalStack accepts any value
    AWS_SECRET_ACCESS_KEY : SecretStr = SecretStr("test")
    MAX_UPLOAD_BYTES : int = 20 * 1024 * 1024
    CORS_ORIGINS : list[str] = ["http://localhost:5173"]  # the UI origin(s) when it is not behind the same host as the API; env var is a JSON list
    DISABLED_TOOLS : list[str] = []  # only the evals set this (env var, JSON list): the corpus suite turns web_search off

        
settings = Settings()