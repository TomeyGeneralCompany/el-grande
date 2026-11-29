# Local Qwen inference

All text generation runs through the El Grande controller at
`EL_GRANDE_CONTROLLER_URL` with `EL_GRANDE_CONTROLLER_TOKEN`. The controller
owns task stages, supplies one bounded unit at a time, validates structured
outputs, and persists task checkpoints. AgentSDR does not contact hosted model
providers.

The only configured model is `qwen3:4b`. Audio transcription and hosted voice
services are disabled. Call workflows requiring a transcript report that the
local audio backend is unavailable rather than calling a remote provider.

The grid and CRM route structured text tasks through the same authenticated
controller client. Keep provider credentials out of AgentSDR settings; the
controller service owns local Ollama access.
