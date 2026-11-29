# Product design rules

Status: product direction from [SPEC §12](../SPEC.md); no implemented design system or approved component inventory yet. Applies to `apps/web/` and future product surfaces. Resolve visual decisions against actual implementation and record additions here when adopted.

## Direction

Build a technical developer tool branded Heimdall, with the tagline “Experiment. Govern. Release.” Use a restrained neutral palette with a teal accent, clear typography, light and dark themes, consistent spacing, compact labels and dense but readable tables. Use design tokens and reusable primitives. Functional labels describe the action; avoid mythology, generic landing pages and gradient-heavy marketing cards.

## Behavior and accessibility

Desktop first; degrade gracefully on mobile. Support keyboard navigation and visible focus, legible contrast, labels, tooltips where useful, clear empty/loading/error states and explicit destructive confirmations. Approval displays the exact proposed mutation and snapshot. Distinguish actual observed state from desired state and last sync; show pending, fallback, missing or uncertain evidence honestly. Never fabricate metrics or offer an action without a working endpoint. Mock mode must be explicit and off by default.

## MVP surfaces

Use an app shell and sidebar, environment switcher, status badges, manifest diff, traffic allocation input, approval dialog, metric table/chart, run trace, policy checklist, job progress and code snippets as the relevant flows become available. Prioritize the end-to-end acceptance criteria over decorative screens.

## Components and verification

Use the specified Next.js, Tailwind, shadcn/ui and Lucide stack; use free Shadcn Studio blocks only after confirming source distribution is allowed. Record each copied component's source and license in [third-party notices](../THIRD_PARTY_NOTICES.md); use standard shadcn/ui when unclear. Verify responsive layouts, keyboard operation and actual API/error states in a browser, alongside frontend tests and build. Do not claim an accessibility audit or license clearance without evidence.
