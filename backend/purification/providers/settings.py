"""Project-local provider settings; never reads another checkout's credentials."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[3]/'.env', extra='ignore')
    google_api_key: str = ''
    gemini_vision_model: str = 'gemini-2.5-flash-lite'
    qwen_api_key: str = ''
    qwen_vision_model: str = 'qwen3-vl-plus'
    qwen_base_url: str = 'https://dashscope.aliyuncs.com/compatible-mode/v1'
    deepseek_api_key: str = ''
    deepseek_vision_model: str = 'deepseek-flash'
    deepseek_base_url: str = 'https://api.deepseek.com'
    opsin_web_url: str = 'https://opsin.ch.cam.ac.uk/opsin'

settings = Settings()
