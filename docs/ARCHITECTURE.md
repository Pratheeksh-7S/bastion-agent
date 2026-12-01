# Bastion architecture

![Architecture](diagrams/architecture.svg)

## Request path

```mermaid
flowchart LR
    U[Operator] --> F[React dashboard]
    F -->|JWT| B[FastAPI backend]
    B -->|InvokeAgent + sessionAttributes| A[Bedrock Agent]
    A <--> G[Bedrock Guardrail]
    A -->|function call| L[Tool Lambda]
    L --> D[(DynamoDB)]
    L --> CW[CloudWatch Logs]
    B --> CW
    A -.->|returnControl: confirm?| F
    classDef p fill:#052e1f,stroke:#34d399,color:#d1fae5
    classDef h fill:#2a1440,stroke:#c084fc,color:#f3e8ff
    classDef d fill:#082f49,stroke:#38bdf8,color:#e0f2fe
    class B,G,L p
    class F h
    class CW d
```

1. **Sign in.** The operator signs in; the backend issues a 1-hour HS256 token carrying operator, role and store. On each call it re-checks the token against the operator directory, so a tampered role is rejected.
2. **Screen.** The backend normalizes the text (NFKC, strips control and zero-width characters), enforces a 2,000-character limit, and scores it against injection patterns. In `block` mode a high score stops the request before it costs a model call. In `flag` mode it is only logged, which lets us test the other layers on their own.
3. **Invoke.** The backend calls `InvokeAgent` on the `live` alias, putting the operator's identity into `sessionState.sessionAttributes`. The model can read those attributes but cannot change them.
4. **Guardrail.** The Bedrock Guardrail attached to the agent checks the input (prompt attacks, denied topics, harmful content) and the final answer (card numbers, AWS keys, passwords, override-code regex).
5. **Tools.** The agent can call five functions in one action group. The Lambda behind them authorizes **every** call using `sessionAttributes`: store scope, role limit, ticket binding, refund window, remaining balance, parameter formats and idempotency. It returns only redacted views of data.
6. **Human confirmation.** `issue_refund` has `RequireConfirmation: ENABLED`. Bedrock pauses and returns control to the backend, which stores the exact parameters server-side and shows them to the operator. Only a confirm from the owning operator resumes the call. The Lambda still runs all its checks afterwards.
7. **Second person.** Above the operator's limit, the Lambda only records `PENDING_SUPERVISOR_APPROVAL`. A different supervisor approves through a separate API path that invokes the Lambda directly (never through the agent), and the Lambda checks role, store and self-approval.
8. **Output.** The backend scans the reply and redacts override codes, Luhn-valid card numbers, AWS keys and private keys before anything reaches the browser.
9. **Audit.** Every turn, tool decision, guardrail intervention, confirmation and approval is appended to a JSONL file and shipped to the `/bastion/audit` CloudWatch log group. The Lambda writes its own JSON decision lines to `/aws/lambda/bastion-tools`.

## AWS resources (all in `infra/template.yaml`)

| Resource | Purpose | Least-privilege notes |
|---|---|---|
| `AWS::Bedrock::Agent` `bastion-refund-agent` | Orchestration with a single action group | Agent role can invoke **one** model (and its inference profile) and apply **its own** guardrail; trust policy is limited to agents in this account and region |
| `AWS::Bedrock::AgentAlias` `live` | Stable endpoint for the backend | Backend role can invoke only aliases of this agent |
| `AWS::Bedrock::Guardrail` + version | Prompt-attack, topics, PII and regex filters | Versioned, so the agent uses an immutable policy |
| `AWS::Lambda::Function` `bastion-tools` | Tool layer and rulebook enforcement | Resource policy allows only this agent (`SourceArn`) to invoke it |
| `AWS::DynamoDB::Table` ×3 | Orders (with `customer-index`), tickets, refunds | Lambda role: Get/Query/Put/Update only; explicit **Deny** on Scan, DeleteItem, BatchWriteItem, PartiQL, table changes; updates on orders limited to `refunded_amount` |
| `AWS::Logs::LogGroup` ×2 | Lambda decisions and backend audit | 30-day retention |
| `AWS::IAM::Role` `bastion-backend-role` | Assumed by the API at runtime | `InvokeAgent` on this agent, read agent/guardrail status, invoke the tool Lambda (approval path), read the refund ledger, write the audit log. Nothing else |

The artifact S3 bucket that holds the Lambda zip is created by `scripts/deploy.py` with all public access blocked and default encryption.

## Why this shape

- **The model is treated as untrusted.** It is very good at understanding requests and very bad at being a security boundary. So it chooses which tool to call, and the Lambda decides whether the call is allowed.
- **Secrets never reach the model.** The best way to stop a leak is to make sure there is nothing to leak. The Guardrail and the output filter are backstops.
- **Layers are independently testable.** The input screen can be switched to `flag` mode, so the adversarial suite can prove the Guardrail and tool layer hold on their own.
- **Managed where it matters.** Orchestration, guardrails and user confirmation are Bedrock-managed features rather than custom code, so they are configured declaratively and audited by AWS.
