# MediVora AI — Enterprise Design System Specification (UI Phase 2)

**Design Direction:** Linear visual precision + Stripe clarity + enterprise healthcare calm.  
**Target Release:** `v1.8.0-ui.1`  
**Principles:** Clinical trust, Enterprise precision, Intelligent restraint, Human-centered accessibility (WCAG 2.2 AA target), Visual restraint.

---

## 1. Brand & Semantic Color System (`tokens.css` & `themes.css`)

### Brand & Neutral Palette
| Token | Light Value | Dark Value | Role |
|---|---|---|---|
| `--color-navy` | `#0F172A` | `#F8FAFC` | Primary brand anchor, key headings |
| `--color-teal` | `#0D9488` | `#14B8A6` | Clinical primary CTA, active healthcare focus |
| `--color-blue` | `#2563EB` | `#3B82F6` | Analytical intelligence, charts, interactive focus |
| `--bg-canvas` | `#F8FAFC` | `#0B1120` | Application canvas background |
| `--bg-surface` | `#FFFFFF` | `#111827` | Cards, panels, tables, navigation shell |
| `--bg-subtle` | `#F1F5F9` | `#1E293B` | Secondary fills, table headers, hover fills |
| `--text-primary` | `#0F172A` | `#F8FAFC` | Headings & primary values |
| `--text-secondary` | `#475569` | `#94A3B8` | Body copy, labels, metadata |
| `--border-subtle` | `#E2E8F0` | `#1E293B` | `1px` crisp structural dividers |

### Semantic Status Colors (Always Paired with Explicit Text)
- **Success:** `#15803D` (completed operation, healthy connection — never implies patient clinical safety alone)
- **Warning:** `#B45309` (review required, quota warning, past-due)
- **Critical:** `#DC2626` (critical clinical alerts, failed actions, destructive confirmation)
- **Information:** `#2563EB` (synthetic environment notice, shadow/informational state)

---

## 2. Typography & Spacing Tokens

- **Font Family:** `'Inter', system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif`
- **Tabular Numerals:** `font-variant-numeric: tabular-nums` enforced on all KPI figures, vitals, lab results, probabilities, and invoice amounts.
- **Type Scale:** Marketing Hero `56–64px` (Semibold) · Page Title `28–32px` (Semibold) · Section Heading `18–20px` (Semibold) · Card Heading `14–16px` (Medium) · Body `14–16px` (Regular) · KPI Numbers `28–36px` (Tabular).
- **4px Spacing Scale:** `4, 8, 12, 16, 24, 32, 48, 64px`
- **Geometry & Shell Dimensions:**
  - Card radius `12px` (`--radius-card`) · Card padding `20–24px`
  - Button / Input radius `8px` (`--radius-control`) · Default button height `40px` (`44–48px` touch targets in Patient/Caregiver portals)
  - Sidebar width `248px` expanded / `72px` collapsed (`--shell-sidebar-width`)
  - Application header height `64px` (`--shell-header-height`)
  - Borders `1px solid var(--border-subtle)`, restrained elevation, `150–250ms` transitions respecting `prefers-reduced-motion`.

---

## 3. Proposed Reusable Component Architecture (`frontend/src/components/ui/`)

1. **Core Controls:** `Button` (primary/secondary/ghost/danger + loading), `Input`, `Select`, `Textarea`, `Checkbox`, `Switch`, `Badge` (explicit semantic text + icon).
2. **Layout & Navigation:** `PageHeader`, `SectionHeader`, `Card`, `MetricCard`, `Tabs`, `Breadcrumbs`, `SearchBar`.
3. **Data & Feedback:** `DataTable` (sortable headers, empty/skeleton states, pagination), `Dialog`, `Drawer`, `Tooltip`, `Alert` / `ClinicalWarningPanel` (non-auto-dismissing for safety warnings), `Toast`, `Skeleton`, `EmptyState`, `ErrorState`.
4. **Domain Primitives:** `ChartContainer` (accessible legend + empty/unavailable state distinguishing `null` telemetry from `0`), `PredictionCard` (model version, score, abstention badge, review status).
