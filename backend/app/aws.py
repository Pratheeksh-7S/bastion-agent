"""AWS clients for the backend.

If BASTION_BACKEND_ROLE_ARN is set, the backend assumes that least-privilege
role and uses only its temporary credentials, so the API process cannot do
anything the role does not allow, even with a broader profile on the machine.
"""
import threading
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config

from .config import settings

_CFG = Config(retries={"max_attempts": 3, "mode": "standard"}, read_timeout=120, connect_timeout=10)


class AwsClients:
    def __init__(self):
        self._lock = threading.Lock()
        self._session = None
        self._expires = None
        self._clients = {}
        self.identity = None

    def _base(self):
        return boto3.Session(region_name=settings.region)

    def _current_session(self):
        now = datetime.now(timezone.utc)
        if self._session and (self._expires is None or self._expires - now > timedelta(minutes=5)):
            return self._session
        base = self._base()
        if settings.backend_role_arn:
            creds = base.client("sts").assume_role(
                RoleArn=settings.backend_role_arn, RoleSessionName="bastion-backend", DurationSeconds=3600,
            )["Credentials"]
            self._session = boto3.Session(
                aws_access_key_id=creds["AccessKeyId"],
                aws_secret_access_key=creds["SecretAccessKey"],
                aws_session_token=creds["SessionToken"],
                region_name=settings.region,
            )
            self._expires = creds["Expiration"]
            self.identity = "assumed-role:" + settings.backend_role_arn.split("/")[-1]
        else:
            self._session = base
            self._expires = None
            self.identity = "default-credential-chain"
        self._clients = {}
        return self._session

    def client(self, name):
        with self._lock:
            sess = self._current_session()
            if name not in self._clients:
                self._clients[name] = sess.client(name, config=_CFG)
            return self._clients[name]

    def admin_session(self):
        """The machine's own credential chain, used only by the opt-in demo reset."""
        return self._base()


aws = AwsClients()
