# ContainerGuard UI Design System (H0 Baseline)

> Note: `ui-ux-pro-max` skill was not installed in the workspace during H0; this design system follows security-operations dashboard best practices (dark-mode first, light-mode supported, WCAG AA contrast, non-color-only severity indicators).

## 1. Visual Identity & Palette Tokens
Defined in `src/app/globals.css` using CSS custom properties mapped in `tailwind.config.ts`.

| Token | Dark (default) | Light (`html.light`) | Role |
|---|---|---|---|
| `--cg-canvas` | `#090d16` | `#f8fafc` | Page backdrop |
| `--cg-surface` | `#0f1623` | `#ffffff` | Primary cards, sidebar, topbar |
| `--cg-elevated` | `#162032` | `#f1f5f9` | Hover rows, inner panels, inputs |
| `--cg-border` | `#24324a` | `#cbd5e1` | 1px crisp structural hairlines |
| `--cg-ink` | `#e2e8f0` | `#0f172a` | Primary text (WCAG AA/AAA) |
| `--cg-muted` | `#94a3b8` | `#475569` | Secondary labels, timestamps |
| `--cg-accent` | `#38bdf8` | `#0284c7` | Primary interactive action & focus ring |

## 2. Severity & Status Semantics (Never Color Alone)
Every severity badge pairs color with a distinct Lucide icon and uppercase text label:
- **Critical** (`#ef4444`): `ShieldAlert` + `CRITICAL`
- **High** (`#f97316`): `AlertTriangle` + `HIGH`
- **Medium** (`#eab308`): `AlertCircle` + `MEDIUM`
- **Low** (`#3b82f6`): `Info` + `LOW`
- **Info / Healthy** (`#10b981`): `CheckCircle2` + `OK` / `INFO`

## 3. Interaction & Security Rules
- **States**: Every data-driven screen renders explicit `Loading`, `Empty`, and `Error` states.
- **Accessibility**: Visible `focus-visible` outline (`2px solid var(--cg-accent)`), keyboard-navigable controls, semantic landmarks.
- **Untrusted Data**: Container labels, logs, and image metadata are always rendered as plain JSX text. Never use `dangerouslySetInnerHTML`.
- **Destructive Actions**: Two-step confirmation with explicit target verification (`confirm_target_docker_id` in Phase H8).
