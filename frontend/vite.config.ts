import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import crypto from 'crypto'
import fs from 'fs'
import path from 'path'

function subresourceIntegrityPlugin(): Plugin {
  return {
    name: 'medivora-sri-sha384',
    apply: 'build',
    enforce: 'post',
    writeBundle(outputOptions) {
      const outDir = outputOptions.dir || path.resolve(__dirname, 'dist')
      const indexPath = path.join(outDir, 'index.html')
      if (!fs.existsSync(indexPath)) return

      const html = fs.readFileSync(indexPath, 'utf-8')

      const computeSriFromDisk = (assetPath: string): string | null => {
        const cleanPath = assetPath.split('?')[0].replace(/^\//, '')
        const fullAssetPath = path.join(outDir, cleanPath)
        if (!fs.existsSync(fullAssetPath)) return null
        const bytes = fs.readFileSync(fullAssetPath)
        const digest = crypto.createHash('sha384').update(bytes).digest('base64')
        return `sha384-${digest}`
      }

      const injectAttr = (tag: string, sri: string): string => {
        let updated = tag.replace(/\s+integrity="[^"]*"/i, '')
        if (!/\bcrossorigin\b/i.test(updated)) {
          updated = updated.replace(/>$/, ' crossorigin="anonymous">')
        } else {
          updated = updated.replace(/\bcrossorigin(?:="[^"]*")?/i, 'crossorigin="anonymous"')
        }
        return updated.replace(/>$/, ` integrity="${sri}">`)
      }

      let nextHtml = html.replace(/<script\b[^>]*\bsrc="(\/assets\/[^"]+\.js)"[^>]*>/gi, (tag, src) => {
        const sri = computeSriFromDisk(src)
        return sri ? injectAttr(tag, sri) : tag
      })

      nextHtml = nextHtml.replace(/<link\b[^>]*\bhref="(\/assets\/[^"]+\.(?:css|js))"[^>]*>/gi, (tag, href) => {
        const sri = computeSriFromDisk(href)
        return sri ? injectAttr(tag, sri) : tag
      })

      fs.writeFileSync(indexPath, nextHtml, 'utf-8')
    },
  }
}

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), subresourceIntegrityPlugin()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('recharts') || id.includes('d3-') || id.includes('victory-vendor')) {
              return 'vendor-charts';
            }
            if (id.includes('lucide-react')) {
              return 'vendor-icons';
            }
            if (id.includes('react-router') || id.includes('react-dom') || id.includes('/react/')) {
              return 'vendor-react';
            }
            if (id.includes('axios')) {
              return 'vendor-http';
            }
          }
        },
      },
    },
  },
})
