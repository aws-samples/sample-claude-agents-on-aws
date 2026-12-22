"""AgentCore Gateway for Tier 2: JWT, AWS WAF, rate limits, Cedar policies with Guardrails checks.

  uv run --with boto3 python gateway/gateway.py up [--dry-run]
  uv run --with boto3 python gateway/gateway.py status
  uv run --with boto3 python gateway/gateway.py down

The gateway is created with the SDK because AWS::BedrockAgentCore::Gateway in CloudFormation accepts only the MCP
protocol type, and an AgentCore Runtime target needs a gateway with no protocol type.

Configuration: .deploy/outputs.json (written by infra/deploy.sh) with keys region, prefix, userPoolId, clientId,
issuerDiscoveryUrl, sessionsBucket, siteUrl, claudeCodeRuntimeArn, cmaRuntimeArn, cmaSessionRoleArn, gatewayArn,
gatewayUrl, ticketMcpUrl. An environment variable GATEWAY_<KEY in upper snake case> overrides a key, and
GATEWAY_OUTPUTS_FILE points at another file. Created resource IDs are recorded in .deploy/gateway.json.
`--dry-run` prints the planned API calls with every configured value masked and makes no AWS calls.
"""
import argparse
import json
import os
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
POLICY_DIR = pathlib.Path(__file__).resolve().parent / "policies"
STATE_FILE = ROOT / ".deploy" / "gateway.json"
KEYS = ["region", "prefix", "userPoolId", "clientId", "issuerDiscoveryUrl", "sessionsBucket", "siteUrl",
        "claudeCodeRuntimeArn", "cmaRuntimeArn", "cmaSessionRoleArn", "gatewayArn", "gatewayUrl", "ticketMcpUrl"]
REQUIRED = ["region", "prefix", "clientId", "issuerDiscoveryUrl", "sessionsBucket", "claudeCodeRuntimeArn", "ticketMcpUrl"]
FAILED = ("FAILED", "CREATE_FAILED", "UPDATE_FAILED")
# Per-user (token sub) and per-organization (token org claim) limits, requests per second.
RATE_LIMITS = (("per-user", "$.context.jwt.sub", 3), ("per-org", "$.context.jwt.org", 10))


# ---------------------------------------------------------------- configuration and state

def load_config():
    path = pathlib.Path(os.environ.get("GATEWAY_OUTPUTS_FILE", ROOT / ".deploy" / "outputs.json"))
    cfg = json.loads(path.read_text()) if path.exists() else {}
    for key in KEYS:
        env = "GATEWAY_" + re.sub(r"(?<!^)([A-Z])", r"_\1", key).upper()
        cfg[key] = os.environ.get(env, cfg.get(key, ""))
    missing = [k for k in REQUIRED if not cfg[k]]
    if missing:
        sys.exit(f"missing configuration: {', '.join(missing)} (see .deploy/outputs.json or GATEWAY_* variables)")
    return cfg


def load_state():
    return json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}


class Masked:
    """Stand-in for an API response in a dry run: every lookup yields another masked value."""
    def __getitem__(self, _key):
        return Masked()

    def __str__(self):
        return "<id>"


class Runner:
    """Makes the API calls, or only prints them in a dry run. Keeps state in .deploy/gateway.json."""
    def __init__(self, cfg, dry):
        self.cfg, self.dry, self.state, self._clients = cfg, dry, ({} if dry else load_state()), {}

    def client(self, service):
        if service not in self._clients:
            import boto3
            region = None if service == "iam" else self.cfg["region"]
            self._clients[service] = boto3.client(service, region_name=region)
        return self._clients[service]

    def mask(self, value):
        text = json.dumps(value, default=lambda o: o.decode() if isinstance(o, bytes) else str(o))
        text = text.replace(self.cfg["claudeCodeRuntimeArn"].split(":")[4], "<account-id>")
        for key, val in sorted(self.cfg.items(), key=lambda kv: -len(kv[1])):
            if val and key != "region" and len(val) > 3:
                text = text.replace(val.replace('"', '\\"'), f"<{key}>")
                text = text.replace(val, f"<{key}>")
        return text

    def call(self, service, op, **kwargs):
        if self.dry:
            print(f"{service}.{op}({self.mask(kwargs)})")
            return Masked()
        return getattr(self.client(service), op)(**kwargs)

    def save(self):
        if not self.dry:
            STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
            STATE_FILE.write_text(json.dumps(self.state, indent=2))

    def pause(self, seconds):
        if not self.dry:
            time.sleep(seconds)  # nosemgrep: arbitrary-sleep  (intended wait for eventual consistency)

    def wait(self, label, getter):
        if self.dry:
            return
        for _ in range(120):
            status = getter()["status"]
            if status in ("READY", "ACTIVE"):
                return
            if status in FAILED:
                sys.exit(f"{label}: {status}")
            time.sleep(5)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
        sys.exit(f"{label}: timed out")


# ---------------------------------------------------------------- schemas and policies

def openapi(title, path, operation_id, properties):
    body = {"required": True, "content": {"application/json": {"schema": {"type": "object", "properties": properties}}}}
    return json.dumps({"openapi": "3.0.0", "info": {"title": title, "version": "1.0.0"},
                       "paths": {path: {"post": {"operationId": operation_id, "requestBody": body,
                                                 "responses": {"200": {"description": "Response"}}}}}})


def canvas_schema():
    """Exposes prompt, action and profile so a policy can read them from the request payload."""
    return openapi("Canvas service", "/invocations", "invokeCanvas", {
        "prompt": {"type": "string", "description": "A request for a screen or a question, in plain language"},
        "action": {"type": "string", "description": "events or bundle: read the session"},
        "profile": {"type": "string", "enum": ["build", "answer"], "description": "answer: text only, no screen"}})


def tickets_schema():
    """The MCP JSON-RPC body, so a policy can read which tool a call names."""
    args = {"type": "object", "properties": {k: {"type": "string"} for k in ("ticket_id", "status", "reason")}}
    return openapi("Tickets MCP server", "/mcp", "mcp", {
        "jsonrpc": {"type": "string"}, "method": {"type": "string"},
        "params": {"type": "object", "properties": {"name": {"type": "string"}, "arguments": args}}})


def render_policies(gateway_arn):
    """name -> Cedar statement, from gateway/policies/*.cedar.tmpl. Comment lines are dropped."""
    out = {}
    for path in sorted(POLICY_DIR.glob("*.cedar.tmpl")):
        lines = [ln for ln in path.read_text().splitlines() if not ln.lstrip().startswith("//")]
        out[path.name.removesuffix(".cedar.tmpl")] = "\n".join(lines).replace("<gateway-arn>", gateway_arn)
    return out


# ---------------------------------------------------------------- up: one function per resource

def ensure_schemas(r):
    bucket, keys = r.cfg["sessionsBucket"], {}
    for name, body in (("canvas-schema.json", canvas_schema()), ("tickets-schema.json", tickets_schema())):
        key = f"gateway/{name}"
        r.call("s3", "put_object", Bucket=bucket, Key=key, Body=body.encode(), ContentType="application/json")
        keys[name] = key
    r.state["schemaKeys"] = list(keys.values())
    r.save()
    return {n: f"s3://{bucket}/{k}" for n, k in keys.items()}


def ensure_role(r):
    cfg, acct = r.cfg, r.cfg["claudeCodeRuntimeArn"].split(":")[4]
    region, name = cfg["region"], f"{cfg['prefix']}-gateway"
    if "roleName" not in r.state:
        trust = {"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Principal": {"Service": "bedrock-agentcore.amazonaws.com"}, "Action": "sts:AssumeRole",
            "Condition": {"StringEquals": {"aws:SourceAccount": acct},
                          "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock-agentcore:{region}:{acct}:*"}}}]}
        role = r.call("iam", "create_role", RoleName=f"{name}-role", AssumeRolePolicyDocument=json.dumps(trust),
                      Description="Gateway: invoke the canvas runtime, read target schemas, run guardrail checks")["Role"]
        r.state.update(roleArn=str(role["Arn"]), roleName=f"{name}-role")
        r.save()
        r.pause(10)
    rt, bucket = cfg["claudeCodeRuntimeArn"], cfg["sessionsBucket"]
    statements = [
        {"Effect": "Allow", "Action": "bedrock-agentcore:InvokeAgentRuntime", "Resource": [rt, rt + "/*"]},
        {"Effect": "Allow", "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{bucket}/gateway/*"},
        {"Effect": "Allow", "Action": "bedrock:InvokeGuardrailChecks", "Resource": "*"}]
    r.call("iam", "put_role_policy", RoleName=f"{name}-role", PolicyName="gateway",
           PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))


def ensure_engine(r):
    if "engineArn" not in r.state:
        e = r.call("bedrock-agentcore-control", "create_policy_engine", name=f"{r.cfg['prefix'].replace('-', '_')}_policies",
                   description="Role-based access and guardrails")
        r.state.update(engineId=str(e["policyEngineId"]), engineArn=str(e["policyEngineArn"]))
        r.save()
        r.wait("policy engine", lambda: r.client("bedrock-agentcore-control").get_policy_engine(policyEngineId=r.state["engineId"]))
    acct, region = r.cfg["claudeCodeRuntimeArn"].split(":")[4], r.cfg["region"]
    # These are the gateway execution role permissions that the AgentCore "Policy in AgentCore" IAM documentation lists
    # (docs.aws.amazon.com/bedrock-agentcore/latest/devguide/policy-permissions.html), scoped to this engine and gateway.
    statements = [
        {"Effect": "Allow", "Action": "bedrock-agentcore:GetPolicyEngine", "Resource": r.state["engineArn"]},
        {"Effect": "Allow", "Action": ["bedrock-agentcore:AuthorizeAction", "bedrock-agentcore:PartiallyAuthorizeActions"],
         "Resource": [r.state["engineArn"], f"arn:aws:bedrock-agentcore:{region}:{acct}:gateway/{r.cfg['prefix']}-gateway-*"]}]
    r.call("iam", "put_role_policy", RoleName=r.state["roleName"], PolicyName="policy-engine",
           PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))
    r.pause(10)


def ensure_gateway(r):
    if "gatewayId" in r.state:
        return
    cfg = r.cfg
    g = r.call("bedrock-agentcore-control", "create_gateway", name=f"{cfg['prefix']}-gateway", roleArn=r.state["roleArn"],
               authorizerType="CUSTOM_JWT", description="Entry point for customers' applications and agents",
               authorizerConfiguration={"customJWTAuthorizer": {"discoveryUrl": cfg["issuerDiscoveryUrl"],
                                                                 "allowedClients": [cfg["clientId"]]}},
               policyEngineConfiguration={"arn": r.state["engineArn"], "mode": "ENFORCE"}, exceptionLevel="DEBUG")
    r.state.update(gatewayId=str(g["gatewayId"]), gatewayArn=str(g["gatewayArn"]), gatewayUrl=str(g["gatewayUrl"]).rstrip("/"))
    r.save()
    r.wait("gateway", lambda: r.client("bedrock-agentcore-control").get_gateway(gatewayIdentifier=r.state["gatewayId"]))


def target_configs(cfg, uris):
    """canvas: the Claude Code runtime. tickets: the data MCP server, as an HTTP passthrough."""
    endpoint = cfg["ticketMcpUrl"].removesuffix("/mcp")
    return {
        "canvas": {"http": {"agentcoreRuntime": {"arn": cfg["claudeCodeRuntimeArn"], "qualifier": "DEFAULT",
                                                 "schema": {"source": {"s3": {"uri": uris["canvas-schema.json"]}}}}}},
        "tickets": {"http": {"passthrough": {"endpoint": endpoint, "protocolType": "MCP",
                                             "schema": {"source": {"s3": {"uri": uris["tickets-schema.json"]}}}}}}}


def ensure_targets(r, uris):
    ctl, gid = "bedrock-agentcore-control", r.state["gatewayId"]
    r.state.setdefault("targets", {})
    for name, cfg in target_configs(r.cfg, uris).items():
        if name in r.state["targets"] and not r.dry:
            cur = r.client(ctl).get_gateway_target(gatewayIdentifier=gid, targetId=r.state["targets"][name])
            if cur["status"] == "FAILED":  # a failed target is not updated in place: delete it and create it again
                r.call(ctl, "delete_gateway_target", gatewayIdentifier=gid, targetId=r.state["targets"].pop(name))
                r.save()
                r.pause(10)
        if name not in r.state["targets"]:
            t = r.call(ctl, "create_gateway_target", gatewayIdentifier=gid, name=name, targetConfiguration=cfg,
                       credentialProviderConfigurations=[{"credentialProviderType": "JWT_PASSTHROUGH"}])
            r.state["targets"][name] = str(t["targetId"])
            r.save()
        r.wait(f"target {name}", lambda n=name: r.client(ctl).get_gateway_target(gatewayIdentifier=gid, targetId=r.state["targets"][n]))


def ensure_policies(r):
    ctl, eid = "bedrock-agentcore-control", r.state["engineId"]
    r.state.setdefault("policies", {})
    for name, statement in render_policies(r.state["gatewayArn"]).items():
        if name in r.state["policies"] and not r.dry:
            if r.client(ctl).get_policy(policyEngineId=eid, policyId=r.state["policies"][name])["status"] != "CREATE_FAILED":
                continue
            r.call(ctl, "delete_policy", policyEngineId=eid, policyId=r.state["policies"].pop(name))
            r.save()
            r.pause(5)
        p = r.call(ctl, "create_policy", policyEngineId=eid, name=name, validationMode="IGNORE_ALL_FINDINGS",
                   definition={"policy": {"statement": statement}})
        r.state["policies"][name] = str(p["policyId"])
        r.save()
        r.wait(f"policy {name}", lambda n=name: r.client(ctl).get_policy(policyEngineId=eid, policyId=r.state["policies"][n]))


def ensure_rate_limits(r):
    ctl, gid = "bedrock-agentcore-control", r.state["gatewayId"]
    r.state.setdefault("rateLimits", [])
    for rid, key, rate in RATE_LIMITS:
        if rid in r.state["rateLimits"]:
            continue
        # Parameter names match the boto3 1.45.2 service model for CreateGatewayRateLimit (see requirements-dev.txt).
        r.call(ctl, "create_gateway_rate_limit", gatewayIdentifier=gid, rateLimitId=rid, dimensionKeys=[key],
               description=f"{rate} requests per second for each {key.split('.')[-1]}",
               entries=[{"dimensions": {key: "*"}, "requests": [{"rate": rate, "period": "second"}]}])
        r.state["rateLimits"].append(rid)
        r.save()
        r.wait(f"rate limit {rid}", lambda i=rid: r.client(ctl).get_gateway_rate_limit(gatewayIdentifier=gid, rateLimitId=i))


def ensure_waf(r):
    name = f"{r.cfg['prefix']}-gateway"
    vis = lambda n: {"SampledRequestsEnabled": True, "CloudWatchMetricsEnabled": True, "MetricName": n}
    if "webAclArn" not in r.state:
        rules = [
            {"Name": "aws-known-bad-inputs", "Priority": 0, "OverrideAction": {"None": {}}, "VisibilityConfig": vis("knownBadInputs"),
             "Statement": {"ManagedRuleGroupStatement": {"VendorName": "AWS", "Name": "AWSManagedRulesKnownBadInputsRuleSet"}}},
            {"Name": "rate-per-ip", "Priority": 1, "Action": {"Block": {}}, "VisibilityConfig": vis("ratePerIp"),
             "Statement": {"RateBasedStatement": {"Limit": 3000, "EvaluationWindowSec": 300, "AggregateKeyType": "IP"}}}]
        acl = r.call("wafv2", "create_web_acl", Name=name, Scope="REGIONAL", DefaultAction={"Allow": {}},
                     VisibilityConfig=vis("gatewayAcl"), Rules=rules)["Summary"]
        r.state.update(webAclArn=str(acl["ARN"]), webAclId=str(acl["Id"]), webAclName=name)
        r.save()
    if r.state.get("wafAssociated"):
        return
    for _ in range(12):
        try:
            r.call("wafv2", "associate_web_acl", WebACLArn=r.state["webAclArn"], ResourceArn=r.state["gatewayArn"])
            break
        except r.client("wafv2").exceptions.WAFUnavailableEntityException:
            time.sleep(10)  # the gateway is not yet visible to AWS WAF  # nosemgrep: arbitrary-sleep
    r.state["wafAssociated"] = True
    r.save()


def up(r):
    uris = ensure_schemas(r)
    ensure_role(r)
    ensure_engine(r)
    ensure_gateway(r)
    ensure_targets(r, uris)
    ensure_policies(r)
    ensure_rate_limits(r)
    ensure_waf(r)
    if not r.dry:
        set_outputs(gatewayArn=r.state.get("gatewayArn", ""), gatewayUrl=r.state.get("gatewayUrl", ""))
        print("gateway ready; gatewayArn and gatewayUrl written to .deploy/outputs.json")


def set_outputs(**values):
    """Merge values into .deploy/outputs.json, so infra/deploy.sh and the tests find the gateway."""
    path = pathlib.Path(os.environ.get("GATEWAY_OUTPUTS_FILE", ROOT / ".deploy" / "outputs.json"))
    data = json.loads(path.read_text()) if path.exists() else {}
    data.update(values)
    path.write_text(json.dumps(data, indent=2) + "\n")


# ---------------------------------------------------------------- down: reverse order

def attempt(label, fn):
    try:
        fn()
    except Exception as e:  # keep going: a half-deleted stack must still be removable
        print(f"{label}: {type(e).__name__}: {e}")


def down(r):
    st, ctl = r.state, "bedrock-agentcore-control"
    if not st:
        print("nothing recorded in .deploy/gateway.json")
        return
    gid = st.get("gatewayId")
    if st.get("wafAssociated"):
        attempt("waf disassociate", lambda: r.call("wafv2", "disassociate_web_acl", ResourceArn=st["gatewayArn"]))
        time.sleep(5)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
    if "webAclId" in st:
        waf = r.client("wafv2")
        kw = dict(Name=st["webAclName"], Scope="REGIONAL", Id=st["webAclId"])
        attempt("web acl", lambda: waf.delete_web_acl(**kw, LockToken=waf.get_web_acl(**kw)["LockToken"]))
    for rid in st.get("rateLimits", []):
        attempt(f"rate limit {rid}", lambda i=rid: r.call(ctl, "delete_gateway_rate_limit", gatewayIdentifier=gid, rateLimitId=i))
    for tid in st.get("targets", {}).values():
        attempt("target", lambda t=tid: r.call(ctl, "delete_gateway_target", gatewayIdentifier=gid, targetId=t))
    if gid:
        time.sleep(15)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
        for _ in range(12):
            try:
                r.call(ctl, "delete_gateway", gatewayIdentifier=gid)
                break
            except Exception as e:
                print("gateway:", e)
                time.sleep(10)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
    for pid in st.get("policies", {}).values():
        attempt("policy", lambda p=pid: r.call(ctl, "delete_policy", policyEngineId=st["engineId"], policyId=p))
    if "engineId" in st:
        time.sleep(15)  # nosemgrep: arbitrary-sleep  (intended wait between status polls)
        attempt("policy engine", lambda: r.call(ctl, "delete_policy_engine", policyEngineId=st["engineId"]))
    delete_role(r)
    for key in st.get("schemaKeys", []):
        attempt("schema object", lambda k=key: r.call("s3", "delete_object", Bucket=r.cfg["sessionsBucket"], Key=k))
    STATE_FILE.unlink(missing_ok=True)
    set_outputs(gatewayArn="", gatewayUrl="")
    print("deleted")


def delete_role(r):
    name = r.state.get("roleName")
    if not name:
        return
    iam = r.client("iam")
    for policy in iam.list_role_policies(RoleName=name)["PolicyNames"]:
        attempt("role policy", lambda p=policy: iam.delete_role_policy(RoleName=name, PolicyName=p))
    attempt("role", lambda: iam.delete_role(RoleName=name))


# ---------------------------------------------------------------- entry point

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["up", "down", "status"])
    ap.add_argument("--dry-run", action="store_true", help="print the planned API calls (values masked); no AWS calls")
    args = ap.parse_args(argv)
    if args.command == "status":
        print(json.dumps(load_state(), indent=2))
        return
    if args.dry_run and args.command == "down":
        print("down --dry-run: would delete, in reverse order, the resources listed in .deploy/gateway.json")
        return
    r = Runner(load_config(), args.dry_run)
    {"up": up, "down": down}[args.command](r)


if __name__ == "__main__":
    main()
