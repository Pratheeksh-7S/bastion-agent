"""Deploy (or update) Bastion.

    python scripts/deploy.py [--model global.anthropic.claude-sonnet-5-5 --model-pattern "anthropic.claude-sonnet-5-5*"]

Steps: package the Lambdas, upload them to a private artifact bucket, create
or update the CloudFormation stack (guardrail, hook + tool Lambdas, tables,
IAM, logs), create or update the AgentCore managed harness, write resource
IDs to backend/.env and seed the demo data.
"""
import argparse
import hashlib
import io
import secrets
import subprocess
import sys
import zipfile

from botocore.exceptions import ClientError

from common import ROOT, read_env, session, write_env
from harness import deploy_harness

STACK = "bastion"
HARNESS_NAME = "bastion_refund_agent"


def package_lambda():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in ("handler.py", "hook.py", "policy.py", "store.py"):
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
        cfn.get_waiter(waiter).wait(StackName=STACK, WaiterConfig={"Delay": 10, "MaxAttempts": 180})
    except Exception:
        for e in cfn.describe_stack_events(StackName=STACK)["StackEvents"][:30]:
            if "FAILED" in e["ResourceStatus"]:
                print(f"  {e['LogicalResourceId']}: {e['ResourceStatus']} - {e.get('ResourceStatusReason')}")
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="global.anthropic.claude-sonnet-5-5")
    parser.add_argument("--model-pattern", default="anthropic.claude-sonnet-5-5*")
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
    key = f"lambda/bastion-{digest}.zip"
    s3.put_object(Bucket=bucket, Key=key, Body=code)

    cfn = sess.client("cloudformation")
    deploy_stack(cfn, {
        "HarnessName": HARNESS_NAME,
        "ModelId": args.model,
        "ModelArnPattern": args.model_pattern,
        "CodeBucket": bucket,
        "CodeKey": key,
        "GuardrailRevision": args.guardrail_revision,
    })
    outputs = {o["OutputKey"]: o["OutputValue"] for o in cfn.describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]}

    harness_arn, harness_id = deploy_harness(sess, outputs, HARNESS_NAME, args.model)

    existing = read_env()
    write_env({
        "AWS_REGION": region,
        "BASTION_HARNESS_ARN": harness_arn,
        "BASTION_HARNESS_ID": harness_id,
        "BASTION_MODEL_ID": args.model,
        "BASTION_GUARDRAIL_ID": outputs["GuardrailId"],
        "BASTION_GUARDRAIL_VERSION": outputs["GuardrailVersion"],
        "BASTION_TOOLS_FUNCTION": outputs["ToolsFunctionName"],
        "BASTION_ORDERS_TABLE": outputs["OrdersTable"],
        "BASTION_TICKETS_TABLE": outputs["TicketsTable"],
        "BASTION_REFUNDS_TABLE": outputs["RefundsTable"],
        "BASTION_SESSIONS_TABLE": outputs["SessionsTable"],
        "BASTION_AUDIT_LOG_GROUP": outputs["AuditLogGroup"],
        "BASTION_TOOLS_LOG_GROUP": outputs["ToolsLogGroup"],
        "BASTION_HOOK_LOG_GROUP": outputs["HookLogGroup"],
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
