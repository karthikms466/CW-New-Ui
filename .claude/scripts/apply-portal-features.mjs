// Puts the portal features into a newly delivered tenant html.
// Usage: node .claude/scripts/apply-portal-features.mjs "<new.html>" "public/tenants/<Folder>/index.html"
// The second file is the CURRENT page: features are copied from it, then it is overwritten.
// Nothing is written unless every feature is present in the result.
import fs from 'node:fs'

const [, , newPath, targetPath] = process.argv
if (!newPath || !targetPath) { console.error('Usage: apply-portal-features.mjs <new.html> <current index.html>'); process.exit(2) }
const read = (p) => fs.readFileSync(p, 'utf8').replace(/\r\n/g, '\n')
const cur = read(targetPath)
let out = read(newPath)

const fail = (msg) => { console.error(`FAILED, ${targetPath} left unchanged: ${msg}`); process.exit(1) }
const grab = (re, what) => (cur.match(re) || fail(`current page has no ${what}; use the three-way merge (see SKILL.md)`))[0]
// String slicing, not replace(), so "$" inside the inserted code stays literal.
const insert = (anchor, text, what) => {
  const i = out.indexOf(anchor)
  if (i < 0) fail(`new page has no anchor for ${what}: ${anchor}`)
  out = out.slice(0, i) + text + out.slice(i)
}

// 1. Hide the wordmark when the sidebar is collapsed
const css = 'body.navc .brand .gdocs,body.navc nav.side .gdocs{display:none}'
if (!out.includes(css)) insert('</style>', css + '\n', 'collapsed sidebar css')

// Extra sidebar fix, only where the current page has it
const noScroll = 'body.navc nav.side{overflow:hidden}'
if (cur.includes(noScroll) && !out.includes(noScroll)) insert('</style>', noScroll + '\n', 'collapsed sidebar overflow css')

// 2. Log out button in the header
const button = grab(/const right = '<button[^\n]*CW\.logout\(\)[^\n]*/, 'log out button')
if (!out.includes('CW.logout()')) {
  const empty = "const right = '';"
  const i = out.indexOf(empty)
  if (i < 0) fail("new page has no `const right = '';` in topH; add the log out button by hand")
  out = out.slice(0, i) + button + out.slice(i + empty.length)
}

// 3. CW.logout
const logout = grab(/ {2}CW\.logout = function[\s\S]*?\n {2}\};\n/, 'CW.logout function')
if (!out.includes('CW.logout = function')) insert('  function render() {', logout, 'CW.logout')

// 4. Live Gmail / Google Chat inbox
const inbox = grab(/<script>\n\/\* Jordan Live Inbox[\s\S]*?<\/script>\n/, 'live inbox script')
if (!out.includes('Jordan Live Inbox')) insert('<script>CW.boot("start");</script>', inbox, 'live inbox')

// Checks: what the live inbox and logged-in user rely on in the delivered page
for (const need of ['CW.V.inbox = {', 'CW.chi = ', 'CW.traceH = ', 'CW.fileIcon = ', 'CW.saveFile = ', 'window.CW_USER', 'const KEY = ']) {
  if (!out.includes(need)) fail(`new page is missing \`${need}\``)
}
// Older customisations this script does not copy: stop if the current page has one the result lacks
for (const marker of ['cw_last_view', 'const TENANT', '.wrap{max-width:none']) {
  if (cur.includes(marker) && !out.includes(marker)) fail(`\`${marker}\` would be lost; use the three-way merge (see SKILL.md)`)
}

fs.writeFileSync(targetPath, out)
console.log(`OK: wrote ${targetPath} with sidebar css, log out, live inbox. Now run the browser checks in SKILL.md.`)
