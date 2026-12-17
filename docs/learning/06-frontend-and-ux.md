# 06 — Frontend and UX mastery

The intended stack is Vite, React, TypeScript, Tailwind, Framer Motion, MapLibre and Three. Integration status and actual component names belong to chapter 02. A polished visual is not evidence that its inputs are current or that a feature is wired.

## Trace a view from API to feedback

Vite serves and builds the client; public client environment variables are bundled and must not hold secrets. React renders state; TypeScript is erased at runtime, so typed interfaces do not prove a fetched body is valid. Decode untrusted payloads where appropriate and do not cast errors into success shapes. Tailwind styles layout and state; verify keyboard focus, contrast and responsiveness, not just a desktop screenshot. Framer Motion augments transitions but should respect reduced motion and should never be the only signal of a state change.

Read a view in this order: route/entry point → API call → validated model → loading/error/empty/success state → filter/selection derivation → presentation. Keep ephemeral UI state (hover, open panel) separate from server data, and derive filtered data rather than copying it into independently changing state. On filter changes, cancel or ignore stale requests. A slow response for `mobility` must not overwrite the latest `services` result. Preserve selection only if it still belongs to the visible dataset or explain why a previously selected row is no longer visible.

| Case | UI response | Regression test |
| --- | --- | --- |
| Initial load | Loading plus accessible status text | Never show empty or clear states before response |
| Valid empty | Explain active filters and offer a reset | An explicit empty response is distinguishable from a network failure |
| Provider degraded, known cached data | Stale notice plus last successful refresh (where available) | A failed refetch does not replace known data with a reassuring zero |
| Failure without usable data | Describe unavailable view and next action | Retry does not duplicate handlers or requests |
| Conflicting evidence | Attribute each source in text | No consensus styling just because records are clustered |
| Simulation | Clearly labeled controls/results, separate from observed information | Changing simulations does not mutate or add live evidence markers |

## Geospatial and visual review

GeoJSON points use `[longitude, latitude]`. `[7, 5]` in a toy fixture is not `[5, 7]`; both can pass numerical range checks, so compare against known fixture bounds. Missing geometry is not `[0, 0]`. Do not turn a neighborhood-level location into a precise point without communicating uncertainty. Basemap tile failure, missing geometry, no matching evidence and unavailable data are different failures. Keep an accessible list with the same filter semantics and evidence links; provide keyboard selection/return focus and label controls without using color alone.

MapLibre owns map sources, layers and listeners; a React effect needs symmetric cleanup and controlled updates so remounts do not leak handlers. Wait for the appropriate style lifecycle before interacting with custom sources; explicitly consider style reloads if styles are switched. If using Three, treat its canvas as progressive enhancement where feasible: release render loops, listeners and GPU resources, and test a no-WebGL or reduced-motion mode. Separate basemap network traffic from data API traffic when diagnosing outages.

## Apply this to the current code

`frontend/api.ts:44` attaches an abort controller per `path/revision`, hides old results and preserves headers, not a general stale snapshot. Pattern Lab reads `X-KITE-Analysis-Status` (`frontend/screens.tsx:53`) and distinguishes insufficient history, a truncated sample and no detections. `frontend/main.tsx:35` sets reduced-motion policy and line 36 wires a skip link. `frontend/map.tsx:85` falls back to geolocated signal results when its Map API is unusable; tiles and API evidence can fail independently. Source registry shows provider status/timestamps. `frontend/screens.tsx` displays evidence and trace and uses record details for nested assessment/citations; this is visibility, not an independent entailment check.

`frontend/screens.test.tsx` covers mocked state/workflow behavior; `frontend/journey.e2e.ts` tests a mocked mobile path; `frontend/live.e2e.ts` reaches unmocked FastAPI via Vite. The last suite trains and uses a **synthetic** model with a fresh **synthetic** test database. Its admin-promoted report is authored for the test even though it exercises the live-lane code path. See [verification](10-demo-and-debug-playbook.md#verification-and-provider-check) for run status; tests do not establish coverage for all keyboards, browser engines or real providers.

## Practical review sequence

1. Open network tools, select a category, and trace path/query fields to the backend schema. Switch categories rapidly under throttling; confirm the latest request wins.
2. Keyboard-only: change filters, select a result, open its evidence, return focus, and navigate without the map canvas. Verify accessible labels for confidence/freshness.
3. Compare desktop, narrow and reduced-motion modes. Verify lists and status survive no-WebGL and blocked basemap tiles; record missing fallbacks as gaps.
4. Check each visible claim for scope, time, source and certainty. Replace “no incidents” with “no matching records in this view” unless the stronger statement is supported.

**Checkpoint:** Draw a state diagram covering initial load, fresh, empty, stale, and unavailable. Identify the one visual area where simulation and observed data are most likely to be confused, then design a textual distinction.
