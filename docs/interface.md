# Interface

How the web client lays out its panels, what was measured in a real browser,
and what remains unverified. The scene, the tools and the scientific outputs are
described in [architecture.md](architecture.md) and [science.md](science.md);
this page is only about the interface shell.

## Layout model

The panels used to be positioned one by one with `position: fixed` and a
per-panel `z-index`. Several of them landed on top of each other at 1440×900.
Since mission G08-B the interface is laid out in **normal flow inside three
containers**:

| Container | Content | CSS |
|---|---|---|
| Left rail `#hud-left` | Status block, then the tool buttons and their panels: HR diagram toggle, scientific filters, interstellar distance, stellar rankings and the rankings list, navigation | `.hud-dock`, fixed, 350 px wide, `flex-direction: column`, `overflow-y: auto` |
| Right rail `#hud-right` | Selected source, distance panel, stellar rendering | `.hud-dock`, fixed, 320 px wide, `justify-content: flex-end` |
| Bottom band `#time-panel` | Time control, centred, 620 px wide | `<details>`, closed by default |

Inside a rail every child is `position: static` with `inset: auto` forced by the
`#hud-left > *` / `#hud-right > *` rule, which outranks the per-panel `#id`
rules that still carry the old coordinates. Two consequences:

- A panel cannot cover another panel of the same rail: the column stacks them.
- **No `z-index` was added.** The maximum value in `web/index.html` is still
  120, the level the HR panel already had. The fix relies on layout, not on
  stacking order.

The HR diagram keeps a fixed position, but it is now bounded on all four sides
instead of being sized by its content:

```css
#hr-panel { top: 150px; bottom: 76px; left: 50%; transform: translateX(-50%);
            width: min(660px, calc(100vw - 780px)); }

body:has(#time-panel[open]) #hr-panel { bottom: var(--time-dock-height); }
```

`--time-dock-height` (265 px) is the measured height of the open time band plus
a margin, so the diagram stops above it and the slider stays clickable while the
diagram is open. `:has()` is used so that closing the band gives the height back
to the diagram; the project targets a current Chromium only.

The diagram canvas keeps its 640×440 ratio: its width is capped as a function of
the viewport height rather than its height being clamped, because clamping the
height alone squashed the plot vertically.

```
#hr-canvas                                { width: min(100%, calc((100vh - 474px) * 1.4545)); }
body:has(#time-panel[open]) #hr-canvas    { width: min(100%, calc((100vh - 665px) * 1.4545)); }
```

## Window sizes verified

Measured on 1 December 2026 in the packaged Chromium, against the synthetic
4,200-source catalogue used for the G08 audits, with the HR panel, the rankings
list, a selected source and the time band all open at the same time. Geometry
comes from `getBoundingClientRect()`; reachability comes from
`document.elementFromPoint()` on each control.

| Window | Left rail | HR panel | Time band | Right rail | Overlaps | HR canvas |
|---|---|---|---|---|---|---|
| 1366×768 | 16–366 | 373–993 × 150–503 | 373–993 × 515–748 | 1026–1346 | none | 152×104 |
| 1440×900 | 16–366 | 373–1067 × 150–635 | 410–1030 × 647–880 | 1100–1420 | none | 344×236 |
| 1920×1080 | 16–366 | 613–1307 × 150–815 | 650–1270 × 827–1060 | 1580–1900 | none | 606×416 |

At each size the eight probes below resolved to the control itself, not to an
element covering it: time slider, play button, `#sources`, `#fps`,
navigation mode, magnitude limit, rankings close button, HR canvas. The document
itself does not scroll, and neither rail scrolls at these three sizes.

Captures are stored in `docs/internal/captures/` (not versioned). Only the
1366×768 one shows the complete layout: the 1440×900 and 1920×1080 captures were
cropped by the capture tool before reaching the right rail, so the geometry of
the right rail and of the band at those sizes rests on the DOM measurements
above, not on the images.

## Accessibility

Added in G08-B, with no claim of conformance:

| Element | Provision |
|---|---|
| Time slider `#time-slider` | `aria-label="Epoque relative depuis J2016.0, en annees"` |
| HR canvas `#hr-canvas` | `role="img"`, `aria-label` describing both axes, `aria-describedby="hr-stats"` (the counts already rendered under the plot) |
| 3D canvas | `role="img"`, `aria-label="Vue tridimensionnelle du voisinage solaire"`, `aria-describedby="scene-description"` set in `web/explorer.js` before the canvas is attached |
| Scene description | `<p id="scene-description" class="visually-hidden">`, one sentence on what the scene represents |
| Focus | `:focus-visible { outline: 2px solid #7fb2ff; outline-offset: 2px }` on every control |

Keyboard navigation was checked on the essential controls only: the search
field and its submit button, the rail buttons, the time slider and its three
buttons, the rankings and the close buttons are all reachable and take focus.
The 3D view itself is pointer-driven (orbit, pan, zoom); there is no keyboard
equivalent, and no attempt was made to expose the scene to assistive technology
beyond the text description.

**This is not a WCAG audit.** No success criterion was formally verified, no
screen reader was driven, colour contrast was not measured, and `prefers-reduced-motion`
is not handled.

## Known limitations

- At 1366×768, opening the HR diagram and the time band together leaves the
  plot about 150 px high. It remains readable and interactive, but a taller
  window is needed to see it comfortably.
- Window sizes other than the three above, scaling factors other than 100 % and
  browsers other than the packaged Chromium were not examined.
- The rails scroll when their content does not fit; at the three tested sizes
  they did not need to.
- A WebGL scene cannot be made equivalent to a text description. Only the
  selected source and the diagram statistics are available as text.

## Non-regression test

`tests/test_interface_structure.py` reads `web/index.html` and `web/explorer.js`
without a browser and asserts that:

- every docked panel is inside `#hud-left` or `#hud-right`;
- the rails are flex columns and their child rule neutralises inherited
  positioning;
- no `z-index` above 120 exists in the page;
- the HR panel keeps its four bounds and the `--time-dock-height` rule;
- the diagram canvas keeps an aspect-preserving width;
- the accessible names above are present.

It does not measure geometry: a real browser is still required to check that
nothing overlaps.
