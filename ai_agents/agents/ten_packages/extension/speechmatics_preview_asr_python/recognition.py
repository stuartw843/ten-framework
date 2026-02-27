import asyncio
import json
from abc import abstractmethod
from typing import Any

import websockets
from websockets.protocol import State

from ten_ai_base.const import LOG_CATEGORY_VENDOR
from ten_ai_base.timeline import AudioTimeline
from ten_runtime import AsyncTenEnv


def _extract_text(results: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for result in results:
        alternatives = result.get("alternatives", [])
        if not alternatives:
            continue
        content = str(alternatives[0].get("content", "")).strip()
        if content:
            parts.append(content)
    return " ".join(parts)


def _extract_timing_ms(
    results: list[dict[str, Any]], metadata: dict[str, Any] | None = None
) -> tuple[int, int]:
    if metadata:
        start_time = metadata.get("start_time")
        end_time = metadata.get("end_time")
        if isinstance(start_time, (int, float)) and isinstance(
            end_time, (int, float)
        ):
            start_ms = int(start_time * 1000)
            duration_ms = max(0, int((end_time - start_time) * 1000))
            return start_ms, duration_ms

    starts: list[float] = []
    ends: list[float] = []
    for result in results:
        start_time = result.get("start_time")
        end_time = result.get("end_time")
        if isinstance(start_time, (int, float)):
            starts.append(float(start_time))
        if isinstance(end_time, (int, float)):
            ends.append(float(end_time))

    if not starts and not ends:
        return 0, 0

    start = min(starts) if starts else 0.0
    end = max(ends) if ends else start
    start_ms = int(start * 1000)
    duration_ms = max(0, int((end - start) * 1000))
    return start_ms, duration_ms


class SpeechmaticsPreviewASRCallback:
    @abstractmethod
    async def on_open(self, session_id: str) -> None:
        """Called when recognition is started."""

    @abstractmethod
    async def on_result(
        self,
        text: str,
        final: bool,
        start_ms: int,
        duration_ms: int,
        metadata: dict[str, Any],
    ) -> None:
        """Called when transcript data is received."""

    @abstractmethod
    async def on_error(self, error_msg: str, error_code: int | None = None):
        """Called when any websocket/protocol error occurs."""

    @abstractmethod
    async def on_close(self):
        """Called when websocket is closed."""


class SpeechmaticsPreviewASRRecognition:
    def __init__(
        self,
        api_key: str,
        audio_timeline: AudioTimeline,
        ten_env: AsyncTenEnv,
        callback: SpeechmaticsPreviewASRCallback,
        config: dict[str, Any],
    ):
        self.api_key = api_key
        self.audio_timeline = audio_timeline
        self.ten_env = ten_env
        self.callback = callback
        self.config = config

        self.url = self.config.get(
            "uri", "wss://preview.rt.speechmatics.com/v2/agent/smart"
        )
        self.websocket = None
        self.is_started = False
        self._recv_task: asyncio.Task | None = None
        self._send_task: asyncio.Task | None = None
        self._send_queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def _start_recognition_message(self) -> dict[str, Any]:
        return {
            "message": "StartRecognition",
            "audio_format": {
                "type": "raw",
                "encoding": self.config.get("encoding", "pcm_s16le"),
                "sample_rate": int(self.config.get("sample_rate", 16000)),
            },
            "transcription_config": {
                "language": self.config.get("language", "en"),
                "enable_partials": bool(
                    self.config.get("enable_partials", True)
                ),
                "operating_point": self.config.get(
                    "operating_point", "enhanced"
                ),
                "max_delay": float(self.config.get("max_delay", 0.5)),
                "max_delay_mode": self.config.get(
                    "max_delay_mode", "flexible"
                ),
                "conversation_config": {
                    "end_of_utterance_silence_trigger": float(
                        self.config.get(
                            "end_of_utterance_silence_trigger", 0.5
                        )
                    )
                },
            },
        }

    async def start(self, timeout: int = 10) -> None:
        if self.is_connected():
            self.ten_env.log_info("Speechmatics preview ASR already connected")
            return

        try:
            headers = {"Authorization": f"Bearer {self.api_key}"}
            self.ten_env.log_info(
                f"Connecting Speechmatics preview ASR: {self.url}",
                category=LOG_CATEGORY_VENDOR,
            )
            self.websocket = await websockets.connect(
                self.url,
                additional_headers=headers,
                open_timeout=timeout,
                ping_interval=20,
                ping_timeout=15,
            )
            self.is_started = True
            self._send_task = asyncio.create_task(self._send_loop())
            self._recv_task = asyncio.create_task(self._recv_loop())
            await self.websocket.send(
                json.dumps(self._start_recognition_message())
            )
        except Exception as e:
            self.ten_env.log_error(f"Speechmatics preview ASR connect failed: {e}")
            await self.callback.on_error(str(e))

    async def _send_loop(self) -> None:
        try:
            while self.is_started:
                data = await self._send_queue.get()
                if data is None:
                    break
                if self.websocket and self.is_connected():
                    await self.websocket.send(data)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self.ten_env.log_error(f"Speechmatics preview ASR send loop error: {e}")
            await self.callback.on_error(str(e))

    async def _handle_message(self, message: str) -> None:
        try:
            msg = json.loads(message)
        except Exception as e:
            await self.callback.on_error(f"Invalid JSON message: {e}")
            return

        kind = msg.get("message", "")
        if kind == "RecognitionStarted":
            session_id = str(msg.get("id", ""))
            await self.callback.on_open(session_id)
            return

        if kind in ("AddTranscript", "AddPartialTranscript"):
            results = msg.get("results", [])
            text = _extract_text(results)
            if not text:
                return
            metadata = msg.get("metadata", {}) or {}
            start_ms, duration_ms = _extract_timing_ms(results, metadata)
            await self.callback.on_result(
                text=text,
                final=kind == "AddTranscript",
                start_ms=start_ms,
                duration_ms=duration_ms,
                metadata=metadata,
            )
            return

        if kind == "Error":
            error = msg.get("reason") or msg.get("error") or str(msg)
            await self.callback.on_error(str(error))
            return

        if kind in ("Warning", "Info"):
            self.ten_env.log_info(
                f"Speechmatics preview ASR {kind}: {msg}",
                category=LOG_CATEGORY_VENDOR,
            )

    async def _recv_loop(self) -> None:
        try:
            if self.websocket is None:
                return
            async for frame in self.websocket:
                if isinstance(frame, bytes):
                    continue
                await self._handle_message(frame)
        except asyncio.CancelledError:
            raise
        except websockets.ConnectionClosed as e:
            self.ten_env.log_info(
                f"Speechmatics preview ASR websocket closed: {e}",
                category=LOG_CATEGORY_VENDOR,
            )
        except Exception as e:
            self.ten_env.log_error(f"Speechmatics preview ASR recv error: {e}")
            await self.callback.on_error(str(e))
        finally:
            self.is_started = False
            await self.callback.on_close()

    async def send_audio_frame(self, audio_data: bytes) -> None:
        if not audio_data:
            return
        if not self.is_connected():
            return

        sample_rate = int(self.config.get("sample_rate", 16000))
        duration_ms = int(len(audio_data) / (sample_rate / 1000 * 2))
        self.audio_timeline.add_user_audio(duration_ms)
        await self._send_queue.put(audio_data)

    async def stop(self) -> None:
        self.is_started = False
        await self._send_queue.put(None)
        if self.websocket and self.is_connected():
            try:
                await self.websocket.send(json.dumps({"message": "EndOfStream"}))
            except Exception:
                pass

    async def close(self) -> None:
        self.is_started = False
        await self._send_queue.put(None)

        if self._send_task and not self._send_task.done():
            self._send_task.cancel()
            try:
                await self._send_task
            except asyncio.CancelledError:
                pass

        if self._recv_task and not self._recv_task.done():
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass

        if self.websocket:
            try:
                if self.websocket.state == State.OPEN:
                    await self.websocket.close()
            except Exception as e:
                self.ten_env.log_warn(
                    f"Speechmatics preview ASR websocket close error: {e}"
                )

        self.websocket = None

    def is_connected(self) -> bool:
        return (
            self.websocket is not None
            and self.is_started
            and self.websocket.state == State.OPEN
        )

