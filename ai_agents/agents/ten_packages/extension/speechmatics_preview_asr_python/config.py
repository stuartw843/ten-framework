from typing import Any
import copy

from pydantic import BaseModel, Field
from ten_ai_base import utils


class SpeechmaticsPreviewASRConfig(BaseModel):
    key: str = ""
    uri: str = "wss://preview.rt.speechmatics.com/v2/agent/smart"
    language: str = "en"
    sample_rate: int = 16000
    encoding: str = "pcm_s16le"
    enable_partials: bool = True
    operating_point: str = "enhanced"
    max_delay: float = 0.5
    max_delay_mode: str = "flexible"
    end_of_utterance_silence_trigger: float = 0.5
    params: dict[str, Any] = Field(default_factory=dict)

    def update_params(self) -> None:
        if "api_key" in self.params and "key" not in self.params and not self.key:
            self.key = str(self.params["api_key"])

        for key, value in self.params.items():
            if hasattr(self, key):
                setattr(self, key, value)

    def validate(self) -> None:
        if not self.key:
            raise ValueError("Speechmatics API key is required")
        if self.sample_rate <= 0:
            raise ValueError("sample_rate must be > 0")

    def to_str(self, sensitive_handling: bool = True) -> str:
        if not sensitive_handling:
            return f"{self}"

        config = copy.deepcopy(self)
        if config.key:
            config.key = utils.encrypt(config.key)
        if config.params.get("key"):
            config.params["key"] = utils.encrypt(str(config.params["key"]))
        if config.params.get("api_key"):
            config.params["api_key"] = utils.encrypt(
                str(config.params["api_key"])
            )
        return f"{config}"

