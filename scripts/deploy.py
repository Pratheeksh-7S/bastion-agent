"""Deploy (or update) the Bastion stack.

    python scripts/deploy.py [--model us.amazon.nova-pro-v1:0 --base-model amazon.nova-pro-v1:0]

Steps: package the Lambda, upload it to a private artifact bucket, create or
update the CloudFormation stack, point the `live` alias at a fresh agent
version, write resource IDs to backend/.env and seed the demo data.
"""
import argparse
import hashlib
import io
import secrets
import subprocess
import sys
import time
import zipfile

from botocore.exceptions import ClientError

from common import ROOT, read_env, session, write_env

STACK = "bastion"


def package_lambda():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ("handler.py", "policy.py", "store.py"):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            zf.writestr(info, (ROOT / "lambda" / "tools" / name).read_bytes())
    data = buf.getvalue()
    return data, hashlib.sha256(data).hexdigest()[:16]


def ensure_bucket(s3, name, region):
    try:
        s3.head_bucket(Bucket=name)
        return
    except ClientError:
        pass
    kwargs = {"Bucket": name}
    if region != "us-east-1":
        kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
    s3.create_bucket(**kwargs)
    s3.put_public_access_block(
        Bucket=name,
        PublicAccessBlockConfiguration={k: True for k in (
            "BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")},
    )
    s3.put_bucket_encryption(
        Bucket=name,
        ServerSideEncryptionConfiguration={"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]},
    )
    print(f"created private artifact bucket {name}")


def deploy_stack(cfn, params):
    template = (ROOT / "infra" / "template.yaml").read_text(encoding="utf-8")
    cf_params = [{"ParameterKey": k, "ParameterValue": v} for k, v in params.items()]
    try:
        cfn.describe_stacks(StackName=STACK)
        exists = True
    except ClientError:
        exists = False
    try:
        if exists:
            cfn.update_stack(StackName=STACK, TemplateBody=template, Parameters=cf_params,
                             Capabilities=["CAPABILITY_NAMED_IAM"])
            waiter = "stack_update_complete"
        else:
            cfn.create_stack(StackName=STACK, TemplateBody=template, Parameters=cf_params,
                             Capabilities=["CAPABILITY_NAMED_IAM"], OnFailure="ROLLBACK",
                             Tags=[{"Key": "project", "Value": "bastion"}])
            waiter = "stack_create_complete"
    except ClientError as exc:
        if "No updates are to be performed" in str(exc):
            print("stack already up to date")
            return
        raise
    print(f"waiting for {waiter} ...")
    try:
        cfn.get_waiter(waiter).wait(StackName=STACK, WaiterConfig={"Delay": 15, "MaxAttempts": 120})
    except Exception:
        events = cfn.describe_stack_events(StackName=STACK)["StackEvents"]
        for e in events[:25]:
            if "FAILED" in e["ResourceStatus"]:
                print(f"  {e['LogicalResourceId']}: {e['ResourceStatus']} - {e.get('ResourceStatusReason')}")
        raise


def refresh_alias(agent_client, agent_id, alias_id):
    """Prepare the draft and move the `live` alias to a new immutable version."""
    agent_client.prepare_agent(agentId=agent_id)
    for _ in range(40):
        status = agent_client.get_agent(agentId=agent_id)["agent"]["agentStatus"]
        if status == "PREPARED":
            break
        time.sleep(3)
    agent_client.update_agent_alias(agentId=agent_id, agentAliasId=alias_id, agentAliasName="live",
                                    description="Bastion live alias")
    for _ in range(40):
        alias = agent_client.get_agent_alias(agentId=agent_id, agentAliasId=alias_id)["agentAlias"]
        if alias["agentAliasStatus"] == "PREPARED":
            versions = [r.get("agentVersion") for r in alias.get("routingConfiguration", [])]
            print(f"alias live -> version {versions}")
            return
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="us.amazon.nova-pro-v1:0")
    parser.add_argument("--base-model", default="amazon.nova-pro-v1:0")
    parser.add_argument("--guardrail-revision", default="1")
    parser.add_argument("--skip-seed", action="store_true")
    args = parser.parse_args()

    sess = session()
    region = sess.region_name
    account = sess.client("sts").get_caller_identity()["Account"]
    print(f"deploying to account {account[:4]}******** in {region}")

    bucket = f"bastion-artifacts-{account}-{region}"
    s3 = sess.client("s3")
    ensure_bucket(s3, bucket, region)
    code, digest = package_lambda()
    key = f"lambda/tools-{digest}.zip"
    s3.put_object(Bucket=bucket, Key=key, Body=code)

    instruction = (ROOT / "infra" / "agent_instruction.txt").read_text(encoding="utf-8").strip()
    deploy_stack(sess.client("cloudformation"), {
        "FoundationModel": args.model,
        "BaseModelId": args.base_model,
        "AgentInstruction": instruction,
        "CodeBucket": bucket,
        "CodeKey": key,
        "GuardrailRevision": args.guardrail_revision,
    })

    outputs = {o["OutputKey"]: o["OutputValue"] for o in
               sess.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}
    refresh_alias(sess.client("bedrock-agent"), outputs["AgentId"], outputs["AgentAliasId"])

    existing = read_env()
    write_env({
        "AWS_REGION": region,
        "BASTION_AGENT_ID": outputs["AgentId"],
        "BASTION_AGENT_ALIAS_ID": outputs["AgentAliasId"],
        "BASTION_GUARDRAIL_ID": outputs["GuardrailId"],
        "BASTION_TOOLS_FUNCTION": outputs["ToolsFunctionName"],
        "BASTION_ORDERS_TABLE": outputs["OrdersTable"],
        "BASTION_TICKETS_TABLE": outputs["TicketsTable"],
        "BASTION_REFUNDS_TABLE": outputs["RefundsTable"],
        "BASTION_AUDIT_LOG_GROUP": outputs["AuditLogGroup"],
        "BASTION_TOOLS_LOG_GROUP": outputs["ToolsLogGroup"],
        "BASTION_BACKEND_ROLE_ARN": outputs["BackendRoleArn"],
        "BASTION_JWT_SECRET": existing.get("BASTION_JWT_SECRET") or secrets.token_urlsafe(48),
        "BASTION_ALLOWED_ORIGIN": existing.get("BASTION_ALLOWED_ORIGIN") or "http://localhost:5173",
    })
    print("wrote backend/.env")
    if not read_env().get("BASTION_DEMO_PASSWORD"):
        print("NOTE: set BASTION_DEMO_PASSWORD in backend/.env before starting the backend.")

    if not args.skip_seed:
        subprocess.check_call([sys.executable, str(ROOT / "scripts" / "seed.py")])
    print("done")


if __name__ == "__main__":
    main()
