"""Delete every AWS resource Bastion created (stack + artifact bucket).

    python scripts/destroy.py --yes

This is irreversible: it deletes the harness, the DynamoDB tables, the
guardrail, the Lambdas, the IAM roles, the log groups and the artifact bucket.
"""
import argparse

from common import session


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--yes", action="store_true", help="confirm deletion")
    args = parser.parse_args()
    if not args.yes:
        raise SystemExit("Refusing to delete without --yes.")
    sess = session()
    account = sess.client("sts").get_caller_identity()["Account"]
    ctl = sess.client("bedrock-agentcore-control")
    for h in ctl.list_harnesses().get("harnesses", []):
        if h.get("harnessName") == "bastion_refund_agent":
            ctl.delete_harness(harnessId=h["harnessId"])
            print("deleted harness bastion_refund_agent")
    cfn = sess.client("cloudformation")
    cfn.delete_stack(StackName="bastion")
    print("deleting stack bastion ...")
    cfn.get_waiter("stack_delete_complete").wait(StackName="bastion")
    bucket = sess.resource("s3").Bucket(f"bastion-artifacts-{account}-{sess.region_name}")
    try:
        bucket.objects.all().delete()
        bucket.delete()
        print("deleted artifact bucket")
    except Exception as exc:  # bucket may already be gone
        print(f"artifact bucket: {exc}")


if __name__ == "__main__":
    main()
