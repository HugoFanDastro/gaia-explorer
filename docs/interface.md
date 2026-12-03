# Interface

The browser client now follows the **“Atlas de nuit”** art direction validated by
the project owner: the visual source of truth is the prototype
`GAIA Explorer · Atlas de nuit.html`, which stays a local, untracked reference.
This page describes how that shell is implemented around the real scientific
engine, what was measured, and what still needs a human look.

The scene, the tools and the scientific outputs are described in
[architecture.md](architecture.md) and [science.md](science.md).

## Design system

All visual values live in one place, `web/atlas.css`, as CSS custom properties
on `:root`. Nothing in the interface hard-codes a colour outside those tokens.

| Token | Value | Use |
|---|---|---|
| `--void` | `#05070D` | Page background, under the WebGL canvas |
| `--ink` | `#0B101C` | Field and inset backgrounds |
| `--slate` | `#121A2B` | Raised buttons, hover surfaces |
| `--line` | `#223049` | Borders, separators, slider tracks |
| `--moon` | `#E8ECF4` | Primary text, slider thumbs |
| `--mist` | `#9AA6BC` | Secondary text, labels |
| `--ash` | `#5F6B82` | Hints, disabled affordances |
| `--amber` | `#F2B35E` | Active tool, primary action, focus |
| `--cyan` | `#6FD3E8` | Future trajectory, point B |
| `--violet` | `#9D8CFF` | Past trajectory |
| `--aurora` | `#7BE0A8` | Status text, closest approach |
| `--coral` | `#FF7A66` | Errors |
| `--sun` | `#FFD27A` | Sun marker, hover of the primary action |

`[data-theme="night"]` re-maps the same tokens to a red palette for the night
vision mode. It is a **display mode**, never a scientific colour mapping: the
panel says so, and the shader only recolours the already-computed output.

Typography is self-hosted, with the licence notices stored next to the files:

| Family | Role | Files |
|---|---|---|
| Fraunces (light, italic) | Brand, panel titles, star annotation | `web/fonts/fraunces-roman.woff2`, `fraunces-italic.woff2` |
| Inter Tight | All interface text | `web/fonts/inter-tight.woff2` |
| JetBrains Mono | Every numeric value, identifiers, epochs | `web/fonts/jetbrains-mono.woff2` |

The latin subset of each family is vendored (about 185 kB in total) and served
by the API under `/explorer/fonts/`. `font-src 'self'` in the CSP is therefore
unchanged and no request leaves the machine.

The logo and the icon set are the prototype's SVG paths, inlined once in
`index.html` as `<symbol>` definitions and referenced with `<use>`.

## Layout

| Region | Element | Desktop geometry |
|---|---|---|
| Brand + catalogue line | `#brand` | left 16, top 14 |
| Catalogue badge | `#badge` | right 16, top 18 |
| Search + active filters | `#search` | centred, `min(520px, 100vw − 470px)`, top 14 |
| Tool rail | `#rail` | left 16, 52 px wide, from top 84 |
| HR diagram | `#hr-panel` | left 80, `min(38vw, 560px)` wide, from top 84 (or below the search when it grows) to 16 px above the bottom bar |
| Inspector | `#insp` | right 16, 360 px wide, same vertical band |
| Navigation HUD + timeline | `#bottom` | left 80, right 16, bottom 16 |

The bottom bar is measured at run time (`--bh`) and the two side panels stop
16 px above it, so opening the timeline never covers a panel and never steals
the diagram's height. The search card publishes its own height
(`--search-bottom`): when a status or an active-filter chip appears, the left
column slides down instead of being covered.

Panels appear and disappear through a single class (`.off`, opacity and
`translateX`) driven by `web/atlas_shell.js`, which owns the state: no module
toggles another module's panel.

## Component mapping

| Prototype component | Real implementation |
|---|---|
| Brand and catalogue indicators | `#brand`, `#badge`, filled from `/api/metadata` (372 226 sources, Gaia DR3, J2016.0) |
| Search with active filter chips | `web/search.js` (Gaia id, SIMBAD name, offline mode) + chips built from the scientific filters |
| Vertical tool rail | `#rail`, seven tools, `aria-pressed` synced by the shell |
| Shared HR diagram | `web/hr_diagram.js`, docked on the left instead of floating |
| Contextual inspector | `#insp`, five sections: star sheet, scientific filters, interstellar measures, kinematic rankings, render settings |
| Star sheet and trajectory tab | `web/selection.js`, `web/trajectories.js`; the tab switches between properties and trajectory |
| Scientific filters | `web/scientific_filters.js`; every existing filter is kept, each with an enable switch |
| Measures and travel | `web/distance_tool.js` (`/api/source`, real positions at the simulated epoch) |
| Rankings | `web/rankings.js` (`/api/encounters`, `/api/velocities`) |
| Render settings | `web/photometric_controls.js` (exposure, magnitude limit) plus distance rings, auto-rotation and night vision |
| Navigation controls | Orbital / free pivot / free flight segments, Sun and global view |
| Graduated, collapsible timeline | `web/time_controller.js` + shell ruler (ticks built with `createElementNS`, no dynamic HTML) |
| Immersive mode | Shell + `web/navigation.js` |
| Star annotation and reticle | `web/star_annotation.js` (DOM overlay, one projection per frame) |
| Distance references | `web/distance_rings.js` (circles in the catalogue XZ plane) |

## The four owner corrections

**DA-R01 — stellar realism.** The WebGL point cloud, its magnitude law and its
BP−RP colouring are untouched. The prototype's flat discs and perfectly round
halos were *not* copied: the shader keeps its gaussian core (the halo weight was
lowered from 0.25 to 0.18 so the points read as stars rather than beads), and
the scene background became a static CSS gradient behind a transparent canvas.
The annotation, the amber reticle and the trajectory aesthetics are reproduced.
The Sun is a small amber sphere plus one additive glow sprite, so it stays a
marker rather than an object. **Any further change to the stellar rendering
requires the owner's visual approval** and was deliberately not attempted here.

**DA-R02 — optional auto-rotation.** Implemented in `web/camera_autopilot.js`.
Available from the render settings and from the immersive HUD, in orbital
navigation only. It stops for good on a stellar selection, on the trajectory tab
or trajectory display, on a measure, on any camera interaction, and when leaving
orbital navigation. It never restarts by itself. `prefers-reduced-motion`
refuses the mode outright.

**DA-R03 — manual commands win.** A fly-to transition is a pan of the orbit
target plus, optionally, a distance change. A wheel or pinch freezes the zoom
component and lets the centring finish; a drag or a movement key cancels the
whole transition where it is. A new centring replaces the previous one at once.
There is no jump, no return to a stored position, and the reduced-motion
preference collapses the transition to a single frame. Unit tests cover each
rule (`web/tests/camera_autopilot.test.mjs`).

**DA-R04 — real immersive mode.** Entering hides every `.ui` element, switches
to free flight, disables auto-rotation, keeps the camera where it is and records
the previous navigation mode and panel state. **No pointer movement reveals the
interface**: the prototype's peek mechanism does not exist in the code. A
minimal HUD shows the epoch, the navigation mode, an auto-rotation toggle (only
in orbital mode) and an explicit exit button. `Échap` leaves the mode; the
pointer-lock release that the browser performs on the first `Échap` does not
leave the user trapped, a second press (or the button) exits. Leaving restores
the previous mode and panels and keeps the reached camera position.

## Keyboard

Shortcuts are suppressed while typing in a field, and single-letter shortcuts
are disabled outside orbital navigation so that `WASD`, space and shift remain
free-flight controls (no conflict with the camera).

| Key | Action |
|---|---|
| `/` | Focus the search field |
| `E` `H` `S` `M` `C` `R` | Star sheet, HR diagram, filters, measures, rankings, render settings |
| `F` | Enter or leave immersive mode |
| `T` | Collapse or expand the timeline |
| `Space` | Play or pause the time simulation (orbital navigation, focus not on a button) |
| `Échap` | Leave immersive mode, otherwise close the inspector and the HR diagram |
| `W A S D`, `Space`, `Ctrl`, `Shift` | Free flight and free pivot movement, boost with `Shift` |

## Responsive

Below 760 px the rail becomes a bottom bar, the search moves next to the brand,
the HR diagram and the inspector become bottom sheets (54–60 vh) and the
timeline sits above the rail. No source is ever removed for layout reasons: only
the canvas resolution is capped, as before.

## Performance

The shell adds no per-frame work beyond one vector projection for the
annotation and one comparison for the immersive HUD values. Distance rings are
four `LineLoop`s and four sprites created once. Auto-rotation and the fly-to
integrator write only camera vectors. No CSS filter, blur or backdrop-filter is
used above the canvas, and only `opacity`/`transform` are animated.

**No frame-rate measurement is claimed.** The browser panel used for this work
reported the page as hidden, which suspends `requestAnimationFrame`; measuring
60 FPS requires a visible window. The existing on-screen counter (`FPS :`) stays
the only measurement tool.

## Geometry measured on 3 December 2026

Read with `getBoundingClientRect()` in the packaged Chromium, on the real
catalogue (372 226 sources), with the HR diagram, the inspector and the timeline
all open:

| Window | HR panel | Inspector | Bottom bar | HR canvas | Overlaps |
|---|---|---|---|---|---|
| 1366×768 | 80–599 × 84–545 | 1004–1364 × 84–545 | 80–1350 × 561–752 | 486×334 | none |
| 1920×1080 | 80–640 × 84–855 | 1558–1918 × 84–855 | 80–1904 × 873–1064 | 542×373 | none |

The document does not scroll at either size, and the HR footer and hint stay
inside the panel. The star field, the HR plot and the filter chips were **not**
seen rendered as pixels: the page was hidden, so its animation frames never ran.
Colour, typography, panel geometry and control wiring were verified through the
computed styles and the accessibility tree, not by looking at a capture.

## Accessibility

| Element | Provision |
|---|---|
| Time slider `#time-slider` | `aria-label="Époque relative depuis J2016.0, en années"` |
| HR canvas `#hr-canvas` | `role="img"`, descriptive `aria-label`, `aria-describedby="hr-stats"` |
| 3D canvas `#sky` | `role="img"`, `aria-label`, `aria-describedby="scene-description"` |
| Scene description | hidden paragraph describing what the points are |
| Rail and search | `aria-label` on each icon button, `aria-pressed` on tools |
| Switches | real `checkbox` inputs inside a `label`, never a styled `div` |
| Search status | `role="status" aria-live="polite"` |
| Focus | `:focus-visible` amber outline on every control, plus `:focus-within` on the offline toggle |
| Reduced motion | transitions neutralised, fly-to applied instantly, auto-rotation refused |

This is **not** a WCAG audit: contrast ratios were not measured with a tool, no
screen reader was driven, and the 3D scene has no keyboard equivalent beyond the
existing navigation controls.

## Known limitations

- The prototype's demo data, fake object names, fake rankings and fake travel
  times were not imported; every value comes from the engine.
- The trajectory legend is informational. The prototype's per-layer checkboxes
  were not reproduced as controls, because the engine draws the trajectory as a
  single object: showing switches that do nothing would be a fake control.
- The HR selection, the ranking tables and the distance measurement keep their
  original behaviour; only their presentation changed.
- Window sizes other than the two above, browser zoom other than 100 % and
  browsers other than the packaged Chromium were not examined.
- **The production server must be restarted** before it serves `atlas.css` and
  the new modules: its static allowlist is loaded at import time. Restarting it
  is outside the scope of this change and was left to the owner.

## Non-regression

`tests/test_interface_structure.py` reads `index.html`, `atlas.css`, the
controllers and `server.py` without a browser and locks: the palette and the
local fonts, the absence of any remote resource, the importmap hash against the
CSP, the seven rail tools, the five inspector sections, the timeline ids, the
absence of a peek mechanism and of dynamic HTML sinks (`innerHTML` and friends),
the absence of expensive CSS effects above the canvas, the `z-index` ceiling of
120, the accessible names, the HR canvas ratio, and the server allowlist.

`web/tests/camera_autopilot.test.mjs` covers the interruption rules of DA-R02
and DA-R03.
