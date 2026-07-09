# Copilot artifact signed download fix

## Root cause

`GET /api/v1/copilot/artifacts/{artifact_id}` was gated purely behind
`require_role("viewer")`, which reads the JWT from the `Authorization` header.
The frontend stores the access token in `localStorage`, not a cookie, so a
plain browser navigation (clicking the link in a new tab, or pasting the URL)
sends no `Authorization` header at all. The backend correctly responded
`{"detail":"Authentication required"}` in that case — the link was simply
never usable outside of an in-app authenticated `fetch`.

## Files changed

- `backend/security.py` — added `create_artifact_download_token`,
  `verify_artifact_download_token`, and a new `require_artifact_principal`
  FastAPI dependency.
- `backend/copilot/router.py` — `download_artifact` now depends on
  `require_artifact_principal` instead of `require_role("viewer")`.
- `backend/copilot/artifacts.py` — `create_report_artifact` now mints a
  `dl_token` and appends it to `download_url` / `html_download_url`.
- `tests/test_copilot_artifact_signed_download.py` — new test module.
- `tests/test_golden_real_conversations.py` — widened the artifact-link regex
  to allow the new `?dl_token=...` query string (link shape only, still
  rejects raw absolute `127.0.0.1` links).

## Backend signed-token behavior

`create_artifact_download_token(artifact_id, tenant_id, subject, role, ttl_seconds=300)`
builds a compact `payload.signature` token (HMAC-SHA256 over the same
`SECRET_KEY` already used for session JWTs, base64url-encoded, no padding).
The payload carries `aid` (bound to one artifact), `tenant`, `sub`, `role`,
and `exp` (default 5 minutes). It is a distinct format from `create_token`
(session JWT), namespaced with an `"artifact_dl."` HMAC prefix so it can never
be confused with or substituted for a real session JWT.

`verify_artifact_download_token(token, artifact_id)`:
- rejects tokens with a bad/missing signature (malformed token)
- rejects tokens whose `aid` claim does not match the requested `artifact_id`
  (a token for one artifact cannot download another)
- rejects expired tokens
- returns a `Principal(subject, role, tenant_id, "artifact_dl_token")` on success,
  which is what lets `artifact_file()` resolve the correct per-tenant/per-user
  artifact directory without touching the user/session database at all

`require_artifact_principal` (the new route dependency) tries the `dl_token`
query parameter first; if it is absent or fails verification, it falls back
unchanged to the existing `require_principal` JWT / API-key flow. **No
existing auth path was removed or weakened** — a request with no `dl_token`
and no `Authorization` header still gets a 401, exactly as before.

## Frontend download behavior

The frontend (`frontend/app.js`) already implemented a `fetch + blob`
download with `Authorization` headers for artifact links clicked inside the
chat panel (`downloadCopilotArtifact`, `COPILOT_ARTIFACT_PATH_RE`) — this was
pre-existing and required no changes. It remains the primary path for
in-app clicks; the new `dl_token` query parameter is what makes the link also
work for the previously-broken cases: opening in a new tab, or pasting the
URL directly into the browser.

## Tests added/updated

`tests/test_copilot_artifact_signed_download.py` (9 tests, via `TestClient`
against the real FastAPI app):
- endpoint still requires JWT/dl_token (401 with neither)
- JWT still works with no dl_token present (no regression)
- valid dl_token allows direct, unauthenticated-header download
- expired dl_token (negative TTL) is rejected
- dl_token minted for one artifact_id cannot download a different artifact_id
- malformed dl_token string is rejected (and `verify_artifact_download_token`
  returns `None` directly for malformed/empty input)
- `create_report_artifact`'s `download_url` includes `dl_token=`
- the dl_token never contains `SECRET_KEY` and is distinct from a real
  session JWT for the same user

`tests/test_golden_real_conversations.py`: widened the existing artifact-link
regex to accept the query string.

## Commands run

```
python -m compileall backend tests
python -m unittest tests.test_copilot_artifact_signed_download -v
python -m unittest tests.test_current_pdf_artifact_ux tests.test_frontend_api -v
python -m unittest discover tests
```

## Results

- `test_copilot_artifact_signed_download`: 9/9 passed
- `test_current_pdf_artifact_ux` + `test_frontend_api`: 16/16 passed
- Full suite (`unittest discover tests`): 1052/1052 passed

No frontend test command exists in this repo (no npm build/test setup) — the
existing `downloadCopilotArtifact` fetch+blob code path was inspected but not
exercised in a browser; that is stated explicitly rather than claimed as
tested.

## Remaining risks

- When an artifact link is *reused* later in a conversation (e.g. "full link
  ver də" / "link kimi ver"), the reused `download_url` still carries the
  original 5-minute-TTL token from creation time. If a user waits past that
  window before reusing the link, the link will 401 and they'd need to
  regenerate the report. Refreshing the token on reuse would need plumbing
  the current `Principal` into `artifact_session_fields` / the reuse render
  path; left out of this minimal fix.
- The frontend UI was not exercised in an actual browser (no Ollama/browser
  environment available here); only the backend contract and the existing
  intercepted-click code path were verified by reading and by tests.

## Confirmations

- No push performed.
- `main` branch was not touched — all work is on `copilotv2`.
