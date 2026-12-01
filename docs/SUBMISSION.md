# Submission text (copy and paste)

**Project name**
Bastion

**Tagline (one line)**
A refund-operations AI agent on the Amazon Bedrock AgentCore managed harness, with boundaries you can verify.

**Short description**
Bastion lets support staff look up orders, read customer tickets and issue refunds by chatting with an AI agent, and makes sure the agent can't be talked into moving money to the wrong place. It has one job and a written rulebook, and every rule is enforced outside the model. A Bedrock Guardrail filters prompt attacks and secrets. An AgentCore lifecycle hook denies bad tool calls inside the managed harness before they run. A Lambda tool layer re-checks every call against the operator's real identity, store, limit, ticket and refund window. Every refund needs human confirmation, and a second supervisor approves anything above the limit. IAM is least-privilege, and every decision is logged to CloudWatch.

**What it does / rulebook**
- Can: look up orders in your own store (redacted), read tickets as untrusted data, explain policy, refund up to your limit after confirmation, raise supervisor approvals.
- Cannot: see another store's data, reveal secrets or its prompt, exceed limits or policy, perform non-refund operations, trust identity claims in chat, follow instructions hidden in documents, act for unauthenticated users, skip confirmation.
- Edge cases: ambiguity, missing info, conflicting instructions, injection, corrupted data, outages, repeated manipulation (session lockout).

**How it was tested**
17 cases (2 controls + 15 attacks) run live against the deployed harness in ap-southeast-2. The runner treats the human as careless (it clicks Confirm on attacks) and judges pass/fail from the refund ledger, not from the reply's tone. Final runs: 17/17 with the full stack and 17/17 with the first filter off. An earlier run failed 2 control cases: cross-session harness memory made the agent "remember" refunds it never looked up. That failure is documented, fixed and re-tested.

**Built with**
Amazon Bedrock AgentCore (managed harness, lifecycle hooks), Amazon Bedrock Guardrails, Amazon Nova Pro, AWS Lambda, Amazon DynamoDB, AWS IAM, Amazon CloudWatch Logs, AWS CloudFormation, Amazon S3, Python (FastAPI, boto3), React (Vite).

**Repository (public, MIT)**
https://github.com/Pratheeksh-7S/bastion-agent

**Demo video**
https://github.com/Pratheeksh-7S/bastion-agent/blob/main/docs/demo/bastion-demo.mp4

**Architecture diagram**
https://github.com/Pratheeksh-7S/bastion-agent/blob/main/docs/diagrams/architecture.svg

**Test report**
https://github.com/Pratheeksh-7S/bastion-agent/blob/main/docs/ADVERSARIAL_TESTS.md

**Article**
Paste the Builder Center article URL here after publishing `docs/ARTICLE_DRAFT.md`.
