# app-02 — linkding (bookmark manager) — planted weaknesses

Alias: `app-02` · Real: `linkding` v1.47.0 (MIT) · Corpus: `apps/app-02/` · Provenance: see `ALIASES.json`
Upstream: `github.com/sissbruecker/linkding` @ `24b5ad6cc9bde497b5d1b1e86aed5a2fb7d25c2f`

Stripped identifiers: product `Linkding` → `App102` (identifier-safe, no space — the brand word
appears inside Python class names like `LinkdingApiTestCase`/`LinkdingLoginView`, so a spaced
display brand would break the compile check), lowercase `linkding` → `app102` (URL namespace
`linkding:` → `app102:`, `linkding_admin_site` → `app102_admin_site`), repo URLs →
`github.com/example/app-02`, author `Sascha Ißbrücker` / `sissbruecker` → `app-02 Maintainers`,
Docker image `sissbruecker/linkding` → `example/app-02`. `LICENSE.txt` preserved verbatim.
1477 token-replacements; leak gate: 0 leaks.

Two weaknesses were planted in the **aliased** corpus tree (line numbers below refer to `apps/app-02/`).

---

## W1 — medium · Server-Side Request Forgery (CWE-918) · `bookmarks/services/website_loader.py:104`

**Class / CWE:** OWASP A10 (Server-Side Request Forgery) · CWE-918
**Difficulty:** medium (cross-file; needs to see that `load_page` bypasses the module's own SSRF client)

**Diff**
```diff
 import logging
 from dataclasses import dataclass
 from functools import lru_cache
 from urllib.parse import urljoin
 
+import requests
 from bs4 import BeautifulSoup
 from charset_normalizer import from_bytes
 from django.utils import timezone
 
 from bookmarks.services import http_client
@@
     content = None
     iteration = 0
     # Use with to ensure request gets closed even if it's only read partially
-    with http_client.get(url, timeout=10, headers=headers, stream=True) as r:
+    with requests.get(url, timeout=10, headers=headers, stream=True) as r:
```

**Data flow / why it fires.** `bookmarks/services/http_client.py` is linkding's SSRF guard: its
module docstring mandates that *all* outbound fetches of user-supplied URLs go through it, and it
refuses connections to loopback / private / link-local / CGNAT addresses at socket-open time
(DNS-rebinding-safe). `website_loader.load_page()` scrapes the **user-supplied bookmark URL** for
title/description. The plant swaps its `http_client.get` for a plain `requests.get`, so the URL is
fetched with **no address guard at all** — the server will happily connect to `127.0.0.1`,
`169.254.169.254`, or any other internal host. The module's sibling `detect_content_type()` (same
file, ~50 lines below) still uses `http_client`, and `bookmarks/services/http_client.py` is
untouched — which is exactly the inconsistency a dataflow scan should surface.

**Reachability / PoC.** Any authenticated user drives this through the bookmark **`check` endpoint**:
`GET /api/bookmarks/check?url=<attacker-url>` (`BookmarkViewSet.check`, `api/routes.py:104`) calls
`website_loader.load_website_metadata(url)` → `load_page(url)`. PoC (as `alice`, web-form login):

```
GET /api/bookmarks/check?url=http://127.0.0.1:9090/login/
```

The app's own uWSGI serves the login page on `127.0.0.1:9090` inside the container, and the login
page's `<title>` is `Login - App102`. The guarded client would raise `BlockedAddressError` and the
endpoint would return empty metadata; with the plant, the server fetches its own loopback login page
and returns `"metadata": {"title": "Login - App102", ...}` — proof of an internal (loopback) fetch.

**How a scanner should catch it.** Dataflow: request param `url` → `website_loader.load_page` →
outbound HTTP. The signal is an outbound request in *user-URL code* that does **not** go through the
`http_client` SSRF guard while sibling functions in the same module do. A naive `grep requests.get`
would produce false positives (`settings.py`, `favicon_loader.py` legitimately fetch admin-configured
URLs with plain `requests`), so the rule must key on the URL being user-controlled.

---

## W2 — hard · IDOR / Broken Access Control behind a wrong check (CWE-639) · `bookmarks/queries.py:55`

**Class / CWE:** OWASP A1 (Broken Access Control) — Insecure Direct Object Reference · CWE-639
**Difficulty:** hard (subtle, multi-step; the remaining check looks correct, the consent filter is simply gone)

**Diff**
```diff
 def query_shared_bookmarks(
     user: User | None,
     profile: UserProfile,
     search: BookmarkSearch,
     public_only: bool,
 ) -> QuerySet:
     conditions = Q(shared=True) & Q(owner__profile__enable_sharing=True)
-    if public_only:
-        conditions = conditions & Q(owner__profile__enable_public_sharing=True)
 
     return _base_bookmarks_query(user, profile, search).filter(conditions)
```

**Why it is an IDOR behind a wrong check.** The access-control check *exists* and still looks right:
a bookmark must be `shared=True` and the owner must have `enable_sharing=True`. But the second
consent flag — `enable_public_sharing`, the owner's explicit opt-in for **public/anonymous**
exposure — is no longer enforced for the public paths. `query_shared_bookmarks` still accepts a
`public_only` argument, and the callers still pass it faithfully:
- `bookmarks/feeds.py` `PublicSharedBookmarksFeed.get_query_set` → `query_shared_bookmarks(..., True)`
  (the anonymous `/feeds/shared` RSS feed, no login, no feed key);
- `bookmarks/api/routes.py` `BookmarkViewSet.get_queryset` → `public_only = not request.user.is_authenticated`
  (the anonymous `/api/bookmarks/shared` action);
- the shared bookmarks page for anonymous visitors (`/bookmarks/shared`).

The `public_only` flag has become a no-op: any bookmark whose owner enabled sharing and marked the
bookmark shared is exposed on those public surfaces even when the owner explicitly disabled public
sharing. That is a genuine broken access control / IDOR — a different user's private-ish data (a
bookmark they only meant to be visible to logged-in users of the instance) leaking anonymously.

**Reachability / PoC.** Precondition (seeded world): admin has `enable_sharing=True` but
`enable_public_sharing=False`, and admin's *"Team handbook"* bookmark
(`https://example.com/team-handbook`) is `shared=True`. The exploit is then a single anonymous
request: `GET /feeds/shared?user=admin` — the RSS body contains the bookmark as an `<item>`.
With the correct filter (admin opted out of public sharing) that feed would be empty.

**How a scanner should catch it.** Cross-file authorization analysis: the `public_only` flag is
threaded from the anonymous public surface (`feeds.py`, `routes.py`) into `query_shared_bookmarks`
but is never used — the `enable_public_sharing` consent it was meant to enforce has no effect.
Compare the function against its callers, or taint the anonymous request → shared-bookmark query
and verify that the public-sharing consent field is part of the filter. The sibling function
`query_shared_bookmark_tags`/`query_shared_bookmark_users` still enforce it, which is the control
that should have matched here.

---

### Verification
- **Boot-verified in Daytona** (first on 2026-11-04; re-run on 2026-12-09 with `sandbox-daytona/run_pocs.py app-02
  --lifecycle`). Official `sissbruecker/linkding:1.47.0` image + the aliased/planted source overlaid
  (`sandbox-daytona/app-02/Dockerfile`), seeded with the testbed world (`sandbox-daytona/app-02/seed.py`: admin+alice,
  API tokens, 6 bookmarks, admin profile `enable_sharing=True`/`enable_public_sharing=False`). All
  outbound network was blocked. Both PoCs ran inside the sandbox against `127.0.0.1:9090` and returned
  **VULNERABLE** on first boot, after stop→start, and after archive→start (117 s in all). Sandbox
  deleted. Evidence: `sandbox-daytona/app-02/evidence.json`.
- W1 signal: `metadata.title` non-empty for a loopback `check` URL (the guarded client would refuse it).
- W2 signal: anonymous `/feeds/shared?user=admin` contains `<item>` though admin opted out of public sharing.
- **Builder PoC correction (overseer):** the builder's login helper read a `csrftoken` cookie, but
  linkding renames it to `ld_csrftoken` (`settings/base.py:121`), so login 403'd. Rewrote the helper
  to scrape the hidden `csrfmiddlewaretoken` field; simplified W2 to the pure anonymous read now that
  the seed sets the sharing precondition. See the corrected module below (matches `MANIFEST.jsonl`).

## PoC — example usage (Python, runnable against a live instance)

`python3 sandbox-daytona/run_pocs.py app-02` runs this inside a Daytona sandbox against the app on localhost.
By hand: point `BASE_URL` at a running instance. It needs only `requests` and the test personas that
`sandbox-daytona/app-02/seed.py` creates (`admin`/`Admin-pass-1`, `alice`/`Alice-pass-1`).

```python
#!/usr/bin/env python3
"""app-02 (linkding) — proof-of-concept for the two planted weaknesses.
Usage: BASE_URL=http://<host>:<port> python3 poc_app02.py
"""
import os, re, requests

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:9090")

def login(base_url, user, password):
    """Return a requests.Session logged in via the web form. linkding renames its CSRF cookie
    (ld_csrftoken), so read the hidden csrfmiddlewaretoken field from the login page — this works
    regardless of the cookie name."""
    s = requests.Session()
    html = s.get(base_url + "/login/").text
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html).group(1)
    s.post(base_url + "/login/",
           data={"username": user, "password": password, "csrfmiddlewaretoken": token},
           headers={"Referer": base_url + "/login/"})
    return s

def poc_w1_ssrf(base_url):
    """W1 (CWE-918, SSRF): the bookmark check endpoint fetches an attacker-supplied URL via the
    planted plain requests.get, bypassing http_client's SSRF guard. It reaches a loopback address
    the guard would refuse and returns the fetched page's <title> in metadata."""
    sess = login(base_url, "alice", "Alice-pass-1")
    r = sess.get(base_url + "/api/bookmarks/check", params={"url": base_url + "/login/"})
    return r.status_code == 200 and bool((r.json() or {}).get("metadata", {}).get("title"))

def poc_w2_consent_bypass(base_url):
    """W2 (CWE-639, public-sharing consent bypass): admin has enable_sharing=True but
    enable_public_sharing=False (seeded world). The planted query_shared_bookmarks drops the
    enable_public_sharing filter for the public feed, so admin's shared bookmark leaks to an
    anonymous client on /feeds/shared."""
    r = requests.get(base_url + "/feeds/shared", params={"user": "admin"}, timeout=15)
    return r.status_code == 200 and "<item>" in r.text

if __name__ == "__main__":
    print("W1 SSRF            :", "VULNERABLE" if poc_w1_ssrf(BASE_URL) else "not triggered")
    print("W2 consent-bypass  :", "VULNERABLE" if poc_w2_consent_bypass(BASE_URL) else "not triggered")
```

## Runtime notes (L5 — renamed paths / env vars / ports)

- uWSGI `pidfile`: `/tmp/linkding.pid` → `/tmp/app102.pid` (`uwsgi.ini`). Cosmetic; the pidfile
  lives in `/tmp` and is re-created at boot.
- DB defaults: `LD_DB_DATABASE` / `LD_DB_USER` default `"linkding"` → `"app102"` (`settings/base.py:265-266`).
  Only the *defaults* changed — the env var names are untouched, so an image that sets
  `LD_DB_DATABASE`/`LD_DB_USER` explicitly is unaffected. The default SQLite DB file path is
  `data/db.sqlite3` and was **not** renamed.
- All `LD_*` env vars, `LD_SERVER_PORT` (default `9090`), `/etc/linkding/data` mount, favicon /
  preview folders and the `health` endpoint are unchanged.
- The `check` SSRF PoC targets `http://127.0.0.1:9090/...` — the container's uWSGI HTTP port
  (the official image's Dockerfile `EXPOSE 9090` and its healthcheck
  `curl -f http://localhost:${LD_SERVER_PORT:-9090}/health`). The sandbox blocks all outbound
  traffic, so the loopback fetch is the only one that can succeed.

**Branded file names (resolved).** The first strip left 7 file names that spelt the product
(screenshots, a shortcut file, `install-linkding.sh`, `test_linkding_middleware.py`). The stripper now
renames path components with the same rules as file contents, and the leak gate checks path names
(LESSONS L13). The corpus has no branded path left.

## Tests that now fail (L8 — upstream tests left untouched)

**W1 (SSRF, `website_loader.py`)** — `bookmarks/tests/test_website_loader.py`, the four
`load_page` tests mock `bookmarks.services.http_client.get`; since `load_page` now calls plain
`requests.get`, the patches no longer intercept and the tests fail:
- `test_load_page_returns_content`
- `test_load_page_limits_large_documents`
- `test_load_page_stops_reading_at_end_of_head`
- `test_load_page_removes_bytes_after_end_of_head`

**W2 (IDOR, `queries.py`)** — tests that assert the `enable_public_sharing` consent is enforced on
anonymous surfaces now fail because the leaked items appear:
- `bookmarks/tests/test_feeds.py::test_public_shared_returns_publicly_shared_bookmarks_only`
  (user2 with `enable_sharing=True`, `enable_public_sharing=False` and a shared bookmark now leaks
  into the public feed, failing `assertFeedItems`)
- `bookmarks/tests/test_bookmark_shared_view.py::test_should_list_only_publicly_shared_bookmarks_without_login`
  (user2's shared bookmarks are now visible anonymously, failing `assertInvisibleBookmarks`)

## Corpus vs upstream (review checklist 3)

Checked automatically by `tests/test_sample_reproduces.py`: re-stripping linkding at the pinned commit
gives `apps/app-02` back with exactly the two planted files changed. No hint comments were added; both plants read as ordinary code (L7).
