# MediVora AI — Reusable UI Component Library (`v1.8.0-ui.1`)

All shared primitives live under `frontend/src/components/ui/` and consume CSS custom properties from `src/styles/tokens.css` and `src/styles/themes.css` (`light` and `dark` modes).

| Component | File | Key Props & Accessibility Features |
|---|---|---|
| `Button` | `src/components/ui/Button.tsx` | `variant` (`primary \| secondary \| ghost \| danger`), `size` (`sm \| md \| lg` 44px touch target), `loading` state, visible `focus-visible` ring |
| `Input` | `src/components/ui/Input.tsx` | Mandatory `<label htmlFor>`, `required` indicator, `helperText`, inline `role="alert"` error message, `leftIcon` / `rightElement` |
| `Card` | `src/components/ui/Card.tsx` | `12px` (`rounded-xl`) border radius, `1px solid var(--border-subtle)`, `padding` (`none \| sm \| md \| lg`) |
| `MetricCard` | `src/components/ui/MetricCard.tsx` | `tabular-nums` primary figure, `label`, optional `delta` & semantic tone, restrained Lucide icon |
| `Badge` | `src/components/ui/Badge.tsx` | `variant` (`neutral \| success \| warning \| critical \| info \| teal`) — always rendered with explicit text |
| `ClinicalWarningPanel` | `src/components/ui/ClinicalWarningPanel.tsx` | Non-auto-dismissing safety/governance alert container (`role="alert"`) for allergies, abstention, and synthetic disclosures |
| `PageHeader` | `src/components/ui/PageHeader.tsx` | `28px` semibold `<h1>`, `subtitle`, breadcrumb slot, semantic badge, right-side action group |
| `EmptyState` | `src/components/ui/EmptyState.tsx` | Structured zero-data state distinguishing unavailable/empty state from error state |
| `Skeleton` | `src/components/ui/Skeleton.tsx` | Layout-matched loading placeholders preventing Cumulative Layout Shift |
