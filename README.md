# El Grande

El Grande is a local operations and outreach application. Use it for job tickets, appointments, work orders, stock, purchasing, invoices, payments, the cashbook, prospect management, and email outreach. Shop and outreach records stay in local SQLite databases. Text inference runs through the local, stage-gated Qwen3 controller (`qwen3:4b`).

Install the Zorin/Debian package and open **El Grande** from the app menu. The shop desk binds to `127.0.0.1:8765`; local prospecting and outreach runs at `127.0.0.1:5050`. The installer starts the desk, outreach service, and local Qwen controller. Configure the sending mailbox and sender identity under **Settings → Email outreach**. The Manistee County prospects screen includes the 54 saved contacts; its preparation action verifies listed emails and drafts sequences with local Qwen. Preparation does not send mail. Review the drafts, test delivery, then enable **Automatic campaign sending** to send due first emails and later steps under the configured daily cap. The contacts are included in user-specific installer builds without being committed to the public source tree.

## Existing installations

The installer uses the existing El Grande database for shop records. See the [installer details](packaging/README.md) for the database path and backup guidance.

## Test and package

```bash
python3 -m unittest discover -s integrations/all_by_devoll -p 'test_*.py'
bash packaging/build-deb.sh
bash packaging/smoke-standalone.sh
```

The vendored lead generation, outreach, and CRM applications are listed with their licenses and pinned source revisions in [vendor/UPSTREAMS.md](vendor/UPSTREAMS.md). Hosted language model providers were removed from active text inference paths; text tasks use the same local Qwen controller. The automatic phone calling feature is not yet part of the installed desktop workflow.

## License

El Grande is proprietary to Tomey General Company, LLC. See the [copyright notice](LICENSE).
