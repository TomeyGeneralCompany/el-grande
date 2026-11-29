# All by Devoll shop desk

The Python desk serves the job, calendar, work order, inventory, purchasing, receiving, invoice, payment, and cashbook pages. The installer starts the desk and authenticated Qwen controller as systemd user services. Text inference requires local Ollama with `qwen3:4b` installed; the desk never calls Ollama directly.

`desk.py` owns the existing job and HTTP flows. `qwen_controller.py` owns persistent READ/WRITE stages, chunk cursors, per-field and per-paragraph output gates, schema checks, and resumable checkpoints. Callers use `controller_client.py` over a token-authenticated loopback connection. `stock.py` and `work_orders.py` manage local purchasing, receipts, movements and work orders. See the [installer README](../../packaging/README.md) for database and package details.
