---
name: cw-new-ui
description: Project map for CW-New-Ui (React/Vite tenant portal, per-tenant static HTML apps, Jordan live inbox, jordan-assistant FastAPI/Lambda backend, S3+CloudFront deploy). MUST be loaded first for ANY task in this repo (UI tweaks, sidebar/CSS, login, routing, Jordan inbox, sign-off, documents, backend API, deploy, AWS). It replaces re-exploring the repo.
---

# How to use this skill (saves tokens)
- Load this at the start of every task here; answer from this map. Do **not** run broad Glob/Grep/Explore sweeps or `git ls-files` to learn the layout; it is all below.
- Go straight to the file in the table, then Grep one short pattern (landmarks below). Never Read `Capital Program Manager/index.html` whole (1.8 MB).
- Skip `node_modules/`, `dist/`, `.git/` always.
- Only update this skill when structure/landmarks change (the AUTO block regenerates itself via hook).

# CW-New-Ui project map

React 18 + Vite 5 + react-router-dom 6. Plain JS (no TypeScript). Run: `npm run dev` (http://localhost:5173), build: `npm run build`.

**Env quirk:** a Windows Application Control policy blocks Rollup's native `.node` file, so `package.json` has `overrides: { rollup: "npm:@rollup/wasm-node@^4.24.0" }`. Do not remove it. If installs/builds fail with `ERR_DLOPEN_FAILED`, that's why. Never try to bypass the policy otherwise.

## Flow
1. `/` Home: card per tenant (ContextWeave title, orange theme).
2. Click card -> `/login/<slug>` (e.g. `/login/capital-program-manager`).
3. Login (dummy auth, any non-empty email+password) -> generates random key -> `/app/<key>`.
4. `/app/<key>` fetches the tenant's static `index.html`, string-replaces the demo user with the logged-in user, shows it full-screen in an `<iframe srcDoc>`. Address bar never shows the folder or index.html.
5. Logout button (header top-right inside the tenant html) -> `CW.logout()` clears session keys and sends top window to `/`.

## Files
| Path | Role |
|---|---|
| `src/tenants.js` | Tenant registry: `{ id, slug, folder, name, description }`. **Add a tenant here** + create `public/tenants/<folder>/index.html`. |
| `src/main.jsx` | Router: `/`, `/login/:tenantSlug`, `/app/:key`, `*` -> `/`. |
| `src/Home.jsx` | Tenant cards (navigate to `/login/${t.slug}`). |
| `src/Login.jsx` | Login form; on submit: clears `cw_last_view`, makes `key = crypto.randomUUID()` (no dashes), stores `user` and `session:<key>` = `{email, tenantId}` in **sessionStorage**, navigates to `/app/<key>`. |
| `src/App.jsx` | Reads `session:<key>` (else redirect `/`), fetches `/tenants/<folder>/index.html`, replaces `dana.whitfield@northlinewater.com`, `dana.whitfield.home@example.net`, `Dana Whitfield`, `\bDana\b` with user's email / name-from-email / first name, renders iframe `srcDoc`. Name = email local-part, `._-` -> spaces, title-cased. Unsafe chars `<>&"'\`\\` stripped. |
| `src/styles.css` | Portal theme. Vars match the app: `--acc:#E8590C`, `--ink:#16181D`, `--soft:#F3F4F6`, `--line:#E6E8EC`. Font Inter. |
| `public/tenants/Capital Program Manager/index.html` | Tenant 001 app: ~900 KB single-file ContextWeave demo (data bundle `window.CW_BUNDLE` inline). Folder name has spaces (URL-encoded in fetch). |
| `public/tenants/GIS Migration Analyst/index.html` (tenant-002, GIS html); `tenant-003..004/index.html` | Dummy placeholder pages (still show Logout link + email via sessionStorage `user`). |
| `src/tenants/capital-program-manager/jordanService.js` | Client for the Jordan Lambda API (`VITE_JORDAN_API_URL`); exports listed in the auto snapshot. |
| `scripts/deploy.ps1` | `npm run deploy`: build, S3 sync (html `no-cache`), CloudFront invalidation. Bucket/distribution/profile in the auto snapshot. If SSO expired: `aws sso login --profile <profile>`. |
| `jordan-assistant/` | Python backend (see section below). |
| `dist/` | Build output; ignore, never edit. |

## Editing the big tenant html (`Capital Program Manager/index.html`)
It's huge: **never Read it whole**. Use Grep with a short pattern and `cut`/limited context, then Edit with a unique snippet. Python edits: always `encoding='utf-8'`.

Landmarks (grep these strings, line numbers drift):
- `body.navc` : collapsed-sidebar styles (`.brand`, `.navtog`; wordmark `.gdocs` hidden when collapsed).
- `:root{--bg:` CSS vars (accent orange `--acc:#E8590C`).
- `data-a="restart"` in `topH`/`right` : header buttons: "Test as someone else", "Start again", **Log out** (`onclick="CW.logout()"`, lock icon).
- App state is in `localStorage` under `const KEY` (CPM `cw_cpm_state_v7`, GIS `cw_gma_state_v4`; not tenant-scoped). `CW.logout()` removes `KEY` and the `cw_*`/session keys in sessionStorage.
- Not in the current html (present in the first commit, gone since about 21 Dec 2026): `cw_last_view` restore on reload, per-tenant state key, full-width `.wrap`. Do not assume them; restore only if the user asks.

## New html delivered for a tenant: ALWAYS keep the portal features (user's standing rule)
A delivered html (e.g. `*_all_in_one.html` in Downloads) is a raw build **without** our features. **Never copy it over `index.html` directly.** These must survive every upload, without the user having to ask:
1. **Log out**: header button + `CW.logout()`.
2. **Logged-in user** in the sidebar footer (`CW.me` reads `window.CW_USER`; App.jsx injects it).
3. **Sidebar**: "ContextWeave" wordmark hidden when collapsed.
4. **Live Gmail + Google Chat inbox**: the `/* Jordan Live Inbox` script (chains, document viewer, sign-off, refresh; built-in demo conversations hidden, `SHOW_DEMO_INBOX = false`).

Steps (touch only the tenant the user named):
1. Confirm which file is newest (`ls -lt ~/Downloads/*.html`; copies get a ` (1)` suffix). A requirements PDF alone is not the build: ask for the html.
2. `node .claude/scripts/apply-portal-features.mjs "<new.html>" "public/tenants/<Folder>/index.html"` (copies features from the current page, writes only if all are present).
3. If it fails, three-way merge: base = the **previous raw** delivery, `git merge-file <copy of current> <base> <new>` (LF line endings on all three).
4. `git diff` to see the current page's other customisations against the previous raw delivery, if available, and carry over any the script does not know. When a new portal feature is added later, add it to the list above **and** to the script.
5. Verify: `npm run build`; then in a browser (headless Edge works, inject `window.CW_USER` + a fake `window.CW_JORDAN_DATA` after `<head>`): every view has `[data-a="logout"]` and the email in `.me`, the inbox shows the fake record and `[data-a="jordanrefresh"]`, `.gdocs` hidden when collapsed, no script errors.
6. Tell the user about new demo inbox features that the live inbox hides, and if the state key version changed (old browser state is not reused).

## GIS html: 24 Dec 2026 journey update (applied; change log G-18 to G-35)
Adds setup step 1 (Drive, upload, team CSV), Settings > Role access, six setup steps with per-person sharing rules, Take over + Talk to Jordan in the inbox, kinds-of-task table for new routines, role Dashboard, live Home, Add to routine, bundled logos, "agentic employee". State key `cw_gma_state_v4`. **Take over / Talk to Jordan exist only on the built-in demo conversations, which the live inbox hides**; live conversations use `convReader` and do not have them. Rules for GIS content: English only, no em/en dashes, the role never writes to GIS/ADMS/Maximo/CIS.

## CPM html: 24 Dec 2026 journey update (applied from the delivered all-in-one)
Same journey as the GIS update above, with Capital Program Manager content; same live-inbox caveat for Take over / Talk to Jordan. Hand edit to carry over on each CPM upload: "Katya's request for Kestrel Valley from 9 October." (delivery says "... 9 October is below."; 2 places in `CW_BUNDLE`).

## Adding / wiring a new tenant html (tenant-003, tenant-004, ...) — do this automatically, no re-prompting
When the user drops in a new tenant html (copy it to `public/tenants/<Folder Name>/index.html`, set folder/slug/name in `src/tenants.js`, rename the placeholder folder), always apply these 3 things to it (reference implementation: `GIS Migration Analyst/index.html`; same code as Capital Program Manager). Grep each landmark, edit with a unique snippet, python with `encoding='utf-8'`:
1. **Logged-in user shown**: `App.jsx` already injects `window.CW_USER={name,email}` into every tenant. The html's `CW.me` (grep `CW.me = function`) must read `window.CW_USER` (`u.name || p.name`, `u.email || p.email`) and the sidebar footer `class="me"` must render `me.name`/`me.email`. If the html hard-codes a persona, make `CW.me` use `CW_USER` first.
2. **Log out button**: in `topH` (grep `function topH`) set `const right = '<button class="btn sm" data-a="logout" onclick="CW.logout()" title="Log out" aria-label="Log out">' + ic('lock') + 'Log out</button>';` and add, just before `function render() {`:
```js
CW.logout = function () {
  try { localStorage.removeItem(KEY); localStorage.removeItem('cw-routine-studio.chat-mode'); } catch (e) { }
  try { Object.keys(sessionStorage).forEach(function (k) { if (k === 'user' || k.indexOf('session:') === 0 || k.indexOf('cw_') === 0) sessionStorage.removeItem(k); }); } catch (e) { }
  try { (window.top || window).location.href = '/'; } catch (e) { window.location.href = '/'; }
};
```
(`KEY` = the html's own localStorage state key const; use whatever it is named. Confirm `ic('lock')` exists, else drop the icon.)
3. **Hide "ContextWeave" wordmark when sidebar collapsed**: ensure CSS `body.navc .brand .gdocs,body.navc nav.side .gdocs{display:none}` exists (right after the `body.navc .brand{flex-direction:column...}` rule).
Tenant-002 = GIS Migration Analyst (done). Update the tenant table via the AUTO block (regenerates) and the file map above.

### Live Gmail/Chat inbox per tenant (done for tenant-001 and tenant-002 GIS)
- Per-tenant service lives in `src/tenants/<name>/` (`capital-program-manager/jordanService.js`, `gis/gisService.js`; each exports fetch/refresh/signOff/fetchDoc, API base from `VITE_<NAME>_API_URL`). Register it in `src/tenants/services.js` keyed by tenant id; `App.jsx` picks it via `serviceFor(tenantId)` (no change to App.jsx needed per tenant).
- In the tenant html, paste the self-contained `<script>` block that starts with `/* Jordan Live Inbox` (CPM html, ~line 6030 to its `</script>`) just before `<script>CW.boot("start");</script>`. It needs `CW.V.inbox`, `CW.chi`, `CW.traceH`, `CW.fileIcon`, `CW.saveFile`. GIS has it.
- GIS data separation is backend-side: deploy a second jordan-assistant instance with `S3_PREFIX=assistants/gis/`, then set `VITE_GIS_API_URL`. Until then GIS falls back to the Jordan API URL.

## Jordan live inbox (Capital Program Manager)
Data flow: S3 -> `jordan-assistant` Lambda API -> `jordanService.js` -> `App.jsx` -> iframe.
- `App.jsx` fetches the tenant html + Jordan history in parallel and injects `<script>window.CW_JORDAN_DATA=...</script>` (plus user script) right after `<head>` before `srcDoc`.
- The iframe talks to the host via `postMessage`; `App.jsx` proxies to the API: request/response pairs (`X` -> `X_RESULT`, refresh -> `JORDAN_DATA`); full list in the auto snapshot. Add a new API call = new `*Jordan*` fn in jordanService.js + new message pair in App.jsx + handler in the html.
- In the html grep `CW_JORDAN_DATA`, `JORDAN_DOC`, `JORDAN_REFRESH` (~line 6000-6600) for the live inbox, email chains, document viewer, sign-off banner. Built-in demo conversations are hidden in the live Jordan inbox.

## jordan-assistant backend (Python, FastAPI + AWS Lambda)
- `app/main.py` FastAPI app (CORS from `INBOX_ALLOWED_ORIGIN` + localhost:5173); routers in `app/api/` (exact routes in the auto snapshot). Public sign-off needs `PUBLIC_SIGNOFF_ENABLED`; the webhook is HMAC-signed with `CW_WEBHOOK_SECRET`.
- `app/lambda_api.py` (API Lambda, `Dockerfile.lambda`), `app/lambda_worker.py` + `app/worker.py` (poller: Gmail/Chat -> process -> reply; replies only if `REPLY_ENABLED`).
- Services, integrations and scripts are listed in the auto snapshot. Config: `app/config.py` + `.env.example`. Tests: `jordan-assistant/tests` (pytest).

## Conventions / gotchas
- Demo persona is "Dana Whitfield" hard-coded across the html (~260 refs incl. inline JSON). Don't edit them in the file; `App.jsx` substitutes at load. New demo-persona strings are covered automatically if they use the same name/email.
- Lowercase `dana` ids in the data are deliberately **not** replaced (they're internal ids).
- Folder URLs are hidden by design; don't expose `/tenants/...` in navigation. (Direct URL still works, it's cosmetic only.)
- Auth is a placeholder; replace in `Login.jsx` `submit` with a real API.
- After renaming a folder, restart `npm run dev`.

## Verify after changes
`npm run build` (must pass). Manual: `npm run dev` -> click card -> login -> check URL is `/app/<key>`, sidebar shows email, Log out returns to `/`.

<!-- AUTO:START (generated by .claude/scripts/update-skill.mjs; do not edit by hand) -->
## Auto-generated snapshot

**Scripts:** `npm run dev`, `npm run build`, `npm run preview`, `npm run deploy`  
**Deps:** react@^18.3.1, react-dom@^18.3.1, react-router-dom@^6.26.0  
**Overrides:** {"rollup":"npm:@rollup/wasm-node@^4.24.0"}  
**Routes:** `/`, `/login/:tenantSlug`, `/app/:key`, `*`

**Tenants** (`src/tenants.js`):

| id | slug | folder | name |
|---|---|---|---|
| tenant-001 | capital-program-manager | Capital Program Manager | Capital Program Manager |
| tenant-002 | gis-migration-analyst | GIS Migration Analyst | GIS Migration Analyst |
| tenant-003 | initech | tenant-003 | Initech |
| tenant-004 | umbrella | tenant-004 | Umbrella |

**API routes** (`jordan-assistant/app/api`): POST `/api/v1/admin/approvals/{record_id}` (approvals.py); GET `/api/v1/public/documents/{filename}` (documents.py); GET `/health/live` (health.py); GET `/health/ready` (health.py); GET `/api/v1/inbox` (inbox.py); GET `/api/v1/inbox/chat` (inbox.py); GET `/api/v1/inbox/gmail` (inbox.py); GET `/api/v1/admin/inbox/users` (inbox.py); GET `/api/v1/admin/inbox` (inbox.py); GET `/api/v1/public/history` (inbox.py); POST `/api/v1/public/sign-off` (signoff.py); POST `/api/v1/webhooks/context-weave/sign-off` (webhooks.py)

**jordanService.js exports:** `fetchJordanData`, `signOffJordan`, `fetchJordanDocument`, `refreshJordanData`

**iframe postMessage types** (`src/App.jsx`): `JORDAN_REFRESH`, `JORDAN_DATA`, `JORDAN_SIGNOFF`, `JORDAN_SIGNOFF_RESULT`, `JORDAN_DOC`, `JORDAN_DOC_RESULT`

**Deploy** (`scripts/deploy.ps1`): s3://contextweave.vriodigital.ai/dist, CloudFront `EJW3IPXHD8GQW`, AWS profile `VRIO_AWS_ADMINISTRATOR-092457723885`

**Backend env vars** (`jordan-assistant/.env.example`): `APP_ENV`, `AWS_REGION`, `AWS_PROFILE`, `S3_BUCKET`, `S3_PREFIX`, `QUESTIONS_KEY`, `ATTACHMENTS_PREFIX`, `GOOGLE_SECRET_ID`, `ASSISTANT_EMAIL`, `ASSISTANT_DISPLAY_NAME`, `WORKSPACE_DOMAIN`, `ALLOWED_USERS`, `ADMIN_EMAILS`, `POLL_INTERVAL_SECONDS`, `QUESTION_CACHE_TTL_SECONDS`, `REPLY_ENABLED`, `INBOX_ALLOWED_ORIGIN`, `INBOX_GOOGLE_OIDC_CLIENT_ID`, `DEFAULT_CHAT_DELAY_SECONDS`, `DIRECTORY_LOOKUP_ENABLED`, `CW_WEBHOOK_SECRET`, `PUBLIC_SIGNOFF_ENABLED`

**jordan-assistant/app/services:** approvals, attachments, history, matcher, processing_state, processor, scenario_loader  
**jordan-assistant/app/integrations:** cache, chat, directory, gmail, google_auth, s3  
**jordan-assistant/scripts:** authorize_google, consolidate_history, migrate_history, seed_sample_data, upload_fixtures, verify_google

**Source tree** (`src/`, `public/tenants/`, `.claude/`):

```
src/
  App.jsx
  Home.jsx
  Login.jsx
  main.jsx
  styles.css
  tenants/
    capital-program-manager/
      jordanService.js
    gis/
      gisService.js
    services.js
  tenants.js
public/tenants/
  Capital Program Manager/
    index.html (2684 KB)
  GIS Migration Analyst/
    index.html (3845 KB)
  tenant-003/
    index.html
  tenant-004/
    index.html
.claude/
  scripts/
    apply-portal-features.mjs
    update-skill.mjs
  settings.json
  skills/
    cw-new-ui/
      SKILL.md
scripts/
  deploy.ps1
```
<!-- AUTO:END -->

## Keep this file current
When you add/rename routes, tenants, files, or landmarks above, update this skill in the same change.
