import os
from unittest.mock import patch

from pydantic_settings.sources import DotEnvSettingsSource

_ENV_KEYS = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_BASE_URL",
    "DEEPSEEK_MODEL",
    "CHUNK_SIZE",
    "CHUNK_OVERLAP",
    "RESEARCH_TOP_K",
    "MAX_UPLOAD_MB",
    "LLM_TIMEOUT",
    "DATABASE_URL",
)
_saved_env = {key: os.environ.pop(key) for key in _ENV_KEYS if key in os.environ}
try:
    # 屏蔽 dotenv 读取，使生产单例以纯默认值构造，不受本地 .env 影响
    with patch.object(DotEnvSettingsSource, "_read_env_files", return_value={}):
        import app.config  # noqa: F401
finally:
    os.environ.update(_saved_env)
