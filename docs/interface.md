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
| Render settings | `web/photometric_controls.js` (exposure, magnitude limit) plus distance rings, auto-rotation and night vision; every value is validated and restored by `web/graphics_preferences.js` |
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

**No hardware frame-rate measurement is claimed.** The only measurements taken
here come from a headless Chromium rendering through SwiftShader, i.e. on the
CPU: 12 FPS with an 83–100 ms median frame interval, at 1920×1080, in all four
scenarios. That is enough to prove the shell adds no per-frame work of its own —
the four scenarios stay within a few milliseconds of each other — and nothing
at all about an Intel Arc 140V or a dedicated GPU. The on-screen counter
(`FPS :`) remains the tool inside the interface; the reproducible procedure for
real hardware, with the frame-interval sampler and the six scenarios, is in
[`benchmarks.md`](benchmarks.md). Owner-reported figures for the Intel Arc 140V
laptop are recorded there as well, under the experimental limits stated with
them.

## Geometry measured on 3 December 2026

Read with `getBoundingClientRect()` in the packaged Chromium, on the real
catalogue (372 226 sources), with the HR diagram, the inspector and the timeline
all open:

| Window | HR panel | Inspector | Bottom bar | HR canvas | Overlaps |
|---|---|---|---|---|---|
| 1366×768 | 80–599 × 84–545 | 1004–1364 × 84–545 | 80–1350 × 561–752 | 486×334 | none |
| 1920×1080 | 80–640 × 84–855 | 1558–1918 × 84–855 | 80–1904 × 873–1064 | 542×373 | none |

The document does not scroll at either size, and the HR footer and hint stay
inside the panel. Re-checked in TF01 on a freshly loaded page, panels closed:
`scrollWidth` and `scrollHeight` equal the viewport at 2560×1440, 1920×1080,
1440×900, 1366×768, 1280×800 and 1024×768, and the tool rail stays visible at
every one of them. Only Chromium was available on this machine, so no other
engine is claimed. The star field, the HR plot and the filter chips were **not**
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

## DA06 — corrections and finish pass

### Reticle and annotation (DA-R07)

The annotation overlay used to project with the previous frame's camera:
Three.js only refreshes `camera.matrixWorldInverse` inside `renderer.render()`,
and the overlay is updated before that call. `web/star_projection.js` now
refreshes the camera matrices before projecting, and the overlay uses the
canvas' own CSS size rather than the window. The projected point is therefore
the one drawn in the same frame, at the same simulated epoch (the position comes
from `selection.getSelected()`, already propagated). A late response of the
annotation is impossible by construction: there is no interpolation and no CSS
transition on the marker, so no additional smoothing was introduced.

`web/tests/star_projection.test.mjs` locks the behaviour: it moves a camera
without rendering and checks that the projection follows.

### Sun (DA-R08)

The Sun used to be an opaque sphere plus a separate additive halo sprite. At
short range the silhouette of a sphere is not centred on the projection of its
centre, so the two layers drifted apart. Both are now drawn in one texture
(crisp amber core + smooth halo) on a single camera-facing sprite: concentric at
every distance and angle by construction. Its position stays the origin of the
catalogue frame.

### Travel duration (DA-R10)

The duration was printed as one long sentence in a 36 px serif line, which
overflowed on small panels. It is now a three-line block: a small label, the
value in tabular monospace, and a secondary line (or the error message). No
`vh`/`vw` sizing, `overflow-wrap: anywhere`, so long values wrap instead of
growing. The physics is untouched.

### Favicon (DA-R12)

`web/favicon.svg` reuses the brand's own SVG paths (same arc, same amber dot) on
a dark rounded square, declared with `<link rel="icon" type="image/svg+xml">` and
served from the allowlist with `image/svg+xml`. The `/favicon.ico` 404 is gone.

### Star rendering variants (DA-R06)

One shader, one uniform (`uProfile`). The three variants only redistribute the
gaussian core, the halo and a soft bloom, and adjust the size gain and opacity —
the buffers, positions, BP−RP colours, magnitudes, filters and selection are
untouched, so switching costs one uniform write and cannot move the camera.

| Variant | Core | Halo | Bloom | Intent |
|---|---|---|---|---|
| A — Fin | tight (exp 9) | 0.18 | none | historical rendering, precise points |
| B — Équilibre | fine (exp 16) | 0.26 | 0.05 | default compromise |
| C — Immersif | very tight (exp 24) | 0.34 | 0.11 | atmospheric depth, no flat disc |

The displayed size and brightness are illustrative. The owner chooses the final
variant after comparing them in the application.

### Typographic profiles (DA-R11)

Three profiles, same grid, same sizes: only the families change, so switching
never reflows the page.

| Profile | Titles | Interface | Numbers |
|---|---|---|---|
| A — Atlas | Fraunces | Inter Tight | JetBrains Mono |
| B — Moderne | Inter | Inter | JetBrains Mono |
| C — Instrument | Space Grotesk | IBM Plex Sans | IBM Plex Mono |

All six families are self-hosted (latin subsets, OFL notices beside the files).
A, B and C keep French accents, scientific symbols (−, ±, ·, ×) and tabular
figures where alignment matters.

### Designations and enriched search (DA-R05, DA-R09)

The star sheet shows the usual name as its title, the exact Gaia identifier
under it, and a « Désignations et identifiants » section. Rows are grouped by
catalogue (names first, then Gaia, Hipparcos, HD, Gliese, variable stars, 2MASS,
then specialised catalogues), the first eight are shown and the rest behind one
button, and each row can be copied.

The section never blocks the sheet: the fetch is asynchronous, keyed by the
source index, and a response for a previous star is discarded (`stale`) rather
than rendered. Distinct states are displayed: loading, list available (from
cache or fresh), no designation returned, service unavailable, offline with
cache, offline without cache. An error is never stored as an absence.

Search resolves, in order: an already resolved name (accent-insensitive), a
cached designation (any identifier SIMBAD already returned for a local source),
a documented alias (French or composite names, listed in
`src/science/name_aliases.py`), then SIMBAD. Offline mode never reaches the
network. An ambiguous query returns `ambiguous` with explicit candidates, shown
as suggestion chips; nothing is selected automatically.

Typing also runs a local autocompletion (DA09). After a 170 ms pause the field
queries `GET /api/search/suggest`, which reads only the caches and the alias
table: no SIMBAD request is issued per keystroke. Each chip shows the name and
its provenance (« cache local », « désignations en cache », « alias
documenté »), an « ≈ » marks an approximate match, and a note under the chips
recalls that the list is local and not exhaustive. Arrow keys move between
chips, Enter selects the highlighted one, Escape closes the list, and a chip
selects a source only when it is clicked: an approximate or ambiguous match
is shown, never applied. Pressing Enter on a name the resolver cannot settle
(for example « Barnard ») replays the chips already computed instead of
hiding them, and a Gaia identifier typed in full still bypasses suggestions
entirely.

### Finish pass (DA-R13)

Section labels no longer stick to the previous block, focus rings cover the new
controls, long names and long numbers wrap instead of pushing their container,
selection colour and scrollbars are styled, mobile rows drop the catalogue
column, and the French labels and messages of the search, the travel calculator
and the designation states are accented and consistent.

## DA07 — visual excellence

This section supersedes the DA06 entries on the Sun and on the star-rendering
variants; the rest of the DA06 section still describes the shipped behaviour.

### Star rendering: one shader, four variants (DA-R06, DA-R16)

`web/stellar_profiles.js` holds the four variants as plain numbers;
`web/stellar_material.js` is the only shader. Switching a variant writes
uniforms: no buffer, no geometry, no camera, no selection is touched, and no
reload is needed. The reference variant reproduces the previous shader values
exactly (slope 0.12, reference m = 6, linear size gain 1.62 capped at 27 px,
opacity 0.72, core exponent 16, halo exponent 4.4) so the owner can compare
against what he already knows.

| Variant | Response (slope / ref m) | Size gain, gamma, max | Core | Halo | Bright sources | Background |
|---|---|---|---|---|---|---|
| 0 Référence | 0.12 / 6 | 1.62, 1.00, 27 px | gaussian, 16 | gaussian, 4.4, weight 0.26 | bloom 0.05 | historical |
| 1 Observatoire | 0.155 / 10.2 | 1.05, 0.50, 15 px | gaussian, 30 | power law, k 30, p 2.4, weight 0.16 | spikes 0.13 above α 0.55 | deepest, tight central glow |
| 2 Espace naturel | 0.19 / 8.4 | 1.55, 0.60, 26 px | gaussian, 13 | power law, k 3.2, p 1.25, weight 0.40 | bloom 0.10, no spikes | wide, slightly warmer |
| 3 Cinématographique | 0.21 / 7.4 | 1.70, 0.62, 32 px | gaussian, 46 | power law, k 5.5, p 1.05, weight 0.32 | bloom 0.24, spikes 0.20 above α 0.45 | vignetted, warm veil |

The fragment shader composes four layers per point — core, halo, bloom and
spikes — and mixes their colour: the halo may drift towards amber
(`uHaloWarmth`: 0, 0, 0.06, 0.18) while the core keeps the BP−RP colour. Spikes
are two thin arms (`exp(-|y|·22) + exp(-|x|·22)`, tapered by `exp(-2.2·r)`) gated
on the displayed opacity, so they only appear on the brightest sources, and they
cost nothing when their weight is zero.

The sky itself participates: `html[data-render="1|2|3"] body::before` changes
the static CSS gradients. Nothing here runs per frame — the canvas stays
transparent and the background is painted once by the compositor.

### Selection marker: amber cross, leader, optional sphere (DA11)

DA-R14 had replaced the prototype's four-bracket 30 px frame with a single 1 px
amber ring, 18 px in diameter. DA11 removes that ring, which the owner rejected,
and restores a discontinuous cross: four 1 px hairline branches around the star —
horizontal left and right, vertical above and below — with an entirely clear
centre. The branches run from an 8 px inner radius to a 15 px outer one, so each
is 7 px long and the gap across the centre is 16 px. `.reticle` is a 30 px box
centred on the projected star (same marker transform as before) painted by two
`linear-gradient` layers, one per axis; there is no circle, no border, no fill,
no glow and no animation, and the 0.92 opacity of the amber is unchanged.

The hairline leader towards the label keeps its 7 px and 0.35 opacity, now drawn
from the branch tip (15 px from the centre) outwards so it stays visible on both
sides; its mirroring near the right edge (`#annotation[data-flip="1"]`) is
unchanged, and the label keeps the validated hierarchy (italic serif name,
monospace values). The size is fixed rather than tied to the star's rendered
size: a marker that followed the photometric size would pulse with zoom,
exposure and variant, which is exactly the instability the owner disliked.

The wireframe sphere stays available as an option (`Sélection → Sphère
grillageé`, stored in `gaia.selection-sphere`) and is on by default so nothing is
removed without the owner's decision. Its radius stays bounded in CSS pixels
(6 px, clamped to 4–8 px) through `screenedRadius()`, its mesh is coarse
(10 × 7) and its opacity 0.22, so its silhouette (12 px across) sits inside the
cross' 16 px clear centre instead of covering the branches.

### Sun: opaque body, additive halo, one centre (DA-R08)

Two camera-facing sprites at the exact same point, `(0, 0, 0)`: a disc and a
halo. Both are billboards, so their projections share the same centre at every
distance and angle — the previous sphere-plus-sprite pair could not, because a
sphere's silhouette is not centred on the projection of its centre. The disc is
drawn with `alphaTest: 0.4`, `depthWrite: true` and normal blending, so it writes
depth and the stars behind it are genuinely hidden; the halo is additive and
does not write depth. Both fade out as the camera enters the disc
(`sunLayers()`), which avoids a full-screen orange plane.

The disc texture carries a limb darkening gradient (white-cream centre,
golden edge) for volume. Its radii — 0.35 pc for the body, 3.1 pc for the halo —
are illustrative, not a model of the photosphere and not the real solar radius.

### Persisted graphics settings (DA10)

Every control of the *Réglages* panel now survives a reload or a browser
restart through one store, `web/graphics_preferences.js`, which owns the keys,
the validation and the fallback. The two values the owner reported as lost —
exposure and magnitude limit — are part of it, together with the photometric
switch, night vision and the distance shells. The render variant, the
typographic profile and the selection sphere keep their existing keys, so the
owner's stored choices are preserved.

| Setting | Key | Default | Validation |
|---|---|---|---|
| Star rendering variant | `gaia.render-profile` | `0` (Référence) | integer, 0–3 |
| Typographic profile | `gaia.type-profile` | `a` | one of `a`, `b`, `c` |
| Selection sphere | `gaia.selection-sphere` | shown | boolean (`1`/`0`, `true`/`false`) |
| Dynamic luminosity | `gaia.photometric-mode` | on | boolean |
| Exposure | `gaia.exposure` | `0` | finite, −5 to 10, step 0.1 |
| Magnitude limit | `gaia.magnitude-limit` | `18` | finite, 6 to 30, step 0.1 |
| Night vision | `gaia.night-vision` | off | boolean |
| Distance references | `gaia.distance-shells` | shown | boolean |

An unreadable value falls back to the default; a finite value outside its range
is clamped and snapped to the slider step, then written back normalised, so an
old or damaged entry repairs itself on the first load. A storage that refuses
reads or writes (private mode, quota) is caught and simply leaves the defaults
for the session. Values are restored before the first frame: the sliders, their
labels, the shader uniforms, the night theme and the distance rings all show
the saved state immediately, and the choice applies to all four rendering
variants.

Two things are deliberately **not** persisted. Scientific filters are temporary
selection states, reset from the panel as before. Auto-rotation is a camera
motion that stops by itself on the first interaction (DA-R02), not a display
preference; restoring it would restart a movement the user did not ask for.

The unit tests live in `web/tests/graphics_preferences.test.mjs`: defaults on an
empty store, restoration, invalid and out-of-range values, step snapping,
legacy boolean forms, unknown names and a storage that throws.

### Velocity arrow: head sized in pixels (DA-R15)

The head was computed from world quantities: a minimum of `camera distance ×
0.02` and a cap of half the arrow length. Close to the camera the minimum won
and the cone filled the screen. `arrowHead()` now converts a CSS target at the
arrow's distance (`worldUnitsPerCssPixel()`) and caps it at 42 % of the projected
length. The scientific vector — direction, origin, length over 10 000 years,
kinematic data — is unchanged.

The target went from 7 px to **10 px** in DA09: at 7 px the head stayed legible
but read as too small on long vectors. `ArrowHelper` applies its width argument
to the *cone radius*, so `ARROW_HEAD_WIDTH_RATIO = 0.5` gives a visible base
equal to the head length (half-angle 27°): a plain arrow rather than DA07's wide
wedge, whose base was 1.7 times the length. Everything else is unchanged — the
target shrinks with the projected length (`min(10 px, 42 %)`), so a short vector
keeps a proportioned head, and near the clipping plane the world size collapses
instead of growing.

Trajectory markers and measurement markers follow the same rule
(`screenedRadius()`), so all the scientific overlays stay fine and secondary.

### Velocity arrow: axial foreshortening and tip marker (DA10)

The head was still invisible under some angles. The cause was not the head
size but the projected length it was compared with: `arrowScreenLength`
divided the world length by the pixel conversion, which assumes the vector is
perpendicular to the view. Seen along its axis, the same vector projects to
zero pixels, but the code still believed it covered hundreds; the 10 px cone
then collapsed to an edge-on silhouette (its lateral surface is seen in
profile) and, from the tip side, its base cap is back-facing. This is normal
geometric foreshortening, and the direction and the 10 000-year length remain
exactly the scientific ones.

The screen length now multiplies the world length by `foreshorteningFactor()`,
the sine of the angle between the vector and the view axis, so the head is
sized against what is really visible. When the projected arrow falls below
16 px, a discrete amber marker (7 px, `ARROW_TIP_MARKER_PIXELS`) appears at the
true tip; its opacity fades continuously between 16 px and 8 px
(`ARROW_TIP_FADE_START_PX`, `ARROW_TIP_FADE_END_PX`), so rotating around the
vector never makes it pop. The sprite uses `depthTest: true` and
`depthWrite: false`: it obeys the near and far clipping planes and stays
hidden behind an opaque body such as the Sun, without punching through it.

### Comparison procedure for the owner

Same window, same camera for every shot. The camera is not stored, so reproduce
it by the shortest path:

| Scene | How to reach it | What to look at |
|---|---|---|
| R1 global | reload, default camera (150, 100, 150) | composition, depth, range of brightness |
| R2 dense field | *Soleil*, then search a nearby star | star fineness, saturation, readability |
| R3 selection | search `Proxima Centauri` | cross, leader, label, sphere on/off |
| R4 Sun close | *Soleil* (2.5 pc) | opaque body, halo, concentricity |
| R5 Sun edge | *Pivot libre*, right-drag to push the Sun to the edge | no offset between the layers |
| R6 vector | *Soleil*, search `Étoile de Barnard`, *Trajectoire* | line fineness, head size while zooming |
| R7 immersive | `F` | general feel, fluidity |
| R8 time | play the timeline at 1 000 a/s | stability of stars and annotation |

Switch variant with `R` (render settings), first segment. The camera, zoom,
selection, epoch, filters and open tools are preserved.

### What was visually verified

A local headless Microsoft Edge (software WebGL, `--enable-unsafe-swiftshader`)
was driven over the DevTools protocol on the development instance: the four
variants at the default camera, the reticle with and without the sphere, the Sun
at 2.5 pc and pushed to the screen edge, and Barnard's star with its trajectory
and velocity vector. No console error and no failed request appeared. The frames
per second reported in that configuration (3–14) reflect software rendering and
carry no information about the real GPU.

DA10 added three checks in the same setup. Exposure, magnitude limit, the
photometric switch, night vision, the distance shells, the rendering variant,
the typographic profile and the sphere were set, then read back after a reload
and after a full browser shutdown and relaunch: sliders, labels, shader
uniforms, night theme and rings all matched. A stored exposure of `999` and a
non-numeric magnitude were repaired to `10` and `18`. For the arrow, Barnard's
vector was examined from the side, at 140 pc, at 0.6 pc, and in its axis: the
7 px marker was reported at the exact tip, fully opaque, only in the axial and
far views; it was absent in the side and close views. The axial capture needed
the DOM annotation hidden, because the tip then projects onto the selected star
and the reticle covers it; no orange cone or screen-filling polygon appeared.

DA11 added the reticle checks in the same setup, on Barnard's Star and Proxima
Centauri: default zoom, close and far zoom, sphere on and off, then the marker
pushed to the right edge and out of frame with a camera view offset (the orbit
target is the selected star, so a drag only turns around it). Sampled from the
rendered frames, the four branches were 1 px thick and 7 px long around a 16 px
clear centre, the box stayed 30 × 30 at every zoom and its centre matched the
marker position, the leader mirrored at the right edge, and the marker hid once
out of frame. The sphere's silhouette stayed inside the clear centre without
touching a branch. Only the software renderer's driver warnings appeared in the
console; no application error.

Not verified this way: the immersive mode, the timeline animation, and the
behaviour on the owner's Intel Arc GPU. The marker's visibility in a still image
is limited when it coincides with the selected star's reticle; its presence,
size and opacity were confirmed numerically in the scene graph.

## Release and quality profiles (DR4-03)

The release panel sits in the header column, above the search field, and it is
the only control that changes the catalogue. It contains two native selects, a
status line with `role="status"`, and a three-row report. A collapsed
disclosure holds the split of the exclusions:

| Row | Shown for |
|---|---|
| Sources totales | the catalogue, whatever the profile |
| Sources retenues | sources the profile keeps and that are drawn |
| Sources exclues | total − kept |
| Indicateur hors seuil | a published indicator beyond its threshold (inside the disclosure) |
| dont indicateur non publié | a criterion that cannot be decided (inside the disclosure) |
| dont les deux à la fois | both causes on the same source (inside the disclosure) |

The wording changed in DR4-05: "mauvaise qualité" described a published
indicator that fails a threshold and also, wrongly, an indicator that is not
published. The two are now named separately, and a note states that a missing
indicator makes the criterion undecidable rather than bad.

A note under the report states that the raw profile is a selection by measured
parallax (≥ 10 mas and ≥ 10 formal sigma), not an exhaustive census of the
stars within 100 pc.

The panel never overlaps the inspector: its measured bottom feeds the
`--release-bottom` custom property, and the inspector starts 12 px below it.

The panel follows the same type scale and colours as the other panels: one
`label.lab` per control, no new accent. A profile that a release cannot evaluate
is disabled and named with its reason ("indisponible pour cette release"),
never hidden. The header line repeats the active pair
(`Gaia DR4 · 1 864 797 sources · J2017.5`) so the state stays visible when the
panel is scrolled away.

A change is applied by reloading the page after the server confirmed the new
state: the selector writes `release` and `profile` into the query string, so a
refresh reproduces the same catalogue. In-flight requests are dropped by the
navigation, and no number on screen survives from the previous release. Since
DR4-09-B the camera and the **absolute** epoch survive that reload: they are
written to `sessionStorage` on `pagehide` and restored before the first image
(see [dr4_09b.md](dr4_09b.md) §1 and §2). Only a new tab, a cleared storage or
an explicit reset command starts from the default camera.

The inspector adds four blocks to the existing sheet, in the same row style:
`quality` (RUWE, excess noise, visibility periods, covariance), `photometry`
(G, BP, RP, BP−RP), `uncertainties` (parallax, proper motions, radial velocity)
and the reference epoch of the source. A value the release does not publish is
written as unavailable, never as zero. On DR3 the blocks show only what DR3
publishes.

Two rows were added in DR4-05:

- **Qualité de la distance** — the four-level qualification of
  [science.md §18](science.md#18-distance-qualification), with its definition
  as a tooltip. Absent on a release that does not publish the indicators.
- **Pourquoi fixe** — shown only for a source that has a proper motion but no
  radial velocity while partial extrapolation is off. It says what to enable to
  see the source move, instead of leaving the reader with a fixed point and no
  reason.

The time controls now say "Maintenues fixes" instead of "Fixes", and the
warning states the hypothesis used when partial extrapolation is on: the radial
velocity is set to zero and the trajectory is correct only in the tangent
plane. The label of the stellar render variants wraps onto two lines instead of
being cut with an ellipsis, and the four HR statistics are a label/value grid,
not one concatenated sentence.

The overdensity measurements live in a collapsed disclosure, under the
inspector: a ten-row table plus two caveats (origin not established;
parallax-derived distance). Nothing is drawn on the map and nothing opens by
default.

## DR4-09 — selection, inspector and rendering

The full description, the measured values and the manual protocol are in
[dr4_09.md](dr4_09.md). This section only records what the interface shows.

**Star selection.** A click keeps the star whose sprite covers the cursor and
stands nearest to the camera, not the star whose centre passes closest to the
cursor. After the pointer stops, an amber ring and a label (`G <magnitude> ·
<distance> pc`) preview the target. Two switches sit above the star sheet:
"Selection precise" (wider tolerance, up to eight candidates) and "Aperçu au
survol". When two stars are under the cursor, the sheet lists them under
"Autres étoiles à cet endroit": identifier, apparent magnitude, catalogue
distance, cursor offset and depth relation.

**Star sheet.** Two bounded columns replace the elastic grid: labels wrap at
word boundaries, values may break inside a long identifier, and the panel keeps
its scroll area. No row and no value was removed.

**Rendering panel.** Photometry gains "Compression de saturation" (0–100 %,
default 0). Density gains "Rendu analytique" (colour from the ramp alone, fixed
size and opacity, normal blending) and "Verrouiller l'échelle" with two bound
fields; the legend then states the unit, the logarithmic scale, its bounds, the
treatment outside the scale, the resolution, the reference population and the
rendering in use.

**Distance rings.** Brighter lines, outlined labels, constant size in CSS
pixels, labels always readable. The existing toggle hides them.

## DR4-09-B — continuity, tone mapping, legibility

The full description, the measured values and the manual protocol are in
[dr4_09b.md](dr4_09b.md). What the interface shows:

**Release and profile change.** The page still reloads, because the server
rebuilds the catalogue, but the camera comes back at the same position,
orientation, pivot, field of view, mode and flight speed, and the timeline
comes back at the same absolute year. The slider offset is recomputed from the
reference epoch of the new catalogue (J2016.0 for DR3, J2017.5 for DR4); an
epoch outside the new horizon is clamped and `#time-adaptation` states the
applied year. The reset button of the timeline and the centring action remain
the only ways to move the camera on purpose.

**Rendering panel.** A "Courbe de luminance" select appears in Photometry, with
six operators (`linear`, `reinhard`, `reinhard-white`, `log`, `filmic`,
`shoulder`), default `filmic`, persisted under `gaia.tone-mapping`. A status
line gives the path in use: HDR accumulation with the buffer size, or the direct
path and its reason when the float target is unavailable. "Référence
photométrique" disables the curve entirely.

**Density legend.** One compact line (`sources par degré carré · low → high ·
population`) and a closed disclosure, "Méthode, échelle et limites", that holds
the method, the scale, the out-of-range treatment, the reference population and
the categorical warning. The warning text is unchanged.

**Distance rings.** Each label now slides **along its own circle** to avoid the
inspector, the dock, the rail and the release panel, so the label/circle pair
is never broken and no label disappears under a panel.

**Density settings.** The density mode, the analytic rendering, the scale lock
and the locked bounds now survive a reload and a release or profile change.
The state lives in `localStorage` under its own keys: `gaia.density-mode`
(`off`, `angular`, `volumetric`), `gaia.density-analytic`,
`gaia.density-scale-lock`, and one bounds entry per mode,
`gaia.density-bounds-angular` and `gaia.density-bounds-volumetric`. The two
bounds entries are separate because the units differ: a bound in sources/deg²
is never read as a bound in sources/pc³. When the mode changes while locked,
the new mode shows its own remembered bounds, or captures the automatic scale
of the active population if it has none. Unlocking clears the remembered
bounds, so the scale returns to the automatic maximum of the active
population. An invalid entry reverts to the last valid bounds and changes
nothing stored. The densities are always recomputed for the loaded
population; only the mode and the bounds are remembered. The full contract and
the browser checks are in [dr4_09b.md](dr4_09b.md) §10.
