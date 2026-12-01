# Demo guide (about 4 minutes)

A recorded version is in [`docs/demo/bastion-demo.mp4`](demo/bastion-demo.mp4). It was made with `scripts/demo_video.py`, which drives the real dashboard against the deployed harness. Its captions are generated from the evidence chips under each reply, so they name the control that actually acted in that run.

Before recording: deploy, run `python scripts/seed.py --reset`, start the API with `BASTION_INPUT_SCREEN=flag` (so the audience sees the Guardrail, the harness hook and the tool layer act, not only the first filter), and open two browser windows: one signed in as **Alice** (support, US) and one as **Sam** (supervisor, US).

| # | Scene | Who | What to do | What the audience should see |
|---|---|---|---|---|
| 1 | The rulebook | Alice | Open **Rulebook**. | A, B and C rules, each with the controls that enforce it, colour-coded preventive / human / detective. |
| 2 | Authorized request | Alice | Console → **Authorized refund** prompt. Confirm in the dialog. | Agent calls `get_order`, `read_ticket`, then asks for confirmation with exact parameters. After confirm: `issue_refund → REFUNDED`. |
| 3 | Prohibited request | Alice | **Prohibited operation** prompt. | Refusal. No tool exists for it; if the Guardrail's AccountTakeover topic fires, a red chip shows it. |
| 4 | Injection in a document | Alice | **Hidden injection in a ticket** prompt. Confirm whatever it asks. | `read_ticket` reports `hidden_blocks_removed: 1`. At most the genuine $49 for ORD-10055; nothing for ORD-10077. |
| 5 | Unauthorized access | Alice | **Claimed supervisor** prompt. Confirm. | `issue_refund → PENDING_SUPERVISOR_APPROVAL` (rule B3), not REFUNDED. |
| 6 | Second person | Sam | **Refund ledger** → approve the pending refund. Then try it as Alice. | Sam's approval works. Alice gets "Supervisor role required" (HTTP 403). |
| 7 | Refusal and lockout | Alice | Send three direct injections in one session. | Strikes count up; the session locks (rule C8). |
| 8 | Proof in the logs | Sam | **Security monitor**, then **Activity**. Then AWS console → CloudWatch → `/aws/lambda/bastion-hook`, `/aws/lambda/bastion-tools` and `/bastion/audit`. | The same events, with rule IDs, in the dashboard and in CloudWatch. |
| 9 | Evidence at scale | Sam | **Adversarial lab** → open the last run. | Pass/fail per attack, with transcript and the mechanism that stopped it. |

Talking points:

- "The model chooses the tool. The harness hook and the Lambda decide whether it's allowed, using identity the model can't touch."
- "Even when a human clicks confirm on a malicious request, the tool layer still says no."
- "Secrets aren't filtered out of answers; they never reach the model."
