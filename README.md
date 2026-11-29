# El Grande

El Grande is the local shop desk for All by Devoll. Use it for job tickets, customer appointments, work orders, stock, purchase orders, receiving, PDF invoices, payments, and the cashbook. The desk runs in Python and stores shop records in one SQLite database. Its text inference runs only through the local, stage-gated Qwen3 controller (`qwen3:4b`).

Install the Zorin/Debian package and open **El Grande — All by Devoll** from the app menu. The desk binds to `127.0.0.1:8765` by default. Local estimates require Ollama and the `qwen3:4b` model. The installer creates a private shared controller token and starts both local services. Optional email intake, owner reports, and bank feeds remain configured separately in shop settings.

## Existing installations

The installer uses the existing El Grande database for shop records. See the [installer details](packaging/README.md) for the database path and backup guidance.

## Test and package

```bash
python3 -m unittest discover -s integrations/all_by_devoll -p 'test_*.py'
bash packaging/build-deb.sh
bash packaging/smoke-standalone.sh
```

The vendored lead generation, outreach, and CRM applications are listed with their licenses and pinned source revisions in [vendor/UPSTREAMS.md](vendor/UPSTREAMS.md). Hosted language model providers and voice AI callers were removed from their active inference paths; text tasks use the same local Qwen controller.

## License

El Grande is proprietary to Tomey General Company, LLC. See the [copyright notice](LICENSE).
