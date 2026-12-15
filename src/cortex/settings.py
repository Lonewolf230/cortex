from pydantic import SecretStr
from pydantic_settings import BaseSettings,SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")  # .env also holds keys only compose reads, like VAULT_HOST_DIR

    OPENAI_API_KEY: SecretStr 
    LOCALSTACK_API_KEY: SecretStr 
    TAVILY_API_KEY: SecretStr 
    POSTGRES_DB_URI: SecretStr
    JWT_SECRET: SecretStr  # signs the access tokens; a long random string, never shared (python -c "import secrets; print(secrets.token_hex(32))")
    REDIS_URL: SecretStr = SecretStr("redis://:cortex@localhost:6379/0")  # holds the refresh tokens and the revocations
    ACCESS_MINUTES: int = 15
    REFRESH_DAYS: int = 14
    COOKIE_SECURE: bool = False  # true behind https; a Secure cookie is never sent over plain http
    ALLOW_REGISTRATION: bool = True
    VAULT_OWNER_EMAIL: str = ""  # the one account that can use the Obsidian vault; empty keeps it with the dev user
    VAULT_DIR: str = '/Users/manish/Manish Docs/Obsidian'
    VAULT_NAME: str = 'CortexNotes'
    EMBEDDING_MODEL: str = 'text-embedding-3-small'
    ALLOWED_FILE_TYPES : list[str] = ["pdf","docx","txt","md"]
    CHUNK_OVERLAP : int = 80
    CHUNK_SIZE : int = 500
    COLLECTION : str = "Notes"
    S3_BUCKET : str = "cortex-documents"
    WEAVIATE_HOST : str = "localhost"
    WEAVIATE_PORT : int = 8080
    AWS_ENDPOINT_URL : str = "http://localhost:4566"  # LocalStack; set it empty for real AWS
    AWS_PUBLIC_ENDPOINT_URL : str = ""  # the S3 address the browser can reach, when it is not the one the server uses (in Docker: localstack vs localhost); empty means the same
    AWS_REGION : str = "us-east-1"
    AWS_ACCESS_KEY_ID : str = "test"  # LocalStack accepts any value
    AWS_SECRET_ACCESS_KEY : SecretStr = SecretStr("test")
    MAX_UPLOAD_BYTES : int = 20 * 1024 * 1024
    CORS_ORIGINS : list[str] = ["http://localhost:5173"]  # the UI origin(s) when it is not behind the same host as the API; env var is a JSON list
    LOAD_MEMORIES : bool = True  # only the evals turn this off, so a real user's memories do not change the scores
    DISABLED_TOOLS : list[str] = []  # only the evals set this (env var, JSON list): the corpus suite turns web_search off

        
settings = Settings()