---
name: frontend-ui
description: >-
  Build accessible, mobile-first web interfaces with clean CSS tokens, light
  and dark themes, semantic HTML, resilient UI states, and zero horizontal
  overflow. Use when creating or refining web UIs, dashboards, panels, or
  frontend components in plain HTML/CSS/JS or React/Next.js + Tailwind.
---

# Frontend UI (Mobile-First & Accessible)

Guide for building pragmatic, fast, and maintainable web interfaces — both in
plain **HTML/CSS/JS** (zero-dependency apps, local operational panels) and in
**React/Next.js + Tailwind CSS**.

## Core Principles

1. **Mobile-first by default**: Design and style for `375px` viewports first,
   then progressively enhance layout for tablet/desktop with `min-width` media
   queries (e.g., `640px`, `900px`, `1200px` or Tailwind `sm:`, `md:`, `lg:`).
2. **Zero horizontal overflow**: Never allow unintended horizontal scroll at
   `375px`. Fix the root cause instead of masking it globally:
   - Apply `box-sizing: border-box` globally.
   - Set `min-width: 0` on flex and CSS Grid children that contain text,
     paths, or `<pre>` blocks.
   - Use `overflow-wrap: anywhere` for long identifiers, URLs, and file paths.
   - Keep `<pre>`, `<code>`, and wide tables scrollable *inside* their card
     (`max-width: 100%; overflow-x: auto;`).
3. **Zero unnecessary dependencies**: Prefer native HTML elements, standard CSS
   custom properties, Grid/Flexbox, and system font stacks before pulling in
   external CDNs or UI libraries.

## Design Tokens & Light/Dark Theme

Define semantic tokens at `:root` (or in Tailwind `@theme` / CSS variables) so
light and dark modes stay consistent without hardcoding colors in components:

- **Surfaces**: `--bg`, `--surface`, `--surface-elevated`, `--code-bg`
- **Text**: `--text`, `--text-muted`
- **Borders**: `--border`, `--border-strong`
- **Accents & Status**: `--accent`, `--accent-contrast`, `--success`,
  `--warning`, `--danger`
- **Spacing & Radius**: consistent scale (`4px`/`8px`/`12px`/`16px`/`24px`)

Support OS theme automatically via `@media (prefers-color-scheme: dark)` and,
when offering a manual toggle, reflect it via a `data-theme="light|dark"`
attribute on `<html>` (or Tailwind `dark:` class) without flashing broken
contrast.

## Semantic HTML & Minimum Accessibility

- Use landmark elements: `<header>`, `<nav>`, `<main>`, `<section>`,
  `<article>`, `<footer>`.
- Maintain a single `<h1>` per page and logical heading order (`h1` → `h2` → `h3`).
- Use `<button type="button">` for actions and `<a href="...">` for navigation.
- Every form control must have a visible `<label>` (or `aria-label` when icon-only).
- **Contrast**: meet WCAG AA (`>= 4.5:1` for normal text, `>= 3:1` for large
  text and UI controls) in both light and dark themes.
- **Visible focus**: never remove outlines without a high-contrast
  `:focus-visible` replacement (`outline: 2px solid var(--accent); outline-offset: 2px`).
- **Touch targets**: all interactive controls (buttons, tabs, links, list
  selectors) must be at least `44px × 44px` on touch viewports.
- **Dynamic announcements**: use `aria-live="polite"` (or `role="status"` /
  `role="alert"`) for async results, copy confirmations, and errors.
- Respect `@media (prefers-reduced-motion: reduce)` for animations/transitions.

## Required UI States

Every data-driven view or async action must explicitly handle all four states:

1. **Loading**: visual indicator (`aria-busy="true"`), skeleton or status text,
   and disabled submit/action buttons to prevent duplicate triggers.
2. **Empty**: clear, helpful message explaining why nothing is listed and what
   the user can do next.
3. **Error**: concise human-readable error message with a retry button (never
   fail silently or dump raw stack traces as the only feedback).
4. **Success**: clear confirmation, formatted output, and quick utility actions
   (e.g., copy to clipboard with transient feedback).

## Stack-Specific Notes

- **Plain HTML/CSS/JS**:
  - Escape or insert untrusted text via `textContent` (never interpolate raw
    API strings into `innerHTML`).
  - Keep state transitions explicit and small; mirror active tabs/views in
    `aria-selected` / `aria-current` and `hidden`.
  - Include a valid `manifest.json` and `viewport-fit=cover` +
    `env(safe-area-inset-bottom)` padding when using fixed bottom navigation.
- **React / Next.js + Tailwind**:
  - Map semantic CSS variables to Tailwind utilities (`bg-[var(--surface)]` or
    `@theme` tokens) so dark mode stays centralized.
  - Keep server/client boundaries clean, extract reusable state wrappers
    (loading/empty/error), and apply `min-w-0` on flex/grid containers.

## Verification Checklist

Before considering any UI change done, verify in **DevTools** or **Playwright**:

- [ ] **Mobile `375×812`**: zero horizontal overflow
      (`document.documentElement.scrollWidth <= window.innerWidth`), bottom nav
      or header does not overlap content, all touch targets `>= 44×44px`.
- [ ] **Desktop `1280×800`**: multi-column layout balances cleanly without
      stretched lines or clipped cards.
- [ ] **Light & Dark modes**: both `prefers-color-scheme: light` and `dark`
      keep readable text, borders, code blocks, and status badges.
- [ ] **Keyboard navigation**: `Tab` reaches every interactive control with a
      clearly visible `:focus-visible` ring; `Enter`/`Space` activates controls.
- [ ] **States**: loading, empty, error, and success states render cleanly;
      long output/paths wrap or scroll inside their container without breaking
      page width.
- [ ] **Console & Network**: zero uncaught JS errors and zero broken asset
      requests (404/CORS).
