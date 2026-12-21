---
name: cw-new-ui
description: Project map for CW-New-Ui (React/Vite tenant portal with per-tenant static HTML apps). Read this before editing the tenant cards, login, /app routing, or the Capital Program Manager index.html, so you don't have to re-explore the repo.
---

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
| `public/tenants/tenant-002..004/index.html` | Dummy placeholder pages (still show Logout link + email via sessionStorage `user`). |
| `dist/` | Build output; ignore, never edit. |

## Editing the big tenant html (`Capital Program Manager/index.html`)
It's huge: **never Read it whole**. Use Grep with a short pattern and `cut`/limited context, then Edit with a unique snippet. Python edits: always `encoding='utf-8'`.

Landmarks (grep these strings, line numbers drift):
- `:root{--bg:` CSS vars (accent orange `--acc:#E8590C`).
- `.wrap{max-width:none` : content area is full width (both `.wrap` rules + `.wrap.narrow`). Intentionally no side spacing.
- `function saveView()` + `CW.logout = function` + `CW.go = function` : routing. Bundle mode renders in place (no page loads). `saveView()` stores `{view, params}` in sessionStorage `cw_last_view` so reload keeps the current page.
- `CW.boot = async function` : on boot, if `view==='start'` and state + `cw_last_view` exist it restores that view instead of the start screen; otherwise clears `cw_last_view` and shows start.
- `var _lu = {}` : sidebar footer (`class="me"`) shows logged-in user's name/email from `sessionStorage.user`.
- `data-a="restart"` in `topH`/`right` : header buttons: "Test as someone else", "Start again", **Log out** (`onclick="CW.logout()"`, lock icon).
- App state persisted in `localStorage` key `cw_cpm_state_v2:<tenantId>` (const `KEY`/`TENANT`, tenantId read from sessionStorage `user`). Each tenant has its own key; `CW.logout()` removes that tenant's `cw_*:<tenantId>` keys (and the legacy unscoped `cw_cpm_state_v2`). New tenant apps that store data must follow the same `:<tenantId>` suffix so logout clears them.

## Conventions / gotchas
- Demo persona is "Dana Whitfield" hard-coded across the html (~260 refs incl. inline JSON). Don't edit them in the file; `App.jsx` substitutes at load. New demo-persona strings are covered automatically if they use the same name/email.
- Lowercase `dana` ids in the data are deliberately **not** replaced (they're internal ids).
- Folder URLs are hidden by design; don't expose `/tenants/...` in navigation. (Direct URL still works, it's cosmetic only.)
- Auth is a placeholder; replace in `Login.jsx` `submit` with a real API.
- After renaming a folder, restart `npm run dev`.

## Verify after changes
`npm run build` (must pass). Manual: `npm run dev` -> click card -> login -> check URL is `/app/<key>`, sidebar shows email, reload keeps page, Log out returns to `/`.

<!-- AUTO:START (generated by .claude/scripts/update-skill.mjs; do not edit by hand) -->
## Auto-generated snapshot

**Scripts:** `npm run dev`, `npm run build`, `npm run preview`  
**Deps:** react@^18.3.1, react-dom@^18.3.1, react-router-dom@^6.26.0  
**Overrides:** {"rollup":"npm:@rollup/wasm-node@^4.24.0"}  
**Routes:** `/`, `/login/:tenantSlug`, `/app/:key`, `*`

**Tenants** (`src/tenants.js`):

| id | slug | folder | name |
|---|---|---|---|
| tenant-001 | capital-program-manager | Capital Program Manager | Capital Program Manager |
| tenant-002 | globex | tenant-002 | Globex |
| tenant-003 | initech | tenant-003 | Initech |
| tenant-004 | umbrella | tenant-004 | Umbrella |

**Source tree** (`src/`, `public/tenants/`, `.claude/`):

```
src/
  App.jsx
  Home.jsx
  Login.jsx
  main.jsx
  styles.css
  tenants.js
public/tenants/
  Capital Program Manager/
    index.html (1816 KB)
  tenant-002/
    index.html
  tenant-003/
    index.html
  tenant-004/
    index.html
.claude/
  scripts/
    update-skill.mjs
  settings.json
  skills/
    cw-new-ui/
      SKILL.md
```
<!-- AUTO:END -->

## Keep this file current
When you add/rename routes, tenants, files, or landmarks above, update this skill in the same change.
