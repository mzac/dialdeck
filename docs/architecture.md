# Architecture

DialDeck is one container: a FastAPI app that serves a React phone, plus Asterisk running as a supervised child
process that does all the telephony.

```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA<br/>SIP.js phone]
  end
  subgraph Container["DialDeck container"]
    API[FastAPI<br/>auth · users · profiles · status]
    WS[/ws-sip proxy<br/>checks login cookie/]
    AST[Asterisk 22 LTS<br/>localhost only]
    DB[(SQLite /data)]
    CONF[(/tmp generated config<br/>decrypted secrets)]
  end
  PBX[Your PBX / provider]

  UI -- JSON + cookie --> API
  UI -- SIP over WSS --> WS --> AST
  UI <-. WebRTC audio (DTLS-SRTP, UDP 10000-10099) .-> AST
  API --> DB
  API -- renders + reloads --> CONF --> AST
  API -- AMI (status) --> AST
  AST <-- SIP/RTP --> PBX
```

| Layer | Tech | Where |
|---|---|---|
| Frontend | React 19, TypeScript 7, Vite 8, Tailwind 4, Zustand 5, SIP.js 0.21 | `frontend/src` |
| Phone engine | SIP.js wrapper outside React, so page changes never drop a call | `frontend/src/phone/engine.ts` |
| API | Python 3.15, FastAPI, Pydantic v2 | `backend/api` |
| Gateway | Asterisk 22 LTS from Alpine 3.24 (PJSIP, WebRTC, Opus, SRTP) | `backend/asterisk` |
| Storage | SQLite (SQLAlchemy async) | `backend/models.py` |
| Auth | bcrypt + JWT in an httpOnly cookie | `backend/auth.py` |

## Two call legs per call

Each SIP profile becomes two Asterisk endpoints:

- `pN-web`: the **browser leg**. WebRTC (`webrtc=yes`: ICE, DTLS-SRTP), Opus or G.711, over the WebSocket. Its
  password is random, kept in memory only, and rotated whenever the profile is saved.
- `pN-up`: the **upstream leg**. Plain SIP to the PBX, registering with the user's real credentials and their chosen codecs.

Asterisk bridges the two and transcodes only when the codecs differ (typically Opus ↔ G.711).

## Isolation

Each profile gets its own dialplan contexts. `pN-web` lands in `pN-out`, which can only `Dial(…@pN-up)`. Calls
arriving on `pN-up` land in `pN-in`, which can only ring `pN-web`. No shared contexts or includes, so one user's
browser can't place calls on another user's account. Tested in `tests/test_render.py`.

## Secrets

- SIP passwords: AES-256-GCM in SQLite, with the key derived from `SECRET_KEY`. Never returned by the API.
- Generated Asterisk config (with decrypted passwords) lives in `/tmp/dialdeck-asterisk`, a tmpfs on Kubernetes.
  It's rebuilt at start and never persisted.
- Asterisk's HTTP/WebSocket and AMI listen on 127.0.0.1 only. AMI uses a random password per start.
- Profile fields are validated strictly, and values are escaped, before they reach a config file (`backend/schemas.py`, `render.esc`).

## Config changes

Saving a profile rewrites `pjsip_profiles.conf` and `extensions_profiles.conf` atomically, then runs
`module reload res_pjsip.so` and `dialplan reload` through the Asterisk CLI socket. A lock serialises this. If the
reload fails, the previous files are restored.
