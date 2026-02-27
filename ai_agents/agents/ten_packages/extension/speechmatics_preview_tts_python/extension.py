from ten_ai_base.tts2_http import (
    AsyncTTS2HttpClient,
    AsyncTTS2HttpConfig,
    AsyncTTS2HttpExtension,
)
from ten_runtime import AsyncTenEnv

from .config import SpeechmaticsPreviewTTSConfig
from .speechmatics_tts import SpeechmaticsPreviewTTSClient


class SpeechmaticsPreviewTTSExtension(AsyncTTS2HttpExtension):
    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.config: SpeechmaticsPreviewTTSConfig = None
        self.client: SpeechmaticsPreviewTTSClient = None

    async def create_config(self, config_json_str: str) -> AsyncTTS2HttpConfig:
        return SpeechmaticsPreviewTTSConfig.model_validate_json(config_json_str)

    async def create_client(
        self, config: AsyncTTS2HttpConfig, ten_env: AsyncTenEnv
    ) -> AsyncTTS2HttpClient:
        return SpeechmaticsPreviewTTSClient(config=config, ten_env=ten_env)

    def vendor(self) -> str:
        return "speechmatics_preview"

    def synthesize_audio_sample_rate(self) -> int:
        output_format = str(
            self.config.params.get("output_format", "pcm_16000")
        )
        if output_format.startswith("pcm_"):
            try:
                return int(output_format.split("_")[1])
            except Exception:
                return 16000
        return 16000

