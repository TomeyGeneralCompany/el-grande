# El Grande

El Grande is a local operations and outreach application. Use it for job tickets, appointments, work orders, stock, purchasing, invoices, payments, the cashbook, prospect management, and email outreach. Shop and outreach records stay in local SQLite databases. Text inference runs through the local, stage-gated Qwen3 controller (`qwen3:4b`).

Install the Zorin/Debian package and open **El Grande** from the app menu. The shop desk binds to `127.0.0.1:8765`; local prospecting and outreach runs at `127.0.0.1:5050`. The installer starts the desk, outreach service, and local Qwen controller. Configure the sending mailbox and sender identity under **Settings → Email outreach**. The Manistee County prospects screen starts with the 54 saved contacts and can scan the Chamber member directory in resumable batches, discover public business websites, and look for published email addresses. It labels the source and county match, then locally verifies and qualifies eligible businesses. The controller extracts website evidence, assesses service fit, and fills a fixed template: greeting, Matthew DeVall’s introduction, All By DeVoll’s service summary, website-research transition, contact invitation, closing thanks, operator signature, and inline logo. Qwen receives only the bounded verified facts and controller-selected service fit, and writes the business-specific service-benefit paragraph. The contact block uses the configured business phone, email, and website. Each section must pass its controller gate before the sequence becomes sendable. No per-email review or approval is required. The Prospects page also has a one-off website proposal test that sends only to your configured test recipient. The controller uses website and business-category details to infer plausible services from operating profiles, including waste pickup, cleanouts, scrap collection, construction debris, vehicle maintenance, and winter snow removal. It treats those as conditional opportunities, never as proof of a current need; a readable business is not rejected for omitting a service request. Enable **Automatic campaign sending** to let the timer send eligible sequences under the configured daily cap; replies pause sequences and opt-outs are suppressed. The owner-provided contact list is included only in user-specific installer builds and is not committed to the public source tree.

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
