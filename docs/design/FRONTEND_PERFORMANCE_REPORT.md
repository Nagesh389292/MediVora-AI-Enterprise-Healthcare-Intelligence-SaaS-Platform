# MediVora AI — Frontend Performance & Bundle Report (`v1.8.0-ui.1`)

**Measurement Scope:** Local Vite production build (`npm run build`, `vite 6.4.6`) with `vite-plugin-sri` SHA-384 subresource integrity.

## 1. Production Bundle Output (`vite build`)
- **Build Time:** `9.11s` (`2,021` modules transformed)
- **Main Entry Chunk:** `dist/assets/index-CtrXw9Ja.js` — **`46.63 kB`** (`12.25 kB` gzip)
- **Lazy-Loaded Route Chunks (preserved):**
  - `PatientJourneyPage`: `47.17 kB` (`9.72 kB` gzip)
  - `InteroperabilityPage`: `52.85 kB` (`11.76 kB` gzip)
  - `PatientPortalPage`: `68.71 kB` (`13.15 kB` gzip)
  - `PredictiveIntelligencePage`: `74.41 kB` (`15.87 kB` gzip)
  - `OperationsCommandCentrePage`: `85.20 kB` (`16.64 kB` gzip)
- **Shared Vendor Chunks:**
  - `vendor-http`: `59.15 kB` (`22.24 kB` gzip)
  - `vendor-react`: `183.59 kB` (`60.43 kB` gzip)
  - `vendor-charts`: `429.74 kB` (`115.39 kB` gzip)
- **Subresource Integrity (SRI):** `5` SHA-384 integrity hashes verified in `dist/index.html` across `script` and `stylesheet`/`modulepreload` tags.
- **Optimization Preserved:** `Clinical3DTelemetryStage` remains lazy-loaded/optional with 2D matrix fallback; no heavy chart or 3D libraries pulled into the initial `/` or `/login` entry chunk.

*(Note: Core Web Vitals targets `LCP <= 2.5s`, `INP <= 200ms`, `CLS <= 0.1` remain target thresholds; only bundle sizes, SRI hashes, and E2E timings were directly measured here.)*
