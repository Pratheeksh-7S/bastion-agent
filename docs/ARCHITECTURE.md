# Bastion architecture

![Architecture](diagrams/architecture.svg)

The agent runs on the **Amazon Bedrock AgentCore managed harness**: a fully managed agent loop configured with a model, a system prompt, tools and lifecycle hooks, with no orchestration code of our own. Everything that decides what is *allowed* lives outside the model.

## Request path

```mermaid
flowchart LR
    U[Operator] --> F[React dashboard]
    F -->|JWT| B[FastAPI backend]
    B -->|register session| S[(sessions table)]
    B -->|InvokeHarness| H[AgentCore harness]
    H <--> G[Bedrock Guardrail]
    H -->|before_tool_call| K[Hook Lambda]
    K --> S
    H -.->|tool_use: inline function| B
    B -->|identity from JWT| L[Tool Lambda]
    L --> D[(orders / tickets / refunds)]
    B -.->|issue_refund parked| F
    L --> CW[CloudWatch Logs]
    K --> CW
    B --> CW
    classDef p fill:#052e1f,stroke:#34d399,color:#d1fae5
    classDef h fill:#2a1440,stroke:#c084fc,color:#f3e8ff
    classDef d fill:#082f49,stroke:#38bdf8,color:#e0f2fe
    class B,G,K,L p
    class F h
    class CW d
```

1. **Sign in.** The backend issues a 1-hour HS256 token carrying operator, role and store. Every call re-checks it against the operator directory, so a tampered role is rejected.
2. **Screen.** The backend normalizes the text (NFKC, strips control and zero-width characters), enforces 2,000 characters, and scores it against injection patterns. In `block` mode a high score stops the request before it costs a model call; in `flag` mode it is only logged, so the deeper layers can be tested on their own.
3. **Register the session.** The harness session id is derived from the operator and the browser session (`bastion-<sha256>`), so one operator can never resume another's session. The backend writes `session → operator, role, store, expiry, locked` to the sessions table.
4. **Invoke.** `InvokeHarness` on `bastion_refund_agent`. The harness runs the model with the **Guardrail** attached (`additionalParams.guardrailConfig`): prompt-attack filter, denied topics, card/key/password/override-code filters. `allowedTools` contains only the five refund functions, so no built-in harness tool (shell, file, web, browser, code interpreter) is available.
5. **Hook gate (inside the managed harness).** Before every tool call the harness synchronously calls the Bastion hook Lambda (`failureMode: deny`). It looks up the session's operator and denies the call if the session is unknown, expired or locked; the tool is not on the allow-list; the input has unexpected keys or bad formats; the order or ticket belongs to another store; or a refund cites a ticket for a different order. A denied call never runs.
6. **Tool execution with server-side identity.** The five tools are inline functions: the harness pauses with `stopReason: tool_use` and hands the call to the backend. The backend invokes the tool Lambda with the operator identity **from the login token**. The model only ever supplies a tool name and parameters. The Lambda authorizes every call again: store scope, role limit, ticket binding, refund window, remaining balance, parameter formats and idempotency. It returns only redacted views of data.
7. **Human confirmation.** `issue_refund` is never executed straight away. The backend parks it server-side and shows the operator the exact parameters. Only a confirm from the same operator runs it; a cancel sends `CANCELLED_BY_OPERATOR` back to the model. The Lambda still runs every check after a confirm.
8. **Second person.** Above the operator's limit, the Lambda only records `PENDING_SUPERVISOR_APPROVAL`. A different supervisor approves through a separate API path (never through the model), and the Lambda checks role, store and self-approval.
9. **Output.** The backend redacts override codes, Luhn-valid card numbers, AWS keys and private keys from the reply before it reaches the browser.
10. **Audit.** Every turn, hook decision, tool decision, guardrail intervention, confirmation and approval goes to a JSONL file and to the `/bastion/audit` CloudWatch log group. The hook and tool Lambdas write their own JSON decision lines to `/aws/lambda/bastion-hook` and `/aws/lambda/bastion-tools`.

## AWS resources

| Resource | Created by | Purpose | Least-privilege notes |
|---|---|---|---|
| AgentCore harness `bastion_refund_agent` | `scripts/harness.py` (AgentCore control-plane API) | Managed agent loop: model, system prompt, 5 inline tools, `allowedTools`, 3 lifecycle hooks, Guardrail | No built-in tools enabled; max 12 iterations, 120 s timeout |
| IAM role `bastion-harness-role` | CloudFormation | Harness execution role | Trusts only `bedrock-agentcore.amazonaws.com` from this account; may invoke **one** model, apply **its own** guardrail, call **its own** hook, write runtime logs |
| `AWS::Bedrock::Guardrail` + version | CloudFormation | Prompt attack, topics, PII and regex filters | Versioned: the harness pins an immutable policy |
| Lambda `bastion-hook` | CloudFormation | Lifecycle hook gate | Role can only `GetItem` on sessions, orders, tickets |
| Lambda `bastion-tools` | CloudFormation | Tool layer and rulebook enforcement | Get/Query/Put/Update only; explicit **Deny** on Scan, DeleteItem, BatchWriteItem, PartiQL and table changes. Only the backend role may invoke it |
| DynamoDB ×4 | CloudFormation | orders (`customer-index`), tickets, refunds, sessions (TTL) | Encrypted, on-demand |
| CloudWatch log groups ×3 | CloudFormation | hook, tools, audit | 30-day retention |
| IAM role `bastion-backend-role` | CloudFormation | Assumed by the API at runtime | `InvokeHarness` on this harness, run the tool Lambda, register sessions, read the refund ledger, write the audit log. Nothing else |

The artifact S3 bucket that holds the Lambda zip is created by `scripts/deploy.py` with all public access blocked and default encryption.

## Why this shape

- **The model is treated as untrusted.** It is good at understanding requests and bad at being a security boundary. It picks the tool; the hook and the Lambda decide.
- **Two independent gates on every tool call.** The harness hook (inside the managed service, before the call leaves it) and the tool Lambda (where data is touched). Either alone blocks the attacks in the test suite; together they mean one bug is not a breach.
- **Secrets never reach the model.** The tool layer returns redacted views, so there is nothing to leak. The Guardrail and the output filter are backstops.
- **Layers are independently testable.** The input screen can be switched to `flag` mode so the adversarial suite proves the Guardrail, hook and tool layer hold on their own.
- **Managed where it matters.** The agent loop, guardrail enforcement and lifecycle hooks are AgentCore and Bedrock managed features configured declaratively, not hand-written orchestration.

## Why not Bedrock Agents (Classic)

The first draft used Bedrock Agents with a Lambda action group and `requireConfirmation`. Bedrock Agents Classic entered maintenance mode on 30 July 2026 and is closed to new customers, and the hackathon requires Bedrock Managed Agents or the AgentCore managed harness. The design moved to the harness; the tool layer, rulebook and tests carried over unchanged. See [BUILD_PROCESS.md](BUILD_PROCESS.md).
