# El Grande

El Grande is a local operations and outreach application. Use it for job tickets, appointments, work orders, stock, purchasing, invoices, payments, the cashbook, prospect management, and email outreach. Shop and outreach records stay in local SQLite databases. Text inference runs through the local, stage-gated Qwen3 controller (`qwen3:4b`).

Install the Zorin/Debian package and open **El Grande** from the app menu. The shop desk binds to `127.0.0.1:8765`; local prospecting and outreach runs at `127.0.0.1:5050`. The installer starts the desk, outreach service, and local Qwen controller. Configure the sending mailbox and sender identity under **Settings → Email outreach**. The Manistee County prospects screen starts with the 54 saved contacts and can scan the Chamber member directory in resumable batches, discover public business websites, and look for published email addresses. It labels the source and county match, then locally verifies and qualifies eligible businesses. The controller extracts website evidence, assesses service fit, and fills a fixed template: greeting, Matthew DeVall’s introduction, All By DeVoll’s service summary, website-research transition, contact invitation, closing thanks, operator signature, and inline logo. Qwen receives only the bounded verified facts and controller-selected service recommendations, and writes the business-specific service-benefit paragraph. The contact block uses the configured business phone, email, and website. Each section must pass its controller gate before the sequence becomes sendable. No per-email review or approval is required. The Prospects page includes a website preview tool: enter a business name, category, and public website to run the same research and local-Qwen stages, then inspect all three final emails, evidence, service fits, and gate results. The preview does not send email, save a prospect, enter a campaign queue, or require SMTP credentials. A manually dispatched **El Grande Qwen email preview** workflow in GitHub Actions accepts the same inputs and writes the preview into that run’s Summary; it runs on the El Grande laptop’s self-hosted runner and uses its local Qwen controller. Register that laptop as a self-hosted runner for this repository and keep it online to use the GitHub workflow. The controller uses website and business-category details to infer plausible services from operating profiles, including waste pickup, cleanouts, scrap collection, construction debris, vehicle maintenance, and winter snow removal. It treats those as conditional opportunities, never as proof of a current need; a readable business is not rejected for omitting a service request. Enable **Automatic campaign sending** to let the timer send eligible sequences under the configured daily cap; replies pause sequences and opt-outs are suppressed. The owner-provided contact list is included only in user-specific installer builds and is not committed to the public source tree.

## Existing installations

The installer uses the existing El Grande database for shop records. See the [installer details](packaging/README.md) for the database path and backup guidance.

## Test and package

```bash
python3 -m unittest discover -s integrations/all_by_devoll -p 'test_*.py'
bash packaging/build-deb.sh
bash packaging/smoke-standalone.sh
```

All shop operations, prospecting, email outreach, and live Power Dialer modules in this repository are proprietary source code owned by Tomey General Company, LLC (`integrations/all_by_devoll/` and `outreach/`). Hosted language model providers are not used in active text inference paths; text tasks run through the local Qwen controller. Outbound calling is available via the built-in Power Dialer live phone bridge when configured under **Settings → Power Dialer**.

## License

El Grande is proprietary to Tomey General Company, LLC. See the [copyright notice](LICENSE).
