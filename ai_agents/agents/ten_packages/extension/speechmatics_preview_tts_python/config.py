from pathlib import Path
from typing import Any
import copy

from pydantic import Field
from ten_ai_base import utils
from ten_ai_base.tts2_http import AsyncTTS2HttpConfig


class SpeechmaticsPreviewTTSConfig(AsyncTTS2HttpConfig):
    dump: bool = Field(default=False, description="Speechmatics TTS dump")
    dump_path: str = Field(
        default_factory=lambda: str(
            Path(__file__).parent / "speechmatics_preview_tts_in.pcm"
        ),
        description="Speechmatics TTS dump path",
    )
    url: str | None = Field(
        default=None,
        description="Direct endpoint URL for Speechmatics preview TTS",
    )
    params: dict[str, Any] = Field(
        default_factory=dict, description="Speechmatics TTS params"
    )

    def update_params(self) -> None:
        if "api_key" not in self.params and "key" in self.params:
            self.params["api_key"] = self.params["key"]

        if "output_format" not in self.params:
            self.params["output_format"] = "pcm_16000"

        if not self.url:
            if "url" in self.params:
                self.url = str(self.params["url"])
                self.params.pop("url", None)
            elif "endpoint" in self.params:
                self.url = str(self.params["endpoint"])
                self.params.pop("endpoint", None)
            else:
                self.url = "https://preview.tts.speechmatics.com/generate/jack"

    def to_str(self, sensitive_handling: bool = True) -> str:
        if not sensitive_handling:
            return f"{self}"

        config = copy.deepcopy(self)
        if config.params and "api_key" in config.params:
            config.params["api_key"] = utils.encrypt(
                str(config.params["api_key"])
            )
        if config.params and "key" in config.params:
            config.params["key"] = utils.encrypt(str(config.params["key"]))
        return f"{config}"

    def validate(self) -> None:
        if not self.params.get("api_key"):
            raise ValueError("api_key (or key) is required for Speechmatics TTS")
        if not self.url:
            raise ValueError("url is required for Speechmatics TTS")

