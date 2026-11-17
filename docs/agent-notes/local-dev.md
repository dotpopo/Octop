# Local development instance

How to run a second Octop on the same machine without touching the one the user is
using. Five environment traps, each with the command that settles it.

## The shape

| Piece | Value |
|---|---|
| Backend | repo `.venv`, port `8089` |
| Frontend | `npx vite` on `5174`, proxy target from `VITE_API_PORT` |
| Database | a copy, so the dev instance never writes the live one |
| `OCTOP_HOME` | its own directory, because the live instance owns `data/logs` |

## Start

```bash
# 1. copy the control plane
mkdir -p D:/2026/Octop/dev && cp D:/2026/Octop/data/octop.db D:/2026/Octop/dev/
cp D:/2026/Octop/data/octop.db-wal D:/2026/Octop/dev/ 2>/dev/null || true
cp D:/2026/Octop/data/octop.db-shm D:/2026/Octop/dev/ 2>/dev/null || true

# 2. give the dev instance a home of its own
mkdir -p D:/2026/Octop/dev/home/browser-profiles/default
cmd //c "mklink /J D:\2026\Octop\dev\home\agents D:\2026\Octop\data\agents"

# 3. run from the repo, not from data/portable
cd D:/2026/Octop/Octop
OCTOP_HOME=D:/2026/Octop/dev/home \
OCTOP_DATABASE_SQLITE_PATH=D:/2026/Octop/dev/octop.db \
./.venv/Scripts/python.exe -m octop run --port 8089 --host 0.0.0.0

# 4. frontend
cd dashboard && VITE_API_PORT=8089 npx vite --host 127.0.0.1 --port 5174
```

`--host 0.0.0.0` is required when a WSL box or a Linux test box has to reach it. A tunnel
(Cloudflare, ngrok) works with loopback.

## Five traps

1. **Never run the repo package against the live data directory.** The live server holds
   `data/logs/octop.log`. When the log rolls over, `os.rename` fails with `PermissionError`,
   the exception lands inside the boot task, and **every agent stays unloaded** while
   `/api/health` still returns 200. Symptom: `agent '<id>' not running` on every turn.
   `OCTOP_LOG_MAX_BYTES` only stops size rotation, not the daily one. Give the dev instance
   its own `OCTOP_HOME`.
2. **A brand-new `OCTOP_HOME` deletes the shared browser profile.** Startup calls
   `rmtree(~/.harness-browser/profiles/default)` when the new home has none, which the sandbox
   blocks, aborting startup. Pre-create `home/browser-profiles/default` first.
3. **Agent workspaces live under `OCTOP_HOME/agents`.** Junction it to the real `data/agents`
   or all 20 agents start with no workspace. Side effect: expert skill packages under
   `home/skill-packages` are outside those workspaces, so experts that ship skills fail to
   start. Harmless for roster work, fatal for skill work.
4. **Boot is progressive.** `agents_ready` climbs from 0 to 20 over ~30 seconds. Testing at
   second 5 reports a false failure. Poll `/api/health` until it stops climbing.
5. **Versions differ.** The repo is `1.0.3b6` with harness `1.0.10`; `data/portable/packages`
   is `1.0.3b4` with harness `1.0.8`. Copying files between them breaks. Run the repo source.

## Auth without a password

The dashboard stores its JWT in `localStorage.auth_token`. Mint one from the control plane:

```python
import jwt, sqlite3, time
c = sqlite3.connect("file:D:/2026/Octop/dev/octop.db?mode=ro", uri=True)
secret = bytes(c.execute("SELECT v FROM secrets WHERE k='jwt'").fetchone()[0])
uid, name, role, mfa, pwd = c.execute(
    "SELECT id, username, role, mfa_version, password_version "
    "FROM users WHERE disabled=0 ORDER BY (role='admin') DESC, id LIMIT 1"
).fetchone()
now = int(time.time())
token = jwt.encode(
    {"sub": str(uid), "uname": name, "role": role, "purpose": "access",
     "iat": now, "exp": now + 14400, "mfa_version": mfa, "password_version": pwd},
    secret, algorithm="HS256")
```

Inject it as `localStorage.auth_token`, then reload. For Bombadil, see
`docs/agent-notes/bombadil.md` §6.

## Before you trust a screenshot

1. `python scripts/check_ui_artifact.py --marker <string from your change>` proves the served
   entry contains your code. A build that exits 0 can still leave `index.html` pointing at an
   older chunk; `assets/` accumulates 20+ `index.*.js` files.
2. Unregister the service worker and clear caches, or the old shell keeps serving:
   `await navigator.serviceWorker.getRegistrations()` then `unregister()`.
3. `uv run python scripts/smoke_chat.py --port 8089 --db <copy>` proves one real turn works
   before you blame the UI.

## Skill packages

`OCTOP_HOME` decides where skill packages are read from. A dev home without
`skill-packages/` makes every expert that carries a package fail at startup,
and the chat page then shows a full-screen failure instead of the thread.
Link the real directory in:

```bash
cmd //c "mklink /J D:\2026\Octop\dev\home\skill-packages D:\2026\Octop\data\skill-packages"
```

The same rule applies to `agents/`: a fresh home has no workspaces, so link
that one too before starting.
