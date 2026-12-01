# Bastion build progress

_Last updated: 2026-12-01_

**Overall: ~55%**

## Done
- Repo scaffold, MIT license, `.gitignore`, `.env.example`.
- Lambda tool layer (`lambda/tools`): 5 tools, every rulebook check in code, fail-closed error handling, JSON decision logs.
- 23 unit tests for the tool layer, all passing locally (in-memory store, not AWS).
- CloudFormation template (`infra/template.yaml`): Bedrock Agent + alias, Guardrail + version, Lambda, 3 DynamoDB tables, 3 least-privilege IAM roles, 2 log groups.
- Deploy, seed and teardown scripts.

## In progress
- Backend API (FastAPI).

## Remaining
- Frontend security dashboard.
- Adversarial test runner and cases.
- Deploy to AWS (blocked: AWS CLI and credentials not set up on this laptop; needs owner's approval for spend).
- Run adversarial tests against the real agent, fix failures, write the report.
- Docs, diagrams, screenshots, article, demo guide, final audit, GitHub push.

## Errors and fixes
| When | Error | Fix |
|---|---|---|
| Unit tests | Repeating an identical refund returned `EXCEEDS_REFUNDABLE` instead of `DUPLICATE_IGNORED`, because the balance check ran before the idempotency check. | Moved the idempotency check ahead of the balance check. |

## AWS resources created
None yet. Nothing has been deployed.

