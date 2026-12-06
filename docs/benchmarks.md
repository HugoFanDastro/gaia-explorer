# Benchmark procedure (TF01)

A short, repeatable measurement of the explorer on real hardware. Everything
here runs in the browser, on the real catalogue, with no remote acquisition.

Two machines are targeted: the owner's laptop with an **Intel Arc 140V** and the
second user's laptop with an **RTX 4060 Laptop**. The figures below are compared
between the two, never against the numbers measured on this development machine:
those come from a software renderer (SwiftShader) and say nothing about GPU
performance.

## What the procedure measures, and what it cannot

| Question | Measured by | Honest limit |
|---|---|---|
| Initial load | `performance` navigation entries plus the badge timestamp | includes catalogue download and shader compilation, not disk cache state |
| Frame interval P50/P95/P99 | the `requestAnimationFrame` sampler below | the browser's frame cadence; compositing is included, GPU time is not isolated |
| Smoothness of rotation, flight, time simulation | the same sampler, per scenario | a stable cadence at 60 Hz is the goal; below ~30 Hz a scenario is not smooth |
| Impact of HR, filters, render variants | same scenario, toggled | one variable at a time |
| WebGL errors | browser console, `webglcontextlost` listener | a silent driver failure can escape both |
| Velocity arrow near the camera | visual check, 10 px target | qualitative, not a number |

It does **not** isolate GPU time. To separate browser, CPU and GPU work, use
DevTools → Performance (one trace per scenario, look at *Frames*, *Scripting*,
*Rendering*, *GPU*), and `chrome://gpu` for the acceleration status.

## Preconditions

1. Read the version and the engine: open DevTools, console, run
   `navigator.userAgent`.
2. Confirm hardware acceleration and the actual GPU:
   `chrome://gpu` must say `Hardware accelerated` for *Canvas* and *WebGL*, and
   the console script in step 1 must print the laptop GPU (not `SwiftShader`).
3. Window **focused and full screen at 1920×1080** (or 2560×1440, but use the
   same resolution on both machines). A background tab suspends
   `requestAnimationFrame` and yields meaningless numbers.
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

## Step 2 — initial load

Reload with **Ctrl+Shift+R** (empty cache), then paste immediately:

```js
window.__benchLoadStart = performance.now();
(() => {
  const check = () => {
    const badge = document.getElementById("badge-catalogue");
    if (badge && badge.textContent.includes("sources")) {
      const navigation = performance.getEntriesByType("navigation")[0] || {};
      console.table({
        badgeSeconds: +((performance.now() - window.__benchLoadStart) / 1000).toFixed(2),
        domContentLoaded: Math.round(navigation.domContentLoadedEventEnd || 0),
        loadEvent: Math.round(navigation.loadEventEnd || 0)
      });
      return;
    }
    requestAnimationFrame(check);
  };
  check();
})()
```

Then reload once more without clearing the cache and repeat: the second figure
is the warm load. Report both.

## Step 3 — frame interval sampler

Paste once. It defines `__bench.start()` and `__bench.stop()`:

```js
window.__bench = {
  frames: [],
  stamps: new Set(),
  collecting: false,
  loop(now) {
    if (!this.stamps.has(now)) {
      this.stamps.add(now);
      const previous = this.last;
      this.last = now;
      if (this.collecting && previous && now > previous) {
        this.frames.push(now - previous);
      }
    }
    if (this.collecting) { requestAnimationFrame(t => this.loop(t)); }
  },
  start() {
    this.frames = [];
    this.stamps = new Set();
    this.last = null;
    this.collecting = true;
    requestAnimationFrame(t => this.loop(t));
    return "mesure en cours";
  },
  stop() {
    this.collecting = false;
    const values = this.frames.slice().sort((a, b) => a - b);
    const pick = q => values.length ? +values[Math.min(values.length - 1, Math.floor(q * values.length))].toFixed(1) : null;
    const result = {
      images: values.length,
      medianMs: pick(0.5),
      p95Ms: pick(0.95),
      p99Ms: pick(0.99),
      maxMs: values.length ? +values[values.length - 1].toFixed(1) : null,
      medianFps: pick(0.5) ? +(1000 / pick(0.5)).toFixed(1) : null
    };
    console.table(result);
    return result;
  }
};
"prêt"
```

Then, for each scenario: `__bench.start()`, wait **15 s** without touching the
window, `__bench.stop()`, and copy the printed table.

## Step 4 — the four scenarios

Reproducible, identical on both machines. Each line is pasted in the console;
wait for the interface to settle (about 1 s) before `__bench.start()`.

**S1 — rest.** Default atlas view, no motion. The baseline every other scenario
is compared to.

**S2 — automatic rotation.** The camera orbits the Sun:

```js
document.getElementById("auto-rotate").click()
```

**S3 — time simulation.** 10 000 years per second, playing:

```js
Array.from(document.querySelectorAll("button"))
  .find(b => b.textContent.trim() === "10 000 a/s").click();
document.getElementById("time-play").click()
```

**S4 — time, HR diagram and filters together.** S3 still running, plus:

```js
document.querySelector('[data-tool="hr"]').click();
document.querySelector('[data-tool="filters"]').click();
```

Stop S4 with `__bench.stop()`, then reload the page before the next scenario:
the timeline does not reset itself.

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
result; any entry must be copied into the report.

## Step 6 — fill the table and send it

One row per scenario per machine:

| Machine | Scenario | Images | Median ms | P95 ms | P99 ms | Median FPS | Notes |
|---|---|---|---|---|---|---|---|
| Intel Arc 140V | S1 | | | | | | |
| Intel Arc 140V | S2 | | | | | | |
| Intel Arc 140V | S3 | | | | | | |
| Intel Arc 140V | S4 | | | | | | |
| RTX 4060 Laptop | S1 | | | | | | |
| RTX 4060 Laptop | S2 | | | | | | |
| RTX 4060 Laptop | S3 | | | | | | |
| RTX 4060 Laptop | S4 | | | | | | |

With each table: the step 1 output (renderer, resolution, engine) and the step 2
load figures. Without them the numbers cannot be compared.

## Reference figures measured on this machine (software renderer only)

Measured on 6 December 2026, headless Chromium `Edg/158`, 1920×1080,
`ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader
driver)` — that is, **CPU rasterisation, no GPU at all**. These figures document
the procedure and the application's own overhead; they are **not** a hardware
performance claim and must not be presented as one.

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
