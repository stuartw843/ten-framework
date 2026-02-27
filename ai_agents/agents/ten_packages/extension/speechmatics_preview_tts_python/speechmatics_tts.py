import json
from typing import Any, AsyncIterator, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from httpx import AsyncClient, Limits, Timeout

from ten_ai_base.const import LOG_CATEGORY_VENDOR
from ten_ai_base.struct import TTS2HttpResponseEventType
from ten_ai_base.tts2_http import AsyncTTS2HttpClient
from ten_runtime import AsyncTenEnv

from .config import SpeechmaticsPreviewTTSConfig


BYTES_PER_SAMPLE = 2
NUMBER_OF_CHANNELS = 1


class SpeechmaticsPreviewTTSClient(AsyncTTS2HttpClient):
    def __init__(self, config: SpeechmaticsPreviewTTSConfig, ten_env: AsyncTenEnv):
        super().__init__()
        self.config = config
        self.ten_env = ten_env
        self._is_cancelled = False

        self.endpoint = self.config.url
        self.output_format = str(
            self.config.params.get("output_format", "pcm_16000")
        )
        self.headers = {
            "Authorization": f"Bearer {self.config.params.get('api_key', '')}",
            "Content-Type": "application/json",
            "Accept": "audio/pcm",
        }
        self.client = AsyncClient(
            timeout=Timeout(timeout=30.0),
            limits=Limits(
                max_connections=100,
                max_keepalive_connections=20,
                keepalive_expiry=600.0,
            ),
            http2=True,
        )

    def _build_url(self) -> str:
        parsed = urlparse(self.endpoint)
        query = dict(parse_qsl(parsed.query))
        query["output_format"] = self.output_format
        return urlunparse(parsed._replace(query=urlencode(query)))

    async def cancel(self):
        self.ten_env.log_debug("SpeechmaticsPreviewTTS: cancel() called.")
        self._is_cancelled = True

    async def get(
        self, text: str, request_id: str
    ) -> AsyncIterator[Tuple[bytes | None, TTS2HttpResponseEventType]]:
        self._is_cancelled = False

        if len(text.strip()) == 0:
            yield None, TTS2HttpResponseEventType.END
            return

        try:
            url = self._build_url()
            payload = {"text": text}

            async with self.client.stream(
                "POST",
                url,
                headers=self.headers,
                json=payload,
            ) as response:
                if response.status_code != 200:
                    error_body = await response.aread()
                    try:
                        error_msg = json.loads(error_body).get(
                            "message", error_body.decode("utf-8", errors="replace")
                        )
                    except Exception:
                        error_msg = error_body.decode("utf-8", errors="replace")

                    self.ten_env.log_error(
                        f"vendor_error: HTTP {response.status_code}: {error_msg} for request_id: {request_id}",
                        category=LOG_CATEGORY_VENDOR,
                    )
                    if response.status_code in (401, 403):
                        yield error_msg.encode(
                            "utf-8"
                        ), TTS2HttpResponseEventType.INVALID_KEY_ERROR
                    else:
                        yield error_msg.encode(
                            "utf-8"
                        ), TTS2HttpResponseEventType.ERROR
                    return

                cache_audio_bytes = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    if self._is_cancelled:
                        yield None, TTS2HttpResponseEventType.FLUSH
                        return

                    if len(cache_audio_bytes) > 0:
                        chunk = cache_audio_bytes + chunk
                        cache_audio_bytes = bytearray()

                    left_size = len(chunk) % (
                        BYTES_PER_SAMPLE * NUMBER_OF_CHANNELS
                    )
                    if left_size > 0:
                        cache_audio_bytes = chunk[-left_size:]
                        chunk = chunk[:-left_size]

                    if len(chunk) > 0:
                        yield bytes(chunk), TTS2HttpResponseEventType.RESPONSE

                if not self._is_cancelled:
                    yield None, TTS2HttpResponseEventType.END

        except Exception as e:
            error_message = str(e)
            self.ten_env.log_error(
                f"vendor_error: {error_message} for request_id: {request_id}",
                category=LOG_CATEGORY_VENDOR,
            )
            if "401" in error_message or "403" in error_message:
                yield error_message.encode(
                    "utf-8"
                ), TTS2HttpResponseEventType.INVALID_KEY_ERROR
            else:
                yield error_message.encode("utf-8"), TTS2HttpResponseEventType.ERROR

    async def clean(self):
        try:
            await self.client.aclose()
        finally:
            pass

    def get_extra_metadata(self) -> dict[str, Any]:
        return {
            "output_format": self.output_format,
            "endpoint": self.endpoint,
        }

