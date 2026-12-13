"""Connections the builder needs: GitHub OIDC tokens, the Claude API (keyless, via
workload identity federation) and the portal backend (Google Apps Script)."""
import base64, json, os, time, urllib.parse
import requests

PORTAL_API = os.environ.get("PORTAL_API", "")
PORTAL_AUDIENCE = "bcco-reports-portal"

# Anthropic workload identity federation (Console → Keys → Workload identity → rule "bcco-reports")
WIF = {
    "federation_rule_id": "fdrl_013UN11B7gBcZmdpuCenr4QC",
    "organization_id": "2f27e467-bd12-4ba8-a884-813e58ef036a",
    "service_account_id": "svac_01HVbzUHuJA8wTecuCRFP7LG",
    "workspace_id": "wrkspc_01LQBGXx9M16QzD9sc5noFFA",
}
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
API_VERSION = "2026-10-21"


def github_oidc(audience):
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=" + urllib.parse.quote(audience)
    r = requests.get(url, headers={"Authorization": "bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]}, timeout=30)
    r.raise_for_status()
    return r.json()["value"]


# ---------------- portal backend ----------------
class Portal:
    def __init__(self):
        self.token = github_oidc(PORTAL_AUDIENCE)
        self.t0 = time.time()

    def call(self, fn, **data):
        if time.time() - self.t0 > 240:  # GitHub OIDC tokens last ~5 min
            self.token = github_oidc(PORTAL_AUDIENCE); self.t0 = time.time()
        body = dict(data, fn=fn, oidc=self.token)
        for attempt in range(3):
            try:
                r = requests.post(PORTAL_API, data=json.dumps(body),
                                  headers={"Content-Type": "text/plain;charset=utf-8"}, timeout=300)
                out = r.json()
                break
            except Exception as e:  # Apps Script occasionally returns an HTML error page
                if attempt == 2: raise
                time.sleep(5)
        if not out.get("ok"):
            raise RuntimeError(f"portal {fn}: {out.get('error')}")
        return out.get("data")


# ---------------- Claude ----------------
class Claude:
    def __init__(self):
        self._tok = None; self._exp = 0
        self.usage = {"input": 0, "output": 0}

    def _token(self):
        if self._tok and time.time() < self._exp - 120:
            return self._tok
        jwt = github_oidc("https://api.anthropic.com")
        r = requests.post("https://api.anthropic.com/v1/oauth/token", json=dict(WIF,
            grant_type="urn:ietf:params:oauth:grant-type:jwt-bearer", assertion=jwt), timeout=60)
        if r.status_code != 200:
            raise RuntimeError("Claude sign-in failed: " + r.text[:300])
        j = r.json()
        self._tok = j["access_token"]; self._exp = time.time() + int(j.get("expires_in", 1800))
        return self._tok

    def ask(self, content, system=None, max_tokens=4000, tool=None):
        """content: str or list of content blocks. With tool={name,description,schema},
        forces a structured JSON answer and returns the parsed dict."""
        body = {"model": MODEL, "max_tokens": max_tokens,
                "messages": [{"role": "user", "content": content}]}
        if system: body["system"] = system
        if tool:
            body["tools"] = [{"name": tool["name"], "description": tool["description"], "input_schema": tool["schema"]}]
            body["tool_choice"] = {"type": "tool", "name": tool["name"]}
        for attempt in range(5):
            r = requests.post("https://api.anthropic.com/v1/messages", json=body, timeout=600, headers={
                "authorization": "Bearer " + self._token(), "anthropic-version": API_VERSION,
                "content-type": "application/json"})
            if r.status_code in (429, 500, 502, 503, 529):
                time.sleep(10 * (attempt + 1)); continue
            if r.status_code != 200:
                raise RuntimeError(f"Claude error {r.status_code}: {r.text[:400]}")
            break
        else:
            raise RuntimeError("Claude is busy; will retry on the next run.")
        j = r.json()
        u = j.get("usage", {}); self.usage["input"] += u.get("input_tokens", 0); self.usage["output"] += u.get("output_tokens", 0)
        if tool:
            for b in j["content"]:
                if b["type"] == "tool_use": return b["input"]
            raise RuntimeError("Claude did not return structured output.")
        return "".join(b.get("text", "") for b in j["content"] if b["type"] == "text")


def image_block(jpeg_bytes, media="image/jpeg"):
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.b64encode(jpeg_bytes).decode()}}
