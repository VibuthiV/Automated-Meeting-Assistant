# Design System

This document captures the visual theme, typography, components, and layouts of the AI Meeting Extractor Bot application.

## Vibe & Design Language

- **Theme Style**: Apple-style Minimalist Design (strictly light-mode / white and parchment).
- **Core Aesthetic**: Photography-first layout where UI elements recede to let content speak.
- **Color Strategy**: Edge-to-edge product panels and flat cards with fine borders. A single accent color carries all interactive elements. No gradients, shadows, or decorative borders on chrome.
- **Motion Intensity**: Snappy transitions (150ms) with `transform: scale(0.95)` micro-interactions on button click.

---

## Typography

- **Primary Sans Font (Body / UI)**: `SF Pro Text` (falls back to `system-ui`, `Inter`, `sans-serif`). Default body copy is set to `17px` with a `1.47` line height and `-0.374px` tracking.
- **Display Font (Headings)**: `SF Pro Display` (falls back to `system-ui`, `Inter`). Headings are configured with negative letter spacing (`-0.015em` or `-0.28px` to `-0.374px`) for the signature "Apple tight" look.
- **Monospace Font**: `SF Pro Mono` (falls back to `ui-monospace`, `monospace` for code transcripts and dates).
- **Prose Rule**: Paragraphs are optimized for reading with editorial leading (`leading-[1.47]`).

---

## Color Palette (Pure Light Mode)

| Token | Hex/RGB Value | Role |
|---|---|---|
| `--background` | `#ffffff` (White canvas) | Dominant canvas background |
| `--foreground` | `#1d1d1f` (Near-black ink) | Headings, paragraph text |
| `--muted` | `#7a7a7a` (Ink muted 48) | Muted subcopy, inactive buttons |
| `--card` | `#ffffff` (White) | Content card backgrounds |
| `--card-border` | `#e0e0e0` (Hairline) | Cards and buttons border stroke |
| `--accent` | `#0066cc` (Action Blue) | Active links, primary CTAs, selected option chips |
| `--accent-light` | `#f5f5f7` (Parchment) | Alternating section bands, page background highlights |
| `--pearl` | `#fafafc` (Pearl) | Fill for secondary "ghost" buttons |
| `--success` | `#16a34a` (Green) | Completed pipeline states, successful task status |
| `--error` | `#dc2626` (Red) | Error banners and warning indicators |
| `--warning` | `#d97706` (Amber) | Highlights for risks discussed |

---

## Layout & Components

### 1. Flat Cards
Instead of rounded, drop-shadowed containers, content is structured with clean, flat cards:
- **Surface**: `bg-white border border-[#e0e0e0] rounded-[18px] p-6 md:p-8 shadow-none`
- **Alternating Highlights**: Certain modules or panels use a parchment fill (`bg-[#f5f5f7]`) for structural rhythm.

### 2. Form Inputs & Control Buttons
- **Primary CTA**: Capsule-shaped pill button (`rounded-full`) in Action Blue (`bg-[#0066cc] hover:bg-[#0071e3] text-white`).
- **Secondary Actions**: Transparent fill with an Action Blue border (`border border-[#0066cc] text-[#0066cc] rounded-full`).
- **Utility Buttons**: Pearl capsule style (`bg-[#fafafc] hover:bg-[#f5f5f7] text-[#1d1d1f] border border-[#e0e0e0] rounded-[11px] px-4 py-2`).
- **Micro-interactions**: Active/pressed states utilize `transform: scale(0.95)` to feel responsive.
- **Focus States**: High-contrast blue focus ring (`outline: 2px solid #0071e3`).

### 3. Pipeline Tracker Timeline
A vertical timeline tracking the active bot background job:
- **Idle**: Muted gray dot (`bg-[#e0e0e0]`) and text (`text-[#7a7a7a]`).
- **Running**: Saturated Action Blue pulsing play dot (`bg-[#0066cc] text-white border-2 border-white animate-pulse`).
- **Done**: Green success check circle (`bg-[#16a34a] text-white border-2 border-white`).
- **Error**: Red warning octagon (`bg-[#dc2626] text-white border-2 border-white`).

