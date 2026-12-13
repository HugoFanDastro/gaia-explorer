# Benchmark procedure (TF02)

A short, repeatable measurement of the explorer on real hardware. Everything
here runs in the browser, on the real catalogue, with no remote acquisition.

**Storage of the measurements.** Every result of this procedure belongs in the
benchmark store added by OBS01 (`<DATA_DIR>/benchmarks/<kind>.jsonl`, written by
`python -m tools.obs_benchmark`), which records the protocol, the machine, the
software versions and the Git commit next to the numbers. The store refuses a
measurement that declares neither a unit nor a method, and its vocabulary keeps
`fps_raf` (callbacks), `fps_presented` (images shown) and `gpu_time` (timer
query) distinct. See [observability.md](observability.md).

Two experimental configurations are recorded, and they are never compared with
each other:

| Configuration | Renderer | Documented in |
|---|---|---|
| Owner's laptop, Intel Arc 140V, Edge, WebGL2 | hardware | *TF02-FINAL results* below |
| Development machine, headless Chromium, 1920×1080 | SwiftShader, CPU rasterisation | *TF01 reference figures*, kept at the end |

The SwiftShader figures document the procedure and the application's own
overhead; they say nothing about GPU performance. The second user's RTX 4060
Laptop has not been measured.

## What the procedure measures, and what it cannot

| Question | Measured by | Honest limit |
|---|---|---|
| Reception of the API data | `performance` resource entries, from the start of the navigation | says nothing about when the scene is usable |
| Availability of the WebGL scene | first frame after the catalogue badge is filled | a script callback, not a guaranteed presentation |
| Frame interval P50/P95/P99 | the `requestAnimationFrame` sampler below | the browser's frame cadence; compositing is included, GPU time is not isolated |
| Mean frame rate | interval count divided by cumulative interval duration | same limit; it is a callback rate, not a GPU rate |
| Smoothness of rotation, flight, time simulation | the same sampler, per scenario | a stable cadence at 60 Hz is the goal; below ~30 Hz a scenario is not smooth |
| Impact of HR, filters, render variants | same scenario, toggled | one variable at a time; the cost of the filtering itself is not isolated |
| WebGL errors | browser console, `webglcontextlost` listener | a silent driver failure can escape both |
| Velocity arrow near the camera | visual check, 10 px target | qualitative, not a number |

It does **not** isolate GPU time. To separate browser, CPU and GPU work, use
DevTools → Performance (one trace per scenario, look at *Frames*, *Scripting*,
*Rendering*, *GPU*), and `chrome://gpu` for the acceleration status.

## Measurement rules

These rules were fixed after the first round, where the numbers below were
collected. A measurement that breaks one of them is not comparable and is not
reported.

1. **Timing starts at the navigation, not at the console.** A script pasted after
   the load cannot see the load it is supposed to time: read
   `performance.getEntriesByType("navigation")` and
   `performance.getEntriesByType("resource")`, whose timestamps are relative to
   the navigation start.
2. **Data reception and scene availability are two different figures.** The last
   API response tells when the catalogue *arrived*; the first frame drawn after
   it is filled tells when the scene is *usable*. Report both, or say which one
   is missing.
3. **The mean frame rate comes from the samples.** `fps = interval count /
   cumulative duration`, never `1000 / P50`: the median interval alone ignores
   the distribution and hides long frames.
4. **Percentiles are taken by rank.** Sort the intervals, then take index
   `ceil(q · n) − 1`, clamped to `0 … n − 1` (0-based). This is the
   convention the TF02-FINAL measurements used; state it, because a
   different rule moves P95 and P99 by a frame.
5. **A scenario counts only if its filters are effectively applied.** Read the
   filter switches back and check that the retained-source counter changed from
   the unfiltered total; a click that did not apply measures the previous state.
6. **The time speed must not saturate the epoch.** The timeline covers
   ±100 000 years. At 10 000 yr/s it reaches the upper bound in 10 s and the
   remaining seconds measure a frozen catalogue; 1 000 yr/s over 30 s moves
   30 000 years and stays inside the range.
7. **A run is invalidated by a visibility or viewport change.** A background tab
   suspends `requestAnimationFrame`, and a window resize or a DPR change moves
   the work to another pixel count. Discard the run instead of reporting it.

## Preconditions

1. Read the version and the engine: open DevTools, console, run
   `navigator.userAgent`.
2. Confirm hardware acceleration and the actual GPU:
   `chrome://gpu` must say `Hardware accelerated` for *Canvas* and *WebGL*, and
   the console script in step 1 must print the laptop GPU (not `SwiftShader`).
3. Window **focused**, on mains power, with the other GPU and CPU consumers
   stopped (BOINC suspended, background services idle, video closed). Use the
   same window size on every machine and record it with its device pixel ratio.
4. Start from the atlas view at epoch `J2016.0`, no source selected, HR diagram,
   filters and rankings closed, timeline at `-100 000`, auto-rotation off.
5. `http://127.0.0.1:8010/explorer/` served locally on the same machine. Do not
   measure over Wi-Fi: network latency would mix with rendering.

## Step 1 — engine and GPU

Paste once, at the top of the console:

```js
(() => {
  const canvas = document.createElement("canvas");
  const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
  const ext = gl && gl.getExtension("WEBGL_debug_renderer_info");
  return {
    renderer: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : "inconnu",
    vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : "inconnu",
    resolution: [innerWidth, innerHeight, devicePixelRatio],
    userAgent: navigator.userAgent
  };
})()
```

Record the output. If `renderer` contains `SwiftShader`, `llvmpipe` or `Basic
Render Driver`, the browser is **not** using the GPU: stop, fix the flag
(`chrome://flags` → *Override software rendering list*), and start again.

## Step 2 — load: reception, then scene availability

Reload with **Ctrl+Shift+R** (empty cache) and, once the page is up, read the
navigation and resource timings. This is retroactive and needs no paste before
the load:

```js
(() => {
  const navigation = performance.getEntriesByType("navigation")[0] || {};
  const apis = performance.getEntriesByType("resource")
    .filter(entry => new URL(entry.name).pathname.startsWith("/api/"))
    .map(entry => ({
      path: new URL(entry.name).pathname,
      endMs: +entry.responseEnd.toFixed(1),
      transferMs: +(entry.responseEnd - entry.startTime).toFixed(1)
    }))
    .sort((a, b) => a.endMs - b.endMs);
  console.table(apis);
  return {
    lastApiEndMs: apis.length ? apis[apis.length - 1].endMs : null,
    htmlResponseEndMs: navigation.responseEnd ? +navigation.responseEnd.toFixed(1) : null,
    domContentLoadedMs: +navigation.domContentLoadedEventEnd.toFixed(1),
    loadEventMs: +navigation.loadEventEnd.toFixed(1)
  };
})()
```

The six API buffers are requested in parallel, so their individual durations do
not add; the figure that matters is `lastApiEndMs`.

Then reload once more without clearing the cache and repeat: the second figure
is the warm load. Report both, and the number of samples.

For scene availability, paste this **immediately after** the reload, before the
catalogue badge is filled; the value is only usable if it was armed in time:

```js
(() => {
  window.__sceneReadyMs = null;
  const armedAt = performance.now();
  const check = () => {
    const badge = document.getElementById("badge-catalogue");
    if (badge && badge.textContent.includes("sources") && /\d/.test(badge.textContent)) {
      requestAnimationFrame(() => {
        requestAnimationFrame(() => { window.__sceneReadyMs = +performance.now().toFixed(1); });
      });
      return;
    }
    if (performance.now() - armedAt < 60000) { requestAnimationFrame(check); }
  };
  requestAnimationFrame(check);
  return "armé à " + Math.round(armedAt) + " ms";
})()
```

`window.__sceneReadyMs` is the moment the badge was full on two consecutive
frames. It is a JavaScript callback time: it does not prove that the frame was
presented, and it does not include the first GPU flush.

## Step 3 — frame interval sampler

Paste once. It defines `__bench.start()` and `__bench.stop()`, computes the mean
rate from the samples, takes the percentiles by rank, and invalidates the run on
a visibility or viewport change:

```js
window.__bench = {
  frames: [],
  collecting: false,
  invalid: false,
  reason: "",
  start() {
    if (this.collecting) { return "mesure déjà en cours"; }
    this.frames = [];
    this.invalid = false;
    this.reason = "";
    this.last = null;
    this.startedAt = performance.now();
    this.collecting = true;
    this.onVisibility = () => {
      if (document.visibilityState !== "visible") { this.invalid = true; this.reason = "visibility"; }
    };
    this.onResize = () => { this.invalid = true; this.reason = "viewport"; };
    document.addEventListener("visibilitychange", this.onVisibility);
    window.addEventListener("resize", this.onResize);
    requestAnimationFrame(t => this.loop(t));
    return "mesure en cours";
  },
  loop(now) {
    const previous = this.last;
    this.last = now;
    if (this.collecting && previous !== null && now > previous) { this.frames.push(now - previous); }
    if (this.collecting) { requestAnimationFrame(t => this.loop(t)); }
  },
  stop() {
    this.collecting = false;
    document.removeEventListener("visibilitychange", this.onVisibility);
    window.removeEventListener("resize", this.onResize);
    const values = this.frames.slice().sort((a, b) => a - b);
    const total = values.reduce((sum, value) => sum + value, 0);
    const pick = q => values.length ? values[Math.min(values.length - 1, Math.max(0, Math.ceil(q * values.length) - 1))] : null;
    const round = value => value === null ? null : +value.toFixed(1);
    const result = {
      valid: !this.invalid,
      invalidReason: this.reason || null,
      intervals: values.length,
      seconds: +((performance.now() - this.startedAt) / 1000).toFixed(2),
      fpsMean: values.length && total > 0 ? +(values.length / (total / 1000)).toFixed(2) : null,
      p50Ms: round(pick(0.5)),
      p95Ms: round(pick(0.95)),
      p99Ms: round(pick(0.99)),
      maxMs: round(values.length ? values[values.length - 1] : null),
      over50ms: values.filter(value => value > 50).length
    };
    console.table(result);
    return result;
  }
};
"prêt"
```

Then, for each scenario: `__bench.start()`, wait **30 s** without touching the
window, `__bench.stop()`, and copy the printed table. A result with
`valid: false` is discarded and the scenario is repeated.

## Step 4 — the scenarios

Reproducible, identical on every machine. Each line is pasted in the console;
wait for the interface to settle (about 1 s) before `__bench.start()`.

**S1 — rest.** Default atlas view, no motion. The baseline every other scenario
is compared to.

**S2 — automatic rotation.** The camera orbits the Sun:

```js
document.getElementById("auto-rotate").click()
```

**S3 — time simulation.** 1 000 years per second, playing: the epoch moves
30 000 years in 30 s, well inside the ±100 000 range. Do not use 10 000 yr/s
here — it saturates the bound halfway through the run.

```js
document.querySelector('[data-speed="1000"]').click();
document.getElementById("time-play").click();
```

**S4 — time, filters and HR diagram together.** S3 still running, plus the
distance and magnitude cuts and the radial-velocity requirement, with the HR
diagram open. Setting `.checked` or `.value` from the console fires no event, so
each control is dispatched explicitly:

```js
const setSwitch = (id, value) => {
  const input = document.getElementById(id);
  input.checked = value;
  input.dispatchEvent(new Event("change", { bubbles: true }));
};
const setRange = (id, value) => {
  const input = document.getElementById(id);
  input.value = String(value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  input.dispatchEvent(new Event("change", { bubbles: true }));
};
setSwitch("filter-distance-enabled", true);
setRange("filter-distance", 10);
setSwitch("filter-magnitude-enabled", true);
setRange("filter-magnitude-min", 0);
setRange("filter-magnitude-max", 15);
setSwitch("filter-rv", true);
document.querySelector('[data-tool="hr"]').click();
```

Before starting the sampler, verify that the cuts really applied: the retained
count must be smaller than the catalogue total.

```js
(() => ({
  target: document.getElementById("filter-distance").value,
  distance: document.getElementById("filter-distance-enabled").checked,
  magnitude: document.getElementById("filter-magnitude-enabled").checked,
  magnitudeRange: [
    document.getElementById("filter-magnitude-min").value,
    document.getElementById("filter-magnitude-max").value
  ],
  radialVelocity: document.getElementById("filter-rv").checked,
  retained: document.getElementById("filter-count").textContent.trim(),
  percent: document.getElementById("filter-percent").textContent.trim()
}))()
```

Stop S4 with `__bench.stop()`, then reload the page before the next scenario:
the timeline and the filters do not reset themselves.

**Optional S5 — render variants.** Repeat S1 with each stellar variant, in the
render panel (`data-tool="render"`):

```js
document.querySelector('[data-tool="render"]').click();
document.querySelector('#stellar-profile [data-profile="1"]').click();  // 0..3
```

**Optional S6 — velocity arrow near the camera.** Search `barn`, click the
suggestion, enable the trajectory, then use *Rejoindre le passage au plus près*.
Check visually that the amber head stays a small cone, never a full-screen
triangle, and that it stays readable while approaching.

## Step 5 — WebGL errors and context loss

Paste once before the scenarios; it only reports:

```js
(() => {
  window.__webglErrors = [];
  window.addEventListener("webglcontextlost", event => {
    window.__webglErrors.push("context lost: " + (event.target.id || "canvas"));
  });
  const original = console.error;
  console.error = (...args) => {
    window.__webglErrors.push(args.map(String).join(" "));
    original.apply(console, args);
  };
  return "surveillance active";
})()
```

At the end of the session: `window.__webglErrors`. An empty array is the expected
result; any entry must be copied into the report. Driver messages that are not
application errors are reported as such, with their wording.

## Step 6 — fill the table and send it

One row per scenario per machine:

| Machine | Scenario | Intervals | Duration s | Mean FPS | P50 ms | P95 ms | P99 ms | Max ms | Notes |
|---|---|---|---|---|---|---|---|---|---|
| Intel Arc 140V | S1 | | | | | | | | |
| Intel Arc 140V | S2 | | | | | | | | |
| Intel Arc 140V | S3 | | | | | | | | |
| Intel Arc 140V | S4 | | | | | | | | |
| RTX 4060 Laptop | S1 | | | | | | | | |
| RTX 4060 Laptop | S2 | | | | | | | | |
| RTX 4060 Laptop | S3 | | | | | | | | |
| RTX 4060 Laptop | S4 | | | | | | | | |

With each table: the step 1 output (renderer, resolution, device pixel ratio,
engine), the step 2 figures (raw samples, warm and cold, last API response and,
when it was armed in time, the scene availability), and the state of the filters
and of the timeline for S3 and S4.

## Local campaign tool (DR4-09-B)

`tools/bench_explorer.py` automates a campaign on the development server, in
the installed Edge, headless, without taking the owner's window:

```
./.venv/Scripts/python.exe tools/bench_explorer.py --quick
./.venv/Scripts/python.exe tools/bench_explorer.py --out report.json --channel msedge
```

It forces each release and profile through `POST /api/release`, waits for
`window.__gaiaReady`, samples the intervals between `requestAnimationFrame`
callbacks, and writes the engine string, the device pixel ratio, the HDR
availability, the frame count, P50/P95/max and a JavaScript heap sample per
configuration. It exits non-zero on a page error. The scenarios reuse the
DR4-09 settings: rest and rotation, the four profiles, faint visibility 0, 35
and 100 %, photometric reference, the linear curve and the three density modes.

Campaign of 13 configurations, 13 December 2026, 1440 × 900, device pixel
ratio 1, headless Edge on ANGLE/D3D11 with a real GPU (Intel Arc 140V,
16 GB):

| Configuration | FPS | P50 ms | P95 ms | Max ms | Heap MiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| DR4 raw, rest | 60.0 | 16.7 | 17.9 | 18.5 | 232 |
| DR4 raw, rotation | 57.4 | 16.7 | 21.9 | 77.7 | 233 |
| DR4 standard | 60.0 | 16.7 | 17.6 | 18.6 | 82 |
| DR4 strict | 60.0 | 16.7 | 17.5 | 20.4 | 39 |
| DR3 raw | 60.0 | 16.7 | 17.4 | 19.6 | 64 |
| DR4 raw, faint 0 % | 60.0 | 16.7 | 17.6 | 18.3 | 268 |
| DR4 raw, faint 35 % | 60.0 | 16.7 | 18.0 | 19.0 | 235 |
| DR4 raw, faint 100 % | 58.9 | 16.7 | 21.0 | 36.6 | 234 |
| DR4 raw, photometric reference | 60.0 | 16.6 | 18.0 | 19.2 | 234 |
| DR4 raw, linear curve | 58.3 | 16.7 | 25.1 | 46.3 | 438 |
| DR4 raw, angular density | 57.5 | 16.5 | 24.0 | 102.0 | 250 |
| DR4 raw, volumetric density | 54.8 | 16.5 | 39.7 | 102.4 | 178 |
| DR4 raw, analytic density | 60.0 | 16.6 | 17.9 | 19.1 | 237 |

The HDR path is active in every exploration row. These are headless
measurements on one machine: they show that no scenario collapses and that
the HDR pass costs no frame at this resolution; they do not isolate GPU time,
and a cadence locked at 60 Hz hides the headroom.

## TF02-FINAL results — Intel Arc 140V

Measured by the owner on 6 December 2026, manually, with the reference graphics
profile. The assistant did not run these measurements and cannot reproduce them:
they are reported as transmitted.

| Item | Value |
|---|---|
| Machine | Lenovo Yoga, Intel Core Ultra 7 258V, 32 GB RAM |
| GPU | Intel Arc 140V |
| Browser / API | Edge, WebGL2 |
| Display | external screen, HDMI |
| Viewport (CSS px) | 1912 × 948 |
| Device pixel ratio | 1 |
| Observed cadence | 60 Hz |
| Power | mains |
| Background load | BOINC suspended, Freebuff idle, YouTube closed |
| Server | local development instance, `127.0.0.1:8010` |
| Catalogue | Gaia DR3, 372 226 sources |

### Load

Time of the last API response, measured from the start of the navigation:

| Cache | Samples (ms) | Mean (ms) | Median (ms) |
|---|---|---:|---:|
| Disabled | 563, 382, 457, 475, 372 | 449.8 | 457 |
| Enabled | 401, 448, 455, 353, 369 | 405.2 | 401 |

First detailed sample, per resource. The six requests are parallel, so these
durations do not add:

| Step | Value |
|---|---:|
| HTML response complete | 17.6 ms |
| DOMContentLoaded | 475.4 ms |
| `load` event | 479.6 ms |
| `/api/metadata` | 22 ms |
| positions | 70 ms |
| colours | 53 ms |
| magnitudes | 32 ms |
| scientific attributes | 88 ms |
| kinematics | 49 ms |

That sample is not labelled with its cache state, so it is reported as measured
and is not merged into either average.

Separate Edge Performance trace:

| Metric | Value |
|---|---:|
| LCP | 140 ms |
| CLS | 0.04 |
| Trace duration | 5.443 s |
| Scripting | 359 ms |
| System | 167 ms |
| Rendering | 93 ms |
| Painting | 45 ms |

The exact time at which the WebGL scene became usable was **not** established:
the scene-availability figure of step 2 is missing for this run.

### Fluidity

Intervals between `requestAnimationFrame` callbacks, about 30 s per scenario:

| Scenario | Mean FPS | P50 ms | P95 ms | P99 ms | Max ms | Intervals | Duration s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Rest | 60.00 | 16.70 | 16.80 | 16.80 | 19.20 | 1801 | 30.02 |
| Automatic rotation | 60.00 | 16.70 | 16.80 | 16.90 | 17.50 | 1801 | 30.02 |
| Time simulation | 60.00 | 16.70 | 16.80 | 16.90 | 19.90 | 1801 | 30.02 |
| Dynamic filtering | 60.00 | 16.70 | 16.90 | 17.00 | 17.30 | 1801 | 30.02 |
| Dynamic filtering + HR | 60.00 | 16.70 | 16.90 | 17.00 | 18.00 | 1800 | 30.00 |
| Filters + HR | 60.00 | 16.70 | 16.90 | 17.00 | 18.00 | 1801 | 30.02 |

Total: 10 805 intervals, 180.10 s cumulated, no interval above 50 ms.

Scenario configuration: start at epoch `J2016.0`; time speed 1 000 yr/s; the
dynamic filter cuts the distance at 10 pc; the last scenario combines a 10 pc
distance cut, an absolute magnitude between 0 and 15, the availability of a
radial velocity and an open HR diagram.

### Limits of this series

- The results are **manual measurements communicated by the owner**; Freebuff
  did not reproduce them independently.
- The state of the filters and of the simulation was **not recorded
  automatically**; the configuration above is what the owner reported, not a
  capture of the interface at measurement time.
- The server was already initialised: process start, catalogue loading into
  memory and the science products were excluded from the load figures.
- The API answers with `no-store`, so an *enabled* browser cache does not mean a
  cached catalogue: the two samples differ by the HTML, CSS and module caching
  only. The 405 ms and 450 ms figures are therefore close by construction.
- Five samples per cache state: **no dispersion figure is claimed** and the
  difference between the two means is not significant on this sample.
- The frame rate is a `requestAnimationFrame` callback rate. It does not measure
  GPU time and does not prove that every image was presented. A 60 Hz cadence
  with a 16.8 ms P95 is consistent with a smooth scene, not a proof of one.
- The GPU headroom is **unknown**: a scenario locked at the display cadence
  cannot show how much margin remains, and the maximum interval (19.9 ms) is a
  single long frame, not a trend.
- Only the reference graphics profile was measured. The four stellar variants
  and the typographic profiles were not benchmarked.
- Oracle, the RTX 4060 Laptop and any other configuration are **not evaluated**.
- The proper cost of the scientific filtering is **not isolated**: the two
  filtering scenarios add the HR diagram and the time propagation at once, and
  there is no filtered-without-HR counterpart.
- The internal computation time of the filters (the array pass and the buffer
  rebuild) was not measured in this series.

### Scope of the closure

**TF02 is closed for this perimeter only:** one machine, one browser, one
viewport, one graphics profile and one catalogue size. Reopening it requires a
second configuration, a stellar or typographic variant, or a change to the
scene that alters its cost. The RTX 4060 Laptop remains unmeasured, and no
figure above may be generalised to it.

## TF01 reference figures (software renderer only)

Kept for comparison of the procedure itself. Measured on 6 December 2026,
headless Chromium `Edg/158`, 1920×1080, `ANGLE (Google, Vulkan 1.3.0
(SwiftShader Device (Subzero)), SwiftShader driver)` — that is, **CPU
rasterisation, no GPU at all**. These figures document the procedure and the
application's own overhead; they are **not** a hardware performance claim and
must not be presented as one, nor compared with the Arc 140V table above.

| Scenario | Images / 12 s | Median ms | P95 ms | P99 ms | HUD FPS |
|---|---|---|---|---|---|
| S1 rest | 139 | 83.3 | 133.4 | 250.0 | 12.1 |
| S2 auto-rotation | 147 | 83.3 | 100.0 | 150.0 | 11.0 |
| S3 time simulation | 129 | 99.9 | 108.3 | 116.7 | 11.5 |
| S4 time + HR + filters | 132 | 91.7 | 100.1 | 166.7 | 11.4 |

Initial load in the same conditions: **12.8 s** on a cold profile (engine start,
catalogue transfer, shader compilation) and **1.4 s** on a warm reload. Server
side, `/api/encounters?limit=20` answers in 0.38 s and `/api/metadata` in 3 ms,
so the client-side delay observed while ranking was the software renderer
starving the main thread, not the API.

These runs used a 12 s window and the `HUD FPS` readout, and they predate the
measurement rules above: no mean rate from the samples, no filter-state capture,
and no invalidation on visibility change. They are kept as a record of the
earlier procedure, not as a reference for the corrected one.

## PC01 — initial catalogue load (measured)

Measured on 7 December 2026 on the development machine, on loopback, with the
372 226-source catalogue (sha256 `72b12fff…`, 26 661 426 bytes). The "before"
server is commit `4141460` checked out in a separate worktree and serving the
same catalogue on port 8020; the "after" server is the working tree on port
8021. Both were already initialised: process start, catalogue load and stream
preparation are excluded from the figures below.

### Payload, measured on the wire

| Stream | Before | After (gzip 6) | After, from cache |
|---|---:|---:|---:|
| positions | 4 466 712 B | 4 046 522 B | 0 B |
| colours | 1 116 678 B | 635 474 B | 0 B |
| magnitudes | 1 488 904 B | 1 286 924 B | 0 B |
| **first image** | **7 072 294 B** | **5 968 920 B** | **0 B** |
| kinematics | 5 955 616 B | 4 701 697 B | 0 B |
| scientific | 7 444 520 B | 4 432 527 B | 0 B |
| metadata | 977 B | 2 345 B | 2 345 B |
| **complete load** | **20 473 407 B** | **15 105 489 B** | **2 645 B** |

The resource-timing entries of the "after" page agree with curl to the byte, and
report `transferSize: 0` for the five streams on the warm reload.

### Preparation, once at startup

| Level | Compressed total | Compression time |
|---|---:|---:|
| 6 | 15 103 144 B | 0.42 s |
| 9 | 14 940 255 B | 0.90 s |

The service log reports 0.86 s for derivation plus preparation at level 6
(`catalogue_prepare_s`, derivation included). A 4-byte-plane shuffle before gzip
measured 13 981 808 B (7.4 % smaller) and was rejected: it would add a decoding
pass on the client for less than a megabyte.

### Distant access, read-only

`curl --resolve` to the production host on port 8443, which still runs the
"before" code; nothing was modified there.

| Item | Value |
|---|---:|
| Metadata round trip (established connection) | 0.33 s |
| Positions buffer (4 466 712 B) | 4.65 s and 8.86 s, two runs |
| Measured throughput | 0.50–0.96 MB/s |

At that throughput the measured payloads correspond to about 1.4 s less before
the first image (7.07 MB → 5.97 MB), about 27 s → 20 s for a complete cold load
(20.47 MB → 15.10 MB), and no catalogue transfer at all on a warm reload. Those
three figures are arithmetic on measured bytes and measured throughput; the new
client was **not** run end to end over that link.

### Wall clock on the development machine: not claimed

Samples of the time from bootstrap to the first image on the same build ranged
from 0.65 s to 5.17 s, and one further sample reached 13.9 s once four tabs of
the same WebGL scene were open at once; this machine renders in software and was
under load. The medians of three samples per version (3.36 s before, 2.95 s
after) are therefore **not** a result: an eightfold spread on a single build does
not distinguish the two versions. What the samples do show is that the work
between receiving the core streams and drawing the first image is bounded (about
0.45 s in the least perturbed sample), and that the HR diagram, the filters and
the shell are no longer part of it.

### Checks run for this series

- `pytest`: 738 passed, 1 skipped.
- `npm test` in `web/`: 344 passed, syntax check included.
- Cold, warm and revalidation (`304`) responses verified with curl; a stale
  generation answers `404` with `no-store`.
- SHA-256 of every decompressed stream compared with the metadata digest, in
  Python and in the browser.
- Warm reload: five of five streams from cache, metadata alone on the wire.
- Interrupted transfer: the loader retries once; a generation mismatch is never
  retried (unit tests).
- The HR diagram drew 281 600 non-transparent pixels and computed its normal
  statistics from the deferred scientific stream. Interactive checks that need
  `requestAnimationFrame` (live filtering, time playback) could not be driven
  here: the embedded browser keeps the page hidden, and Chrome suspends animation
  frames in a hidden page.

## PC01-FINAL — Linux ARM64 staging and memory budget (measured)

Run on the deployment host itself (aarch64, one vCPU, Python 3.14.7 from the
same interpreter the service uses) in a staging copy: `/opt/gaia-explorer` was
not written to, the unit was not restarted, and the two builds were served one
after the other on `127.0.0.1:8030`. Both used the same catalogue (372 226
sources, `72b12fff…f23f4f18`) and a virtual environment installed from
`requirements-lock.txt` (fastapi 0.165.0, uvicorn 0.55.0, numpy 2.5.5,
pandas 3.1.1).

| Check | Result |
| --- | --- |
| Test suite on ARM64 | 739 passed (the Windows-only skip does not apply) |
| Five stream digests, before vs after | identical (positions `5a051b09…`, colors `a3a32c8d…`, magnitudes `ddd7668f…`, kinematics `6ca23b4b…`, scientific `71927844…`) |
| Catalogue generation | `f4ff0e065040220b3b2c66b4d6801134`, the same value as on Windows for the same bytes |
| Stream route | `200`, `content-encoding: gzip`, `cache-control: private, max-age=604800, immutable`; a stale generation answers `404` |

Memory, measured from `/proc/<pid>/status` on the running process:

| Build | At readiness | After 300 binary requests |
| --- | ---: | ---: |
| Before PC01 | 484 596 kB | 484 652 kB |
| After PC01 | 539 180 kB | 539 236 kB |

The compressed buffers therefore cost **54.6 MB** (+11.3 %): 15.1 MB of gzip
output kept alongside the raw bytes, and about 39 MB of allocator retention left
by compressing the five streams in parallel threads. Peak equals steady state in
both builds (`VmHWM` = `VmRSS`), so preparation adds no separate transient peak,
and the footprint does not grow with traffic: +56 kB over 300 requests, and
+20 kB over 90 further requests spread on six concurrent connections.

Against the unit's `MemoryHigh=768M` / `MemoryMax=1G`: the deployment currently
holds 614 MiB of cgroup memory (658 MiB RSS, 589 MiB anonymous) with the old
code, so the projected footprint with PC01 is about **669 MiB**, i.e. 99 MiB
below `MemoryHigh` and 355 MiB below `MemoryMax`. It fits, with a margin worth
watching rather than a comfortable one.

That comparison needs one caveat. A freshly started process of the very same
deployed code uses 484 MB here, while the running service holds 658 MB, although
the deployed `src/api/server.py` and `web/explorer.js` are byte-identical to
`4141460` and both logs report the same 57.15 MiB catalogue in RAM. The gap is
retained heap accumulated during real traffic (the staging load tests do not
reproduce it); PC01 does not change it, but it is what makes the margin above
thin. No unit limit was modified. A DR4-scale catalogue (about 2 billion
sources, 586 GB) would not fit this unit at all.
