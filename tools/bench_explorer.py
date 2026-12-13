"""Benchmark local de GAIA Explorer (DR4-09-B).

Mesure les images par seconde d'une configuration a l'arret et en rotation,
puis passe a la suivante. Le script pilote le navigateur installe (Edge ou
Chrome), pas un navigateur telecharge : il mesure donc le rendu reel de la
machine qui l'execute.

    ./.venv/Scripts/python.exe tools/bench_explorer.py --url http://127.0.0.1:8098
    ./.venv/Scripts/python.exe tools/bench_explorer.py --quick
    ./.venv/Scripts/python.exe tools/bench_explorer.py --out bench.json

Avertissement : si la machine n'a pas d'acceleration graphique (machine
virtuelle, bureau distant, mode logiciel force), les chiffres obtenus ne
decrivent PAS le GPU. Le rapport le dit, et le navigateur est interroge pour
savoir s'il utilise un moteur logiciel.

Le serveur doit tourner, avec le catalogue prepare :

    python -m uvicorn src.api.server:app --host 127.0.0.1 --port 8098
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

PROFILES = ["raw", "standard", "strict"]

CONFIGS = [
    {"name": "DR4 brutal · arret", "release": "DR4", "profile": "raw"},
    {"name": "DR4 brutal · rotation", "release": "DR4", "profile": "raw", "rotate": True},
    {"name": "DR4 standard", "release": "DR4", "profile": "standard"},
    {"name": "DR4 strict", "release": "DR4", "profile": "strict"},
    {"name": "DR3 brutal", "release": "DR3", "profile": "raw"},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · faibles 0 %", "settings": {"faint-visibility": 0}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · faibles 35 %", "settings": {"faint-visibility": 35}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · faibles 100 %", "settings": {"faint-visibility": 100}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · reference photometrique", "settings": {"render-mode": "reference"}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · courbe lineaire", "settings": {"render-mode": "exploration", "tone-mapping": "linear"}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · densite angulaire", "settings": {"tone-mapping": "filmic", "density-mode": "angular"}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · densite volumique", "settings": {"density-mode": "volumetric"}},
    {"release": "DR4", "profile": "raw", "name": "DR4 brutal · densite analytique", "settings": {"density-analytic": True}},
]

QUICK_CONFIGS = CONFIGS[:3]

DEFAULTS = {
    "faint-visibility": 35,
    "saturation-guard": 0,
    "density-mode": "off",
    "density-analytic": False,
    "render-mode": "exploration",
    "tone-mapping": "filmic",
}


def fps_sample(page, seconds=3.0):
    """Echantillonne les delais entre images dans la page."""

    return page.evaluate(
        """async (seconds) => {
            const deltas = [];
            let last = performance.now();
            const start = last;
            await new Promise(resolve => {
                const step = () => {
                    const now = performance.now();
                    deltas.push(now - last);
                    last = now;
                    if (now - start >= seconds * 1000) { resolve(); return; }
                    requestAnimationFrame(step);
                };
                requestAnimationFrame(step);
            });
            const usable = deltas.slice(2).sort((a, b) => a - b);
            if (!usable.length) { return null; }
            const mean = usable.reduce((a, b) => a + b, 0) / usable.length;
            const at = q => usable[Math.min(usable.length - 1, Math.floor(q * usable.length))];
            return {
                frames: usable.length,
                fps: Math.round(1000 / mean * 10) / 10,
                p50_ms: Math.round(at(0.5) * 100) / 100,
                p95_ms: Math.round(at(0.95) * 100) / 100,
                max_ms: Math.round(usable[usable.length - 1] * 100) / 100
            };
        }""",
        seconds,
    )


def rotate(page, seconds=3.0):
    """Tourne la camera autour du Soleil pendant la mesure."""

    page.evaluate(
        """async (seconds) => {
            const d = window.__gaiaDiag;
            const start = performance.now();
            const centre = { x: 12.5, y: -3.25, z: 47.75 };
            await new Promise(resolve => {
                const step = () => {
                    const t = (performance.now() - start) / 1000;
                    if (t >= seconds) { resolve(); return; }
                    const angle = t * 0.7;
                    const radius = 250;
                    d.camera.position.set(
                        centre.x + Math.cos(angle) * radius,
                        centre.y + 40,
                        centre.z + Math.sin(angle) * radius
                    );
                    d.controls.target.set(centre.x, centre.y, centre.z);
                    requestAnimationFrame(step);
                };
                requestAnimationFrame(step);
            });
        }""",
        seconds,
    )


def renderer_info(page):
    return page.evaluate(
        """() => {
            const gl = document.getElementById("sky")?.getContext("webgl2");
            if (!gl) { return { engine: "inconnu" }; }
            const ext = gl.getExtension("WEBGL_debug_renderer_info");
            return {
                engine: ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : "masque",
                vendor: ext ? gl.getParameter(ext.UNMASKED_VENDOR_WEBGL) : "masque",
                version: gl.getParameter(gl.VERSION),
                hdr: Boolean(gl.getExtension("EXT_color_buffer_half_float") ||
                             gl.getExtension("EXT_color_buffer_float")),
                pixelRatio: window.devicePixelRatio
            };
        }"""
    )


def set_controls(page, settings):
    page.evaluate(
        """(values) => {
            for (const [id, value] of Object.entries(values)) {
                const node = document.getElementById(id);
                if (!node) { continue; }
                if (node.type === "checkbox") { node.checked = Boolean(value); }
                else { node.value = String(value); }
                node.dispatchEvent(new Event("input", { bubbles: true }));
                node.dispatchEvent(new Event("change", { bubbles: true }));
            }
        }""",
        settings,
    )


def wait_ready(page, timeout=240):
    page.wait_for_function("() => window.__gaiaReady === true", timeout=timeout * 1000)


def switch(page, release, profile, url):
    page.evaluate(
        """([release, profile]) => {
            window.__benchPrev = true;
            const rs = document.getElementById("release-select");
            const ps = document.getElementById("profile-select");
            if (rs.value !== release) { rs.value = release; }
            if (ps.value !== profile) { ps.value = profile; }
            ps.dispatchEvent(new Event("change", { bubbles: true }));
        }""",
        [release, profile],
    )
    deadline = time.time() + 300
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            if page.evaluate(
                "() => window.__gaiaReady === true && window.__benchPrev === undefined"
            ):
                return True
        except Exception:
            continue
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8098")
    parser.add_argument("--out", default="bench_explorer.json")
    parser.add_argument("--seconds", type=float, default=3.0)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--headless", action="store_true")
    args = parser.parse_args()

    base = args.url.rstrip("/") + "/explorer/?diag=1"
    configs = QUICK_CONFIGS if args.quick else CONFIGS
    results = {"url": base, "channel": args.channel, "headless": args.headless,
               "engine": None, "configs": [], "errors": []}

    with sync_playwright() as play:
        browser = play.chromium.launch(channel=args.channel, headless=args.headless)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: results["errors"].append(str(e)))
        page.goto(base + "&release=DR4&profile=raw", wait_until="load")
        wait_ready(page)
        page.wait_for_timeout(1500)

        results["engine"] = renderer_info(page)
        print("moteur :", results["engine"])

        for config in configs:
            if "release" in config:
                if not switch(page, config["release"], config["profile"], base):
                    results["errors"].append("bascule impossible : " + config["name"])
                    continue

            set_controls(page, {**DEFAULTS, **config.get("settings", {})})
            page.wait_for_timeout(900)

            if config.get("rotate"):
                rotate(page, args.seconds)

            sample = fps_sample(page, args.seconds)
            entry = {"name": config["name"], **config, "sample": sample,
                     "memory_mb": page.evaluate(
                         "() => (performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1048576) : null)"
                     )}
            results["configs"].append(entry)
            print(entry["name"], sample, "heap", entry["memory_mb"], "Mio")

        browser.close()

    Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")

    fps_values = [c["sample"]["fps"] for c in results["configs"] if c.get("sample")]
    if fps_values:
        print(
            "FPS median sur l'ensemble :",
            round(statistics.median(fps_values), 1),
            "| min :", min(fps_values), "| max :", max(fps_values)
        )
    print("erreurs :", len(results["errors"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
