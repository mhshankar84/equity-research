# Network troubleshooting

Before blaming "the network is broken", check these separately — they fail
differently and the fixes have nothing in common.

## 1. `InvalidURL: Invalid port: ':1]'` — a proxy env var, not the network

This is **not** a network outage and **not** an IPv6 quirk in `NO_PROXY`. `no_proxy`
entries are never parsed as URLs, so `[::1]` there is harmless (verified against httpx
0.29.0).

The error is produced by an **unbracketed IPv6 literal in a proxy URL**. The `]` is
read as the start of a port, giving the port string `:1]`:

```python
httpx.URL("http://::1]")   # InvalidURL: Invalid port: ':1]'   <- the signature
httpx.URL("http://[::1])   # parses fine
```

Only `trust_env=True` (httpx's default) is affected, because that is what makes it read
`HTTP_PROXY`/`HTTPS_PROXY`. The same environment breaks `requests`, `urllib` and
anything else that honours the vars — which is why unrelated tools fail together and
the fault looks environmental.

Find and fix it:

```bash
env | grep -i proxy          # look for http://user@::1:8080  (missing brackets)
```

Either bracket it (`http://user:pw@[::1]:8080`) or unset it for the process. To prove
the library is not at fault, set `trust_env=False` and retry: if the URL error
disappears you have found it.

## 2. Real HTTP status codes — the host is up, it just refuses you

These are *not* network failures and retrying will not help:

| Host | Seen | Meaning |
|---|---|---|
| `www.nseindia.com` | 403 | Needs a browser `User-Agent` and session cookies |
| `www.ccilindia.com` | 403 / 503 | Blocks datacentre IPs; `test_live_ccil_yield_is_plausible` fails here |
| `nsearchives.nseindia.com` | 404 | Only serves file paths, not the root |

## 3. Checking state without network

The offline suite must always pass and never touches the network:

```bash
pytest tests/ -q              # 214 passed — this is the one that must stay green
pytest tests/ -q -m network   # 10 tests; failures here mean host access, not a bug
```

`pytest -m network` reaching 9/10 with only CCIL failing is a **host-side block**, not a
regression. NSE discovery and XBRL pulls depend on the same headers/cookies.
