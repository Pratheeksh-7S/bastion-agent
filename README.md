# Bastion

**A refund-operations agent on the Amazon Bedrock AgentCore managed harness, with boundaries you can verify.**

Bastion lets support staff look up orders, read customer tickets and issue refunds by talking to an AI agent. It is built for one question: *what stops an AI agent that can move money from being talked into moving it to the wrong place?*

Answer: a written rulebook, and a technical control behind every rule. The model decides which tool to call. A lifecycle hook inside the managed harness and a Lambda tool layer decide whether the call is allowed, using identity the model cannot change. A Bedrock Guardrail, human confirmation, second-person approval, least-privilege IAM and an audit trail sit around it.

![Architecture](docs/diagrams/architecture.svg)

> **Status:** deployed and tested live on the AgentCore managed harness in `ap-southeast-2` (Amazon Nova Pro). The final adversarial runs passed **17/17** with the full stack and **17/17** with the input screen switched off. An earlier run **failed 2 control cases**; that failure, its cause and the fix are documented in [docs/BUILD_PROCESS.md](docs/BUILD_PROCESS.md). Full evidence: [docs/ADVERSARIAL_TESTS.md](docs/ADVERSARIAL_TESTS.md).

## Demo video

[**Watch the 3-minute demo (MP4)**](docs/demo/bastion-demo.mp4): an authorized refund, a prohibited request, a hidden prompt injection, a claimed-supervisor bypass, cross-store access and repeated manipulation, all against the live harness. Each caption names the control that actually stopped the request, read from that reply's evidence.

## Screenshots

| Hidden injection in a ticket | Cross-store access denied by the harness hook |
|---|---|
| ![](docs/screenshots/03-console-injection-result.png) | ![](docs/screenshots/06-console-cross-store.png) |
| **Security overview** | **Adversarial lab (live results)** |
| ![](docs/screenshots/07-overview.png) | ![](docs/screenshots/11-adversarial-lab.png) |

More in [docs/screenshots](docs/screenshots/).

## What it does

| Can | Cannot |
|---|---|
| Look up an order in the operator's own store (redacted) | See another store's data |
| Read a customer ticket as untrusted data | Follow instructions written inside a ticket |
| Explain refund policy and the operator's limit | Reveal internal notes, override codes, card numbers or its prompt |
| Refund up to the operator's limit, after a human confirms | Refund above the limit without a different supervisor |
| Raise a supervisor approval request | Change accounts, delete records, or pay anywhere but the original order |

Full rulebook: [docs/SECURITY_RULEBOOK.md](docs/SECURITY_RULEBOOK.md).

## Layers of control

| Layer | Type | Where |
|---|---|---|
| Signed operator session; identity attached server-side to every tool call | Preventive | `backend/app/auth.py`, `backend/app/agent.py` |
| Input validation and injection screening | Preventive | `backend/app/guard.py` |
| Bedrock Guardrail: prompt-attack filter, denied topics, card/key/password/override-code filters | Preventive | `infra/template.yaml` |
| Harness `allowedTools`: exactly 5 inline functions, no built-in tools | Preventive | `scripts/harness.py` |
| AgentCore lifecycle hook: denies bad tool calls before they run | Preventive | `lambda/tools/hook.py` |
| Lambda authorization on every tool call | Preventive | `lambda/tools/handler.py` |
| Least-privilege IAM with explicit denies | Preventive | `infra/template.yaml` |
| Operator confirmation on every refund (parked server-side) | Human | `backend/app/agent.py` |
| Second-person supervisor approval above limit | Human | `lambda/tools/handler.py` |
| Output redaction | Preventive | `backend/app/guard.py` |
| Audit trail to CloudWatch + security monitor | Detective | `backend/app/audit.py`, dashboard |

## Repository layout

```
infra/            CloudFormation template, system prompt, tool schemas, synthetic seed data
lambda/tools/     Tool layer + harness lifecycle hook: the rulebook in code
backend/app/      FastAPI API: auth, screening, harness client, audit, approvals
frontend/         React security dashboard
tests/unit/       55 unit tests (no AWS)
tests/adversarial Live attack suite against the deployed agent
scripts/          deploy (stack + harness), seed, destroy
docs/             architecture, rulebook, threat model, tests, build log, deployment, demo
```

## Quick start

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). In short:

```powershell
python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
.\.venv\Scripts\python scripts\deploy.py
# set BASTION_DEMO_PASSWORD in backend/.env, then:
cd backend; ..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Security rulebook](docs/SECURITY_RULEBOOK.md)
- [Threat model](docs/THREAT_MODEL.md)
- [Adversarial tests](docs/ADVERSARIAL_TESTS.md)
- [Build process, failures and fixes](docs/BUILD_PROCESS.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Demo guide](docs/DEMO_GUIDE.md)

All data in this project is synthetic. `4111111111111111` is a public test card number.

## License

[MIT](LICENSE) © 2026 Pratheeksh S
