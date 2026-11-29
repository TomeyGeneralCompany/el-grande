# Vendored application sources

These MIT-licensed projects are included as source snapshots and modified locally to use El Grande's authenticated Qwen controller.

| Project | Source | Snapshot revision | License |
|---|---|---|---|
| AgentSDR | <https://github.com/Kandid-ai/AgentSDR> | `18d2fe788ed27b3cf80c7f10313adc9bcb08ebc2` | MIT |
| Quickly | <https://github.com/AbdelftahZowail/Quickly> | `c4b278652453e110fa2570e06acf3458d08e0313` | MIT |
| OutLead | <https://github.com/hamzawork903/OutLead> | `7e4049fbe31fc538b42ec4d0b38058219f484c43` | MIT |

The original copyright and license files are retained in each project directory. `vendor/*` carries the local patches and is not a Git submodule.

All text inference runs through `integrations/all_by_devoll/qwen_controller.py` using local Ollama model `qwen3:4b`. AgentSDR's hosted voice call features and call transcription are disabled; calls remain human-operated.
