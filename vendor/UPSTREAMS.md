# Vendored application sources

This MIT-licensed project is included as a source snapshot and modified locally to use El Grande's authenticated Qwen controller.

| Project | Source | Snapshot revision | License |
|---|---|---|---|
| OutLead | <https://github.com/hamzawork903/OutLead> | `7e4049fbe31fc538b42ec4d0b38058219f484c43` | MIT |

The original copyright and license files are retained in the project directory. `vendor/*` carries the local patches and is not a Git submodule.

All text inference runs through `integrations/all_by_devoll/qwen_controller.py` using local Ollama model `qwen3:4b`.
