import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { exec } from 'child_process'
import { promisify } from 'util'
import { readFile } from 'fs/promises'
import { resolve } from 'path'

const execAsync = promisify(exec)

const JORDAN = {
  bucket: 'contextweave-jordan-nonprod-092457723885',
  prefix: 'assistants/jordan/history',
  profile: 'VRIO_AWS_ADMINISTRATOR-092457723885',
}

const jordanDataPlugin = () => ({
  name: 'jordan-data',
  configureServer(server) {
    server.middlewares.use('/api/jordan-refresh', async (req, res) => {
      res.setHeader('Content-Type', 'application/json')
      res.setHeader('Access-Control-Allow-Origin', '*')
      try {
        const chatDest = resolve('./public/data/jordan-chat.json')
        const gmailDest = resolve('./public/data/jordan-gmail.json')
        const base = `aws s3 cp s3://${JORDAN.bucket}/${JORDAN.prefix}`
        const prof = `--profile ${JORDAN.profile}`
        await Promise.all([
          execAsync(`${base}/chat.json "${chatDest}" ${prof}`),
          execAsync(`${base}/gmail.json "${gmailDest}" ${prof}`).catch(() => null),
        ])
        const chatData = JSON.parse(await readFile(chatDest, 'utf-8'))
        let gmailRecords = []
        try { gmailRecords = JSON.parse(await readFile(gmailDest, 'utf-8')).records || [] } catch {}
        const merged = { records: [...(chatData.records || []), ...gmailRecords] }
        res.end(JSON.stringify(merged))
      } catch (e) {
        res.writeHead(500)
        res.end(JSON.stringify({ error: e.message, hint: `Run: aws sso login --profile ${JORDAN.profile}` }))
      }
    })
  },
})

export default defineConfig({ plugins: [react(), jordanDataPlugin()] })
