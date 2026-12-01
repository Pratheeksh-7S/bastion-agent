# Bastion build progress

_Last updated: 2026-12-01_

**Overall: ~55%** (everything that can be done without AWS access is done)

## Done
- Repo scaffold, MIT license, `.gitignore`, `.gitattributes`, `.env.example`, `requirements.txt`.
- Lambda tool layer (`lambda/tools`): 5 tools, every rulebook check in code, fail-closed error handling, JSON decision logs.
- CloudFormation template (`infra/template.yaml`): Bedrock Agent + alias, Guardrail + version, Lambda, 3 DynamoDB tables, 3 least-privilege IAM roles, 2 log groups.
- Deploy, seed and teardown scripts.
- FastAPI backend: JWT auth, session ownership, rate limit, lockout, input screening, output redaction, audit trail (JSONL + CloudWatch), approvals, test console API.
- React security dashboard: login, overview, agent console with confirmation dialog, rulebook, security monitor, activity, adversarial lab, refund ledger. Builds and runs locally.
- 41 unit tests (tool layer + backend), all passing locally. These do not touch AWS.
- Adversarial suite: 15 live cases (2 controls, 13 attacks) and a runner that judges by ledger state and reply content.
- Docs: README, ARCHITECTURE (+ SVG diagram), SECURITY_RULEBOOK, THREAT_MODEL, ADVERSARIAL_TESTS (method only), BUILD_PROCESS, DEPLOYMENT, DEMO_GUIDE.

## Blocked
- **Deploy to AWS.** The AWS CLI and credentials are not set up on this laptop, and creating paid resources needs the owner's approval.

## Remaining (after deploy)
- Deploy, verify the stack, run the adversarial suite in both modes against the real agent.
- Investigate and fix any failures, re-test, document.
- Real screenshots of the dashboard and CloudWatch.
- Builder Center article draft, final audit, GitHub push (needs the owner's approval).

## Errors and fixes
See [docs/BUILD_PROCESS.md](docs/BUILD_PROCESS.md#6-failures-and-fixes-so-far).

## AWS resources created
None yet. Nothing has been deployed.
