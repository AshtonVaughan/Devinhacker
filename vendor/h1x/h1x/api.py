"""HackerOne API client (hackers namespace, api.hackerone.com)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Iterator

import httpx

BASE = "https://api.hackerone.com"
CONFIG_DIR = Path.home() / ".config" / "h1x"
CONFIG_FILE = CONFIG_DIR / "config.json"


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(f"HTTP {status}: {message}")


class OutcomeUnknown(Exception):
    """A write was sent but no response came back — the operation may have
    succeeded server-side. Never blindly retry: check state first."""


def load_credentials() -> tuple[str, str] | None:
    user = os.environ.get("H1X_USER") or os.environ.get("H1_USER")
    token = os.environ.get("H1X_TOKEN") or os.environ.get("H1_TOKEN")
    if user and token:
        return user, token
    if CONFIG_FILE.exists():
        try:
            cfg = json.loads(CONFIG_FILE.read_text())
            return cfg["identifier"], cfg["token"]
        except Exception:
            return None
    return None


def save_credentials(identifier: str, token: str) -> Path:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps({"identifier": identifier, "token": token}, indent=2))
    CONFIG_FILE.chmod(0o600)
    return CONFIG_FILE


class H1Client:
    def __init__(self, identifier: str, token: str):
        self.http = httpx.Client(
            base_url=BASE,
            auth=(identifier, token),
            headers={"Accept": "application/json"},
            timeout=30.0,
        )

    def close(self):
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _request(self, method: str, path: str, params: dict | None = None,
                 body: dict | None = None, files: list | None = None) -> dict:
        for attempt in range(5):
            if files:
                r = self.http.request(method, path, params=params, files=files)
            else:
                r = self.http.request(method, path, params=params, json=body)
            if r.status_code == 429:
                wait = float(r.headers.get("Retry-After", 2 * (attempt + 1)))
                time.sleep(wait)
                continue
            if r.status_code >= 500:
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code == 404:
                raise ApiError(404, path)
            if r.status_code == 401:
                raise ApiError(401, "Bad credentials — run `h1x auth` again.")
            if r.status_code >= 400:
                try:
                    errs = r.json().get("errors", [{}])
                    msg = errs[0].get("title") or errs[0].get("detail") or r.text[:200]
                except Exception:
                    msg = r.text[:200]
                raise ApiError(r.status_code, msg)
            return r.json()
        raise ApiError(429, "rate limited — try again later")

    def get(self, path: str, params: dict | None = None) -> dict:
        return self._request("GET", path, params)

    def post(self, path: str, body: dict | None = None, files: list | None = None) -> dict:
        return self.write_once("POST", path, body=body, files=files)

    def patch(self, path: str, body: dict) -> dict:
        return self.write_once("PATCH", path, body=body)

    def delete(self, path: str) -> dict:
        return self.write_once("DELETE", path)

    # ---- writes: single-attempt, no retry (no idempotency keys on H1) -------

    _last_write = 0.0
    _WRITE_INTERVAL = 0.85  # H1 allows 25 writes / 20 s — floor between attempts

    def write_once(self, method: str, path: str,
                   body: dict | None = None, files: list | None = None) -> dict:
        """One write attempt, never retried. On connection failure raises
        OutcomeUnknown — the caller must check state rather than re-run."""
        wait = self._WRITE_INTERVAL - (time.monotonic() - H1Client._last_write)
        if wait > 0:
            time.sleep(wait)
        H1Client._last_write = time.monotonic()
        try:
            if files:
                r = self.http.request(method, path, files=files)
            else:
                r = self.http.request(method, path, json=body)
        except (httpx.TransportError, TimeoutError, ConnectionError) as e:
            raise OutcomeUnknown(str(e)) from e
        if r.status_code == 401:
            raise ApiError(401, "Bad credentials — run `h1x auth` again.")
        if r.status_code >= 400:
            try:
                errs = r.json().get("errors", [{}])
                parts = []
                for e in errs:
                    bit = e.get("detail") or e.get("title") or ""
                    src = (e.get("source") or {}).get("parameter")
                    parts.append(f"{bit} [{src}]" if src and src not in bit else bit)
                msg = "; ".join(p for p in parts if p) or r.text[:200]
            except Exception:
                msg = r.text[:200]
            raise ApiError(r.status_code, msg)
        if not r.text.strip():
            return {}
        return r.json()

    def paginate(self, path: str, params: dict | None = None, page_size: int = 100) -> Iterator[dict]:
        """Yield every item in data[] across all pages (JSON:API style)."""
        params = dict(params or {})
        params.setdefault("page[size]", page_size)
        page = 1
        while True:
            params["page[number]"] = page
            body = self.get(path, params)
            data = body.get("data") or []
            if not data:
                return
            yield from data
            links = body.get("links") or {}
            if not links.get("next") and len(data) < page_size:
                return
            page += 1

    # ---- endpoints ---------------------------------------------------------

    def auth_check(self) -> bool:
        """Cheap authenticated call — /hackers/me does not exist, use me/reports."""
        self.get("/v1/hackers/me/reports", {"page[size]": 1})
        return True

    def my_reports(self) -> Iterator[dict]:
        return self.paginate("/v1/hackers/me/reports")

    def balance(self) -> dict:
        return self.get("/v1/hackers/payments/balance")["data"]

    def my_earnings(self) -> Iterator[dict]:
        return self.paginate("/v1/hackers/payments/earnings")

    def my_payouts(self) -> Iterator[dict]:
        return self.paginate("/v1/hackers/payments/payouts")

    def programs(self) -> Iterator[dict]:
        return self.paginate("/v1/hackers/programs")

    def program(self, handle: str) -> dict:
        body = self.get(f"/v1/hackers/programs/{handle}")
        return body["data"] if "data" in body else body

    def structured_scopes(self, handle: str, params: dict | None = None) -> Iterator[dict]:
        return self.paginate(f"/v1/hackers/programs/{handle}/structured_scopes", params)

    def weaknesses(self, handle: str) -> list[dict]:
        """Program weakness policy — degrade gracefully if unavailable."""
        try:
            return list(self.paginate(f"/v1/hackers/programs/{handle}/weaknesses"))
        except ApiError:
            return []

    def scope_exclusions(self, handle: str) -> list[dict]:
        """Report categories excluded from rewards for a program."""
        try:
            return list(self.paginate(f"/v1/hackers/programs/{handle}/scope_exclusions"))
        except ApiError:
            return []

    def hacktivity(self, params: dict | None = None) -> Iterator[dict]:
        """Hacktivity paging is irregular (verified live): ≤50 per first page,
        then 10-row pages, and links.next disappears after row 50."""
        params = dict(params or {})
        first = min(50, int(params.get("page[size]", 50)))
        params["page[size]"] = first
        params["page[number]"] = 1
        items = (self.get("/v1/hackers/hacktivity", params).get("data") or [])
        yield from items
        if len(items) < first:
            return
        seen = {str(r.get("id")) for r in items}
        page = 6  # rows 50-59 at 10 per page
        while True:
            rows = self.get("/v1/hackers/hacktivity",
                            {**params, "page[size]": 10, "page[number]": page}
                            ).get("data") or []
            fresh = [r for r in rows if str(r.get("id")) not in seen]
            if not fresh:
                return
            seen.update(str(r.get("id")) for r in fresh)
            yield from fresh
            if len(rows) < 10:
                return
            page += 1

    def report(self, report_id: int) -> dict:
        body = self.get(f"/v1/hackers/reports/{report_id}")
        return body["data"] if "data" in body else body

    def report_intents(self) -> Iterator[dict]:
        return self.paginate("/v1/hackers/report_intents")

    def report_intent(self, intent_id: int | str) -> dict:
        body = self.get(f"/v1/hackers/report_intents/{intent_id}")
        return body["data"] if "data" in body else body

    def report_intent_attachments(self, intent_id: int | str) -> Iterator[dict]:
        return self.paginate(f"/v1/hackers/report_intents/{intent_id}/attachments")

    def download(self, url: str, dest: Path) -> int:
        """Download a signed expiring_url — no auth header (it's S3)."""
        with httpx.stream("GET", url, timeout=120, follow_redirects=True) as r:
            r.raise_for_status()
            n = 0
            with open(dest, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    n += len(chunk)
        return n

    # ---- write endpoints ---------------------------------------------------

    def create_report(self, team_handle: str, title: str, vulnerability_information: str,
                      impact: str, severity_rating: str | None = None,
                      weakness_id: int | None = None,
                      structured_scope_id: int | None = None) -> dict:
        """POST /v1/hackers/reports — direct submission (irreversible)."""
        attrs: dict = {
            "team_handle": team_handle,
            "title": title,
            "vulnerability_information": vulnerability_information,
            "impact": impact,
        }
        if severity_rating:
            attrs["severity_rating"] = severity_rating
        if weakness_id is not None:
            attrs["weakness_id"] = weakness_id
        if structured_scope_id is not None:
            attrs["structured_scope_id"] = structured_scope_id
        return self.post("/v1/hackers/reports",
                         {"data": {"type": "report", "attributes": attrs}})

    def create_intent(self, team_handle: str, description: str) -> dict:
        """POST /report_intents — draft for the Report Assistant pipeline."""
        return self.post("/v1/hackers/report_intents", {"data": {
            "type": "report-intent",
            "attributes": {"team_handle": team_handle, "description": description}}})

    def update_intent(self, intent_id: int | str, description: str) -> dict:
        return self.patch(f"/v1/hackers/report_intents/{intent_id}", {"data": {
            "type": "report-intent", "attributes": {"description": description}}})

    def delete_intent(self, intent_id: int | str) -> dict:
        return self.delete(f"/v1/hackers/report_intents/{intent_id}")

    def submit_intent(self, intent_id: int | str) -> dict:
        """POST /{id}/submit — intent must be ready_to_submit. Irreversible."""
        return self.post(f"/v1/hackers/report_intents/{intent_id}/submit")

    def upload_intent_attachments(self, intent_id: int | str, paths: list[Path]) -> dict:
        import mimetypes
        files = [
            ("files[]", (p.name, p.read_bytes(),
                         mimetypes.guess_type(p.name)[0] or "application/octet-stream"))
            for p in paths
        ]
        return self.post(f"/v1/hackers/report_intents/{intent_id}/attachments", files=files)

    def delete_intent_attachment(self, intent_id: int | str, attachment_id: int | str) -> dict:
        return self.delete(
            f"/v1/hackers/report_intents/{intent_id}/attachments/{attachment_id}")


def get_client() -> H1Client:
    creds = load_credentials()
    if not creds:
        raise SystemExit(
            "No credentials found. Run `h1x auth` to set them up, "
            "or set H1X_USER / H1X_TOKEN env vars."
        )
    return H1Client(*creds)
