# Bastion build progress

_Last updated: 2026-12-01_

**Overall: ~95%** (deployed, tested live, documented, demo recorded; only publishing the article and submitting remain)

## Done
- Repo scaffold, MIT license, `.gitignore`, `.gitattributes`, `.env.example`, `requirements.txt`.
- **Agent platform: AgentCore managed harness** (re-platformed from Bedrock Agents Classic, which is closed to new customers since 30 July 2026).
- Lambda tool layer (`lambda/tools/handler.py`): 5 tools, every rulebook check in code, fail-closed, JSON decision logs.
- Harness lifecycle hook (`lambda/tools/hook.py`): denies bad tool calls inside the harness before they run.
- CloudFormation (`infra/template.yaml`): Guardrail + version, hook and tool Lambdas, 4 DynamoDB tables, 4 least-privilege IAM roles, 3 log groups. `cfn-lint` clean.
- Harness creation script (`scripts/harness.py`), deploy, seed and teardown scripts.
- FastAPI backend: JWT auth, session ownership, rate limit, lockout, input screening, harness loop with inline tools and server-side refund confirmation, output redaction, audit trail (JSONL + CloudWatch), approvals, test console API.
- React security dashboard: login, overview, agent console with confirmation dialog, rulebook, security monitor, activity, adversarial lab, refund ledger. Builds and runs locally.
- 55 unit tests (hook, tool layer, harness client loop, backend), all passing locally. None of them touch AWS.
- Adversarial suite: 17 live cases (2 controls + 15 attacks) and a runner that judges by ledger state and reply content.
- Docs: README, ARCHITECTURE (+ SVG diagram), SECURITY_RULEBOOK, THREAT_MODEL, ADVERSARIAL_TESTS (live results), BUILD_PROCESS, DEPLOYMENT, DEMO_GUIDE, ARTICLE_DRAFT.
- **Deployed** to AWS `ap-southeast-2` and **tested live**: 4 adversarial runs (final: 17/17 full stack, 17/17 layers-only). Failures found, fixed and re-tested.
- 13 real screenshots (`docs/screenshots`), CloudWatch evidence exports (`docs/evidence`), 3-minute captioned demo video (`docs/demo/bastion-demo.mp4`).

## Remaining
- Publish the Builder Center article (`docs/ARTICLE_DRAFT.md`): needs the owner.
- Optional: switch to Claude after the account's Anthropic use-case form is approved.

## Errors and fixes
See [docs/BUILD_PROCESS.md](docs/BUILD_PROCESS.md#6-failures-and-fixes-so-far).

## AWS resources created (account 2657…, ap-southeast-2)
- CloudFormation stack `bastion`: Guardrail `bastion-guardrail` (+ version 1), Lambdas `bastion-tools` and `bastion-hook`, DynamoDB tables `bastion-orders`, `bastion-tickets`, `bastion-refunds`, `bastion-sessions`, IAM roles `bastion-tools-role`, `bastion-hook-role`, `bastion-harness-role`, `bastion-backend-role`, log groups `/aws/lambda/bastion-tools`, `/aws/lambda/bastion-hook`, `/bastion/audit`.
- AgentCore harness `bastion_refund_agent` (and its managed memory).
- S3 bucket `bastion-artifacts-<account>-ap-southeast-2` (private, encrypted).
- Remove everything with `python scripts/destroy.py --yes`.
