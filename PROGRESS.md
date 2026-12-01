# Bastion build progress

_Last updated: 2026-12-01_

**Overall: ~60%** (everything that can be done without AWS access is done)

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
- Docs: README, ARCHITECTURE (+ SVG diagram), SECURITY_RULEBOOK, THREAT_MODEL, ADVERSARIAL_TESTS (method only), BUILD_PROCESS, DEPLOYMENT, DEMO_GUIDE, ARTICLE_DRAFT.

## Blocked
- **Deploy to AWS.** The AWS CLI and credentials are not set up on this laptop, and creating paid resources needs the owner's approval.

## Remaining (after deploy)
- Deploy, verify the harness, run the adversarial suite in both modes against it.
- Fix any failures, re-test, document.
- Real screenshots of the dashboard and CloudWatch.
- Fill the article's results sections, final audit, GitHub push (needs the owner's approval).

## Errors and fixes
See [docs/BUILD_PROCESS.md](docs/BUILD_PROCESS.md#6-failures-and-fixes-so-far).

## AWS resources created
None yet. Nothing has been deployed.
