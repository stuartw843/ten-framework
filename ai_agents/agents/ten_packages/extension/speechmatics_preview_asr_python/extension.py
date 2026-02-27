import asyncio
from datetime import datetime
from typing import Any

from typing_extensions import override

from ten_ai_base.asr import (
    ASRBufferConfig,
    ASRBufferConfigModeKeep,
    ASRResult,
    AsyncASRBaseExtension,
)
from ten_ai_base.const import LOG_CATEGORY_KEY_POINT, LOG_CATEGORY_VENDOR
from ten_ai_base.message import (
    ModuleError,
    ModuleErrorCode,
    ModuleErrorVendorInfo,
    ModuleType,
)
from ten_runtime import AsyncTenEnv, AudioFrame

from .config import SpeechmaticsPreviewASRConfig
from .recognition import (
    SpeechmaticsPreviewASRCallback,
    SpeechmaticsPreviewASRRecognition,
)


class SpeechmaticsPreviewASRExtension(
    AsyncASRBaseExtension, SpeechmaticsPreviewASRCallback
):
    def __init__(self, name: str):
        super().__init__(name)
        self.config: SpeechmaticsPreviewASRConfig | None = None
        self.recognition: SpeechmaticsPreviewASRRecognition | None = None
        self.last_finalize_timestamp: int = 0

    @override
    def vendor(self) -> str:
        return "speechmatics_preview"

    @override
    async def on_init(self, ten_env: AsyncTenEnv) -> None:
        await super().on_init(ten_env)
        config_json, _ = await ten_env.get_property_to_json("")
        try:
            self.config = SpeechmaticsPreviewASRConfig.model_validate_json(
                config_json
            )
            self.config.update_params()
            self.config.validate()
            ten_env.log_info(
                f"config: {self.config.to_str(sensitive_handling=True)}",
                category=LOG_CATEGORY_KEY_POINT,
            )
        except Exception as e:
            ten_env.log_error(f"Invalid Speechmatics preview ASR config: {e}")
            self.config = None
            await self.send_asr_error(
                ModuleError(
                    module=ModuleType.ASR,
                    code=ModuleErrorCode.FATAL_ERROR.value,
                    message=str(e),
                )
            )

    @override
    async def start_connection(self) -> None:
        if self.config is None:
            return
        if self.recognition and self.recognition.is_connected():
            return

        self.recognition = SpeechmaticsPreviewASRRecognition(
            api_key=self.config.key,
            audio_timeline=self.audio_timeline,
            ten_env=self.ten_env,
            callback=self,
            config=self.config.model_dump(),
        )
        asyncio.create_task(self.recognition.start(timeout=10))

    @override
    async def stop_connection(self) -> None:
        if self.recognition:
            await self.recognition.close()
            self.recognition = None

    @override
    async def finalize(self, _session_id: str | None) -> None:
        self.last_finalize_timestamp = int(datetime.now().timestamp() * 1000)
        await self._finalize_end()

    async def _finalize_end(self) -> None:
        if self.last_finalize_timestamp == 0:
            return
        timestamp = int(datetime.now().timestamp() * 1000)
        latency = timestamp - self.last_finalize_timestamp
        self.ten_env.log_debug(
            f"Speechmatics preview ASR finalize end at {timestamp}, latency: {latency}ms"
        )
        self.last_finalize_timestamp = 0
        await self.send_asr_finalize_end()

    @override
    def is_connected(self) -> bool:
        return self.recognition is not None and self.recognition.is_connected()

    @override
    def buffer_strategy(self) -> ASRBufferConfig:
        return ASRBufferConfigModeKeep(byte_limit=1024 * 1024 * 10)

    @override
    def input_audio_sample_rate(self) -> int:
        if self.config is None:
            return 16000
        return self.config.sample_rate

    @override
    async def send_audio(
        self, frame: AudioFrame, _session_id: str | None
    ) -> bool:
        if self.recognition is None:
            return False

        buf = frame.lock_buf()
        try:
            await self.recognition.send_audio_frame(bytes(buf))
            return True
        except Exception as e:
            self.ten_env.log_error(
                f"Error sending audio to Speechmatics preview ASR: {e}"
            )
            return False
        finally:
            frame.unlock_buf(buf)

    @override
    async def on_open(self, session_id: str) -> None:
        self.ten_env.log_info(
            f"vendor_status_changed: speechmatics preview ASR open, session={session_id}",
            category=LOG_CATEGORY_VENDOR,
        )

    @override
    async def on_result(
        self,
        text: str,
        final: bool,
        start_ms: int,
        duration_ms: int,
        metadata: dict[str, Any],
    ) -> None:
        await self.send_asr_result(
            ASRResult(
                text=text,
                final=final,
                start_ms=start_ms,
                duration_ms=duration_ms,
                language=self.config.language if self.config else "en",
                words=[],
                metadata=metadata,
            )
        )
        if final:
            await self._finalize_end()

    @override
    async def on_error(
        self, error_msg: str, error_code: int | None = None
    ) -> None:
        self.ten_env.log_error(
            f"vendor_error: speechmatics preview ASR {error_msg}",
            category=LOG_CATEGORY_VENDOR,
        )
        await self.send_asr_error(
            ModuleError(
                module=ModuleType.ASR,
                code=ModuleErrorCode.NON_FATAL_ERROR.value,
                message=error_msg,
            ),
            ModuleErrorVendorInfo(
                vendor=self.vendor(),
                code=str(error_code) if error_code else "unknown",
                message=error_msg,
            )
        )

    @override
    async def on_close(self):
        self.ten_env.log_info(
            "vendor_status_changed: speechmatics preview ASR closed",
            category=LOG_CATEGORY_VENDOR,
        )
