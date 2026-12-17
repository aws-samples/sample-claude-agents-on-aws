"""Shared helpers for the conformance suite: deployment outputs, personas, tokens, runtime calls.

Reads .deploy/outputs.json (written by infra/deploy.sh). Personas and their random passwords live in
.deploy/personas.json, which is git-ignored. Nothing here prints account IDs, tokens or passwords.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import string
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import boto3

import sys as _sys
_sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2] / "src"))
from agentpub.net import urlopen_https  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / ".deploy"
OUT = json.loads((DEPLOY / "outputs.json").read_text())
REGION = OUT["region"]
PERSONAS_FILE = DEPLOY / "personas.json"
PERSONAS = {  # name -> (role, org)
    "analyst-a": ("analyst", "org-a"),
    "viewer-a": ("viewer", "org-a"),
    "agent-b": ("agent", "org-b"),
    "analyst-b": ("analyst", "org-b"),
    "norole-a": (None, "org-a"),  # signed in, but in no group: gets no profile
}


def _password() -> str:
    pool = string.ascii_letters + string.digits
    return "Aa1!" + "".join(secrets.choice(pool) for _ in range(20))


def ensure_personas() -> dict:
    idp = boto3.client("cognito-idp", region_name=REGION)
    known = json.loads(PERSONAS_FILE.read_text()) if PERSONAS_FILE.exists() else {}
    for name, (role, org) in PERSONAS.items():
        if name in known:
            continue
        pw = _password()
        user = f"{name}@example.invalid"
        idp.admin_create_user(UserPoolId=OUT["userPoolId"], Username=user, MessageAction="SUPPRESS",
                              UserAttributes=[{"Name": "custom:org", "Value": org}, {"Name": "email", "Value": user}])
        idp.admin_set_user_password(UserPoolId=OUT["userPoolId"], Username=user, Password=pw, Permanent=True)
        if role:
            idp.admin_add_user_to_group(UserPoolId=OUT["userPoolId"], Username=user, GroupName=role)
        known[name] = {"username": user, "password": pw, "role": role, "org": org}
    PERSONAS_FILE.write_text(json.dumps(known, indent=1))
    PERSONAS_FILE.chmod(0o600)
    return known


def token(persona: str) -> str:
    p = json.loads(PERSONAS_FILE.read_text())[persona]
    idp = boto3.client("cognito-idp", region_name=REGION)
    r = idp.initiate_auth(ClientId=OUT["clientId"], AuthFlow="USER_PASSWORD_AUTH",
                          AuthParameters={"USERNAME": p["username"], "PASSWORD": p["password"]})
    return r["AuthenticationResult"]["AccessToken"]


def new_session_id() -> str:
    return "conf-" + uuid.uuid4().hex + uuid.uuid4().hex[:4]  # at least 33 characters


def invoke(runtime_arn: str, payload: dict, tok: str | None, session: str, timeout: int = 120) -> tuple[int, dict | str]:
    url = (f"https://bedrock-agentcore.{REGION}.amazonaws.com/runtimes/{urllib.parse.quote(runtime_arn, safe='')}"
           "/invocations?qualifier=DEFAULT")
    headers = {"Content-Type": "application/json", "X-Amzn-Bedrock-AgentCore-Runtime-Session-Id": session}
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urlopen_https(req, timeout=timeout) as r:
            body, code = r.read().decode(), r.status
    except urllib.error.HTTPError as e:
        body, code = e.read().decode(), e.code
    try:
        return code, json.loads(body)
    except json.JSONDecodeError:
        return code, body


def local_hashes(project: Path) -> dict[str, str]:
    out = {}
    for f in sorted(project.rglob("*")):
        if f.is_file() and not ({"node_modules", "outputs", ".git"} & set(f.parts)):
            out[f.relative_to(project).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


class Report:
    def __init__(self, title: str):
        self.title, self.rows = title, []

    def check(self, name: str, ok: bool, detail: str = ""):
        self.rows.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
        return ok

    def summary(self) -> int:
        bad = [r for r in self.rows if not r[1]]
        print(f"\n{self.title}: {len(self.rows) - len(bad)} of {len(self.rows)} passed")
        return 1 if bad else 0
