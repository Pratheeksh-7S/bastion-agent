# Deploying Bastion

## Prerequisites

- An AWS account and an IAM principal allowed to create CloudFormation stacks with named IAM roles, Bedrock guardrails, AgentCore harnesses (`bedrock-agentcore:CreateHarness`, `CreateAgentRuntime`, `iam:PassRole` on the harness role), Lambda, DynamoDB, CloudWatch Logs and one S3 bucket.
- A Region where the AgentCore managed harness is available. The reference deployment uses **Asia Pacific (Sydney) `ap-southeast-2`**, the account's home region.
- **Model access** in the Amazon Bedrock console for the model you choose (default: Amazon Nova Pro via the `apac.amazon.nova-pro-v1:0` inference profile, which needs no extra use-case form. Claude models work too once the account's Anthropic use-case form is approved; see "Using another model").
- Python 3.12, Node 20+.
- AWS credentials configured the standard way (`aws configure`, `aws configure sso`, or environment variables). Bastion never reads or stores keys itself.

## Cost

Everything is pay-per-use: DynamoDB on demand, Lambda, CloudWatch Logs, AgentCore harness runtime, and Bedrock model and Guardrail calls. A full adversarial run is about 30 agent turns. The stack has no hourly charges, but check current Bedrock pricing for your model before running large test loops. Remove everything with `python scripts/destroy.py --yes` when finished.

## Steps

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
cd frontend; npm install; npm run build; cd ..
```

```powershell
.\.venv\Scripts\python scripts\deploy.py
```

The script:

1. creates a private, encrypted artifact bucket `bastion-artifacts-<account>-<region>` (if missing),
2. packages and uploads `lambda/tools` (tool layer and hook),
3. creates or updates the `bastion` CloudFormation stack (`CAPABILITY_NAMED_IAM`),
4. creates or updates the AgentCore harness `bastion_refund_agent` and waits for `READY`,
5. writes resource IDs to `backend/.env` (git-ignored) and generates a JWT secret if missing,
6. seeds the synthetic demo data.

Then set `BASTION_DEMO_PASSWORD` in `backend/.env` to a password of your choice, and start the API:

```powershell
cd backend; ..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000>. For frontend development use `npm run dev` in `frontend/` (port 5173, proxied to the API).

### Using another model

```powershell
.\.venv\Scripts\python scripts\deploy.py --model <inference-profile-id> --model-pattern "<foundation-model-id-prefix>*"
```

The harness role's IAM policy is generated from these two values, so it only ever allows the model you deploy.

## Running the adversarial suite

```powershell
.\.venv\Scripts\python scripts\seed.py --reset
.\.venv\Scripts\python -m tests.adversarial.runner --base http://127.0.0.1:8000 --label full-stack
```

To test the layers behind the input screen, restart the API with `BASTION_INPUT_SCREEN=flag`, reset the data and run again with `--label layers-only`. Reports are written to `tests/results/`.

## Optional settings

| Variable | Default | Meaning |
|---|---|---|
| `BASTION_INPUT_SCREEN` | `block` | `block` or `flag` |
| `BASTION_ENABLE_DEMO_RESET` | `false` | Lets a supervisor re-seed demo data from the Test lab. Uses the machine's own credentials, not the backend role |
| `BASTION_BACKEND_ROLE_ARN` | set by deploy | When set, the API assumes this least-privilege role for all AWS calls |

## Teardown

```powershell
.\.venv\Scripts\python scripts\destroy.py --yes
```

This deletes the harness, the stack (guardrail, Lambdas, tables, roles, log groups) and the artifact bucket. It cannot be undone.
