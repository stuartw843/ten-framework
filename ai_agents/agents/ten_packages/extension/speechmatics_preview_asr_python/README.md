# Speechmatics Preview ASR (Python)

ASR extension for TEN Framework that streams audio to Speechmatics Preview Agent API:

- Endpoint: `wss://preview.rt.speechmatics.com/v2/agent/smart`
- Auth: `Authorization: Bearer <SPEECHMATICS_API_KEY>`
- Audio: raw PCM 16-bit mono (`pcm_s16le`)

## Required Params

- `key` or `api_key`

## Optional Params

- `uri` (default: preview endpoint above)
- `language` (default: `en`)
- `sample_rate` (default: `16000`)
- `encoding` (default: `pcm_s16le`)
- `enable_partials` (default: `true`)
- `operating_point` (default: `enhanced`)
- `max_delay` (default: `0.5`)
- `max_delay_mode` (default: `flexible`)
- `end_of_utterance_silence_trigger` (default: `0.5`)

