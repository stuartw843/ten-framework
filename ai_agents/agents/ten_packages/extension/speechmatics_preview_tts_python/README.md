# Speechmatics Preview TTS (Python)

TTS extension for TEN Framework using Speechmatics preview Jack voice endpoint:

- Endpoint: `https://preview.tts.speechmatics.com/generate/jack`
- Auth: `Authorization: Bearer <SPEECHMATICS_API_KEY>`
- Output: streamed PCM (`output_format=pcm_16000` by default)

## Required Params

- `api_key` or `key`

## Optional Params

- `url` or `endpoint`
- `output_format` (default: `pcm_16000`)

