"""Verification navigateur de la persistance des reglages de densite (DR4-09-B).

Pilote le navigateur installe (Edge ou Chrome) en mode sans fenetre, sur un
serveur de test isole, et lit les valeurs du moteur de rendu exposees par
`?diag=1` (`window.__gaiaDiag`), pas seulement l'apparence :

- `#density-mode`, `#density-analytic`, `#density-scale-lock`, bornes ;
- `material.uniforms.uDensityMode.value`, `uDensityAnalytic.value` ;
- `material.blending` (NormalBlending = 2, AdditiveBlending = 2? non : 1) ;
- `stars.geometry.attributes.densityClass.array` (empreinte complete) ;
- `#density-legend-meta` (unite, bornes, population) ;
- cles `localStorage` du mode et des bornes.

Le serveur de test doit tourner avec les catalogues prepares :

    ./.venv/Scripts/python.exe -m uvicorn src.api.server:app \
        --host 127.0.0.1 --port 8098 --no-server-header

    ./.venv/Scripts/python.exe tools/check_density_persistence.py \
        --url http://127.0.0.1:8098

Le script modifie l'etat du serveur de test (POST /api/release) : ne pas le
pointer sur le serveur du proprietaire.
"""

import argparse
import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

# Three.js : NormalBlending = 1, AdditiveBlending = 2.
NORMAL_BLENDING = 1
ADDITIVE_BLENDING = 2
BLENDING = {1: "normal", 2: "additive"}


def post_release(base, release, profile):
    payload = json.dumps({"release": release, "profile": profile}).encode()
    request = urllib.request.Request(
        base.rstrip("/") + "/api/release",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode())


def open_page(page, base, release, profile):
    url = base.rstrip("/") + "/explorer/?diag=1&release=" + release + "&profile=" + profile
    page.goto(url, wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__gaiaReady === true", timeout=120000)
    # Laisse le premier rendu et les gestionnaires de changement s'appliquer.
    page.wait_for_timeout(900)


def snapshot(page):
    return page.evaluate(
        """() => {
            const d = window.__gaiaDiag;
            const stars = d.stars ?? d.stars ?? d.scene?.getObjectByProperty?.("isPoints", true);
            const geom = stars?.geometry ?? d.stars?.geometry;
            const attr = geom?.attributes?.densityClass;
            const array = attr ? Array.from(attr.array) : [];
            // Empreinte simple et stable sur toute la population.
            let sum = 0, weighted = 0, nonZero = 0, max = 0;
            for (let i = 0; i < array.length; i++) {
                const v = Math.round(array[i] * 255);
                sum = (sum + v * (i + 1)) % 1000000007;
                weighted = (weighted + v * (i % 97 + 1)) % 1000000007;
                if (v > 0) nonZero++;
                if (v > max) max = v;
            }
            const material = d.material;
            const u = material?.uniforms ?? {};
            const keys = {};
            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);
                if (key && key.startsWith("gaia.density")) keys[key] = localStorage.getItem(key);
            }
            return {
                mode: document.getElementById("density-mode")?.value,
                analytic: document.getElementById("density-analytic")?.checked ?? null,
                locked: document.getElementById("density-scale-lock")?.checked ?? null,
                min: document.getElementById("density-scale-min")?.value ?? "",
                max: document.getElementById("density-scale-max")?.value ?? "",
                legendHidden: document.getElementById("density-legend")?.hidden ?? null,
                legendMeta: document.getElementById("density-legend-meta")?.textContent ?? "",
                legendDetail: document.getElementById("density-legend-detail-text")?.textContent ?? "",
                uDensityMode: u.uDensityMode?.value ?? null,
                uDensityAnalytic: u.uDensityAnalytic?.value ?? null,
                blending: material ? material.blending : null,
                population: array.length,
                populationText: array.length.toLocaleString("fr-FR"),
                nonZero,
                maxClass: max,
                sum,
                weighted,
                keys,
            };
        }"""
    )


# Les controles de densite vivent dans l'inspecteur, replie au chargement.
# Les evenements sont donc emis sur les elements reels du DOM, sans dependre
# de la visibilite du panneau.
def set_mode(page, mode):
    page.evaluate(
        """(mode) => {
            const select = document.getElementById("density-mode");
            select.value = mode;
            select.dispatchEvent(new Event("change", { bubbles: true }));
        }""",
        mode,
    )
    page.wait_for_timeout(300)


def toggle_box(page, element_id, checked):
    page.evaluate(
        """([id, checked]) => {
            const box = document.getElementById(id);
            if (box.checked !== checked) {
                box.checked = checked;
                box.dispatchEvent(new Event("change", { bubbles: true }));
            }
        }""",
        [element_id, checked],
    )
    page.wait_for_timeout(300)


def set_lock(page, locked):
    toggle_box(page, "density-scale-lock", locked)


def set_analytic(page, analytic):
    toggle_box(page, "density-analytic", analytic)


def set_bounds(page, low, high):
    page.evaluate(
        """([low, high]) => {
            for (const [id, value] of [["density-scale-min", low], ["density-scale-max", high]]) {
                const input = document.getElementById(id);
                input.value = String(value);
                input.dispatchEvent(new Event("change", { bubbles: true }));
            }
        }""",
        [low, high],
    )
    page.wait_for_timeout(300)


def reload(page):
    page.reload(wait_until="load", timeout=120000)
    page.wait_for_function("() => window.__gaiaReady === true", timeout=120000)
    page.wait_for_timeout(900)


class Checker:

    def __init__(self):
        self.rows = []
        self.failures = []

    def check(self, name, condition, detail=""):
        self.rows.append((name, bool(condition), detail))
        if not condition:
            self.failures.append(name + (" — " + str(detail) if detail else ""))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8098")
    parser.add_argument("--headed", action="store_true")
    args = parser.parse_args()

    base = args.url
    c = Checker()

    with sync_playwright() as play:
        browser = play.chromium.launch(
            channel="msedge",
            headless=not args.headed,
            args=["--enable-unsafe-swiftshader"],
        )
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page_errors = []
        console_errors = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "console",
            lambda message: console_errors.append(message.text)
            if message.type == "error"
            else None,
        )

        # --- Scenario 1 : DR4 Brut, reglages personnalises, verrouilles. ---
        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        page.evaluate("() => localStorage.clear()")
        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        base0 = snapshot(page)
        c.check("depart : mode off, aucune densite", base0["mode"] == "off"
                and base0["uDensityMode"] == 0.0, base0)

        set_mode(page, "volumetric")
        set_analytic(page, True)
        set_lock(page, True)
        custom = snapshot(page)
        c.check("DR4 Brut : mode volumique actif", custom["uDensityMode"] == 1.0)
        c.check("DR4 Brut : rendu analytique actif", custom["uDensityAnalytic"] == 1.0
                and custom["analytic"] is True)
        c.check("DR4 Brut : melange normal", custom["blending"] == NORMAL_BLENDING,
                BLENDING.get(custom["blending"]))
        c.check("DR4 Brut : bornes capturees et persistees",
                custom["min"] != "" and custom["max"] != ""
                and "gaia.density-bounds-volumetric" in custom["keys"], custom["keys"])
        c.check("DR4 Brut : legende verrouillee",
                "parsec cube" in custom["legendMeta"]
                and "échelle verrouillée" in custom["legendDetail"]
                and custom["population"] == 1864797
                and custom["populationText"] + " sources" in custom["legendMeta"],
                (custom["population"], custom["legendMeta"]))
        c.check("DR4 Brut : classes non nulles", custom["nonZero"] > 0
                and custom["maxClass"] == 255, (custom["nonZero"], custom["maxClass"]))
        preset = (custom["min"], custom["max"])

        # Bornes personnalisees non triviales : 12 -> 180.
        set_bounds(page, 12, 180)
        edited = snapshot(page)
        c.check("Saisie : bornes 12 -> 180 appliquees",
                edited["min"] == "12" and edited["max"] == "180"
                and "12 → 180" in edited["legendMeta"], edited["legendMeta"])
        c.check("Saisie : classes recalculees", edited["sum"] != custom["sum"])
        c.check("Saisie : bornes volumiques stockees",
                json.loads(edited["keys"].get("gaia.density-bounds-volumetric", "{}"))
                == {"min": 12, "max": 180}, edited["keys"])

        # Saisie invalide : etat coherent, aucun ecrasement.
        page.evaluate(
            """() => {
                const input = document.getElementById("density-scale-max");
                input.value = "0";
                input.dispatchEvent(new Event("change", { bubbles: true }));
            }"""
        )
        page.wait_for_timeout(300)
        invalid = snapshot(page)
        c.check("Saisie invalide : retour aux bornes valides",
                invalid["min"] == "12" and invalid["max"] == "180"
                and invalid["sum"] == edited["sum"]
                and json.loads(invalid["keys"].get("gaia.density-bounds-volumetric", "{}"))
                == {"min": 12, "max": 180}, invalid["keys"])

        # --- Scenario 2 : rechargement meme release/profil. ---
        reload(page)
        reloaded = snapshot(page)
        c.check("Rechargement : mode, analytique, verrou conserves",
                reloaded["mode"] == "volumetric" and reloaded["analytic"] is True
                and reloaded["locked"] is True)
        c.check("Rechargement : bornes identiques affichees",
                (reloaded["min"], reloaded["max"]) == ("12", "180"))
        c.check("Rechargement : memes classes (empreinte identique)",
                reloaded["sum"] == edited["sum"]
                and reloaded["weighted"] == edited["weighted"]
                and reloaded["nonZero"] == edited["nonZero"],
                (edited["sum"], reloaded["sum"]))
        c.check("Rechargement : memes uniformes et melange",
                reloaded["uDensityMode"] == 1.0
                and reloaded["uDensityAnalytic"] == 1.0
                and reloaded["blending"] == NORMAL_BLENDING,
                (reloaded["uDensityMode"], reloaded["uDensityAnalytic"], reloaded["blending"]))

        # --- Scenario 3 : DR4 Brut -> DR4 Strict, verrouille. ---
        post_release(base, "DR4", "strict")
        open_page(page, base, "DR4", "strict")
        strict = snapshot(page)
        c.check("DR4 Strict : mode, analytique, verrou conserves",
                strict["mode"] == "volumetric" and strict["analytic"] is True
                and strict["locked"] is True, strict)
        c.check("DR4 Strict : memes bornes 12 -> 180",
                strict["min"] == "12" and strict["max"] == "180"
                and "12 → 180" in strict["legendMeta"], strict["legendMeta"])
        c.check("DR4 Strict : population active dans la legende",
                strict["population"] > 0
                and strict["populationText"] + " sources" in strict["legendMeta"]
                and strict["population"] != edited["population"],
                (strict["population"], strict["legendMeta"]))
        c.check("DR4 Strict : classes recalculees pour la nouvelle population",
                strict["sum"] != edited["sum"] and strict["nonZero"] > 0,
                (edited["sum"], strict["sum"]))
        c.check("DR4 Strict : uniformes et melange conserves",
                strict["uDensityMode"] == 1.0
                and strict["uDensityAnalytic"] == 1.0
                and strict["blending"] == NORMAL_BLENDING,
                (strict["uDensityMode"], strict["uDensityAnalytic"], strict["blending"]))

        # --- Scenario 4 : deverrouillage -> bornes auto de la population active. ---
        set_lock(page, False)
        unlocked = snapshot(page)
        c.check("Deverrouillage : champs vides, pas de borne stockee",
                unlocked["min"] == "" and unlocked["max"] == ""
                and "gaia.density-bounds-volumetric" not in unlocked["keys"]
                and "gaia.density-bounds-angular" not in unlocked["keys"],
                unlocked["keys"])
        c.check("Deverrouillage : echelle automatique de DR4 Strict",
                "échelle automatique" in unlocked["legendDetail"]
                and unlocked["max"] != "180", unlocked["legendMeta"])

        # --- Scenario 5 : angulaire -> volumique, unites jamais transferees. ---
        set_lock(page, True)
        # Bornes volumiques capturees pour DR4 Strict.
        vol = snapshot(page)
        set_mode(page, "angular")
        ang = snapshot(page)
        c.check("Angulaire verrouillee : unites et bornes propres",
                "degré carré" in ang["legendMeta"]
                and "gaia.density-bounds-angular" in ang["keys"]
                and ang["mode"] == "angular", ang["legendMeta"])
        ang_bounds = json.loads(ang["keys"]["gaia.density-bounds-angular"])
        vol_bounds = json.loads(vol["keys"]["gaia.density-bounds-volumetric"])
        c.check("Angulaire : aucune borne volumique reprise",
                ang_bounds != vol_bounds and ang["max"] != vol["max"],
                (ang_bounds, vol_bounds))
        set_mode(page, "volumetric")
        back = snapshot(page)
        c.check("Retour volumique : bornes volumiques retrouvees",
                (back["min"], back["max"]) == (vol["min"], vol["max"])
                and back["sum"] == vol["sum"], (vol["min"], vol["max"], back["min"], back["max"]))

        # --- Scenario 6 : densite desactivee reste desactivee. ---
        set_mode(page, "off")
        reload(page)
        off = snapshot(page)
        c.check("Desactive : reste desactive apres rechargement",
                off["mode"] == "off" and off["uDensityMode"] == 0.0
                and off["legendHidden"] is True, off)
        c.check("Desactive : analytique non applique",
                off["uDensityAnalytic"] == 0.0)

        # --- Scenario 7 : DR4 Brut -> DR3 Brut non verrouille, recalcul auto. ---
        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        set_lock(page, False)
        set_analytic(page, False)
        set_mode(page, "volumetric")
        dr4 = snapshot(page)
        c.check("DR4 Brut : auto 0 -> 325,3", "325,3" in dr4["legendMeta"], dr4["legendMeta"])
        post_release(base, "DR3", "raw")
        open_page(page, base, "DR3", "raw")
        dr3 = snapshot(page)
        c.check("DR4 Brut -> DR3 Brut : mode et auto recalcules",
                dr3["mode"] == "volumetric"
                and dr3["population"] == 372226
                and dr3["populationText"] + " sources" in dr3["legendMeta"]
                and "5,0" in dr3["legendMeta"]
                and "325" not in dr3["legendMeta"],
                (dr3["population"], dr3["legendMeta"]))
        c.check("DR3 Brut : uniformes sans analytique",
                dr3["uDensityMode"] == 1.0 and dr3["uDensityAnalytic"] == 0.0
                and dr3["blending"] == ADDITIVE_BLENDING,
                (dr3["uDensityMode"], dr3["uDensityAnalytic"], dr3["blending"]))

        # --- Scenario 8 : DR3 Brut -> DR4 Brut non verrouille, recalcul auto. ---
        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        back_dr4 = snapshot(page)
        c.check("DR3 Brut -> DR4 Brut : auto recalculee 325,3",
                back_dr4["mode"] == "volumetric"
                and back_dr4["population"] == 1864797
                and back_dr4["populationText"] + " sources" in back_dr4["legendMeta"]
                and "325,3" in back_dr4["legendMeta"],
                (back_dr4["population"], back_dr4["legendMeta"]))

        # --- Scenario 9 : changements rapides, sans incoherence. ---
        page.evaluate(
            """() => {
                const select = document.getElementById("density-mode");
                for (const mode of ["angular", "volumetric", "off", "angular", "off", "volumetric"]) {
                    select.value = mode;
                    select.dispatchEvent(new Event("change"));
                }
            }"""
        )
        page.wait_for_timeout(400)
        rapid = snapshot(page)
        c.check("Changements rapides : etat final coherent",
                rapid["mode"] == "volumetric" and rapid["uDensityMode"] == 1.0
                and rapid["legendHidden"] is False
                and rapid["nonZero"] > 0
                and rapid["maxClass"] == 255
                and rapid["keys"].get("gaia.density-mode") == "volumetric",
                (rapid["mode"], rapid["keys"]))

        # --- Scenario 10 : echec de changement, etat intact. ---
        status = page.evaluate(
            """async () => {
                const response = await fetch("/api/release", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ release: "DR9", profile: "raw" })
                });
                return response.status;
            }"""
        )
        c.check("Echec de changement : HTTP 400, page intacte", status == 400, status)
        after_failure = snapshot(page)
        c.check("Echec de changement : aucun etat corrompu",
                after_failure["mode"] == "volumetric"
                and after_failure["legendHidden"] is False
                and after_failure["keys"] == rapid["keys"])

        # --- Scenario 11 : verrou inter-catalogues, densite volumique. ---
        # DR4 Brut -> DR3 Brut -> DR4 Brut, bornes personnalisees 12 -> 180.
        # Les classes sont lues dans densityClass : sous la borne basse (12),
        # toute densite de DR3 (maximum 5,02) tombe en classe 1, alors que DR4
        # depasse 180 et atteint la classe 255. C'est la preuve que la
        # classification chromatique utilise bien les bornes verrouillees.
        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        set_mode(page, "volumetric")
        set_analytic(page, True)
        set_lock(page, True)
        set_bounds(page, 12, 180)
        lock_dr4 = snapshot(page)
        c.check("Verrou volumique DR4 : bornes 12 -> 180, classes et moteur",
                lock_dr4["mode"] == "volumetric"
                and lock_dr4["analytic"] is True
                and lock_dr4["locked"] is True
                and (lock_dr4["min"], lock_dr4["max"]) == ("12", "180")
                and "12 → 180" in lock_dr4["legendMeta"]
                and "parsec cube" in lock_dr4["legendMeta"]
                and lock_dr4["population"] == 1864797
                and lock_dr4["maxClass"] == 255
                and lock_dr4["nonZero"] > 0
                and lock_dr4["uDensityMode"] == 1.0
                and lock_dr4["uDensityAnalytic"] == 1.0
                and lock_dr4["blending"] == NORMAL_BLENDING
                and json.loads(lock_dr4["keys"].get("gaia.density-bounds-volumetric", "{}"))
                == {"min": 12, "max": 180},
                lock_dr4)

        post_release(base, "DR3", "raw")
        open_page(page, base, "DR3", "raw")
        lock_dr3 = snapshot(page)
        c.check("Verrou volumique DR3 : memes bornes, mode et verrou conserves",
                lock_dr3["mode"] == "volumetric"
                and lock_dr3["analytic"] is True
                and lock_dr3["locked"] is True
                and (lock_dr3["min"], lock_dr3["max"]) == ("12", "180")
                and "12 → 180" in lock_dr3["legendMeta"]
                and "parsec cube" in lock_dr3["legendMeta"]
                and lock_dr3["population"] == 372226
                and json.loads(lock_dr3["keys"].get("gaia.density-bounds-volumetric", "{}"))
                == {"min": 12, "max": 180}
                and lock_dr3["uDensityMode"] == 1.0
                and lock_dr3["uDensityAnalytic"] == 1.0
                and lock_dr3["blending"] == NORMAL_BLENDING,
                lock_dr3)
        c.check("Verrou volumique DR3 : classification sous borne basse (classe 1)",
                lock_dr3["maxClass"] == 1 and lock_dr3["nonZero"] > 0,
                (lock_dr3["maxClass"], lock_dr3["nonZero"]))
        c.check("Verrou volumique : densites recalculees pour DR3",
                lock_dr3["sum"] != lock_dr4["sum"]
                and lock_dr3["nonZero"] != lock_dr4["nonZero"],
                (lock_dr4["sum"], lock_dr3["sum"]))

        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        lock_back = snapshot(page)
        c.check("Verrou volumique DR4 -> DR3 -> DR4 : retour identique",
                lock_back["mode"] == "volumetric"
                and lock_back["locked"] is True
                and (lock_back["min"], lock_back["max"]) == ("12", "180")
                and lock_back["population"] == 1864797
                and lock_back["sum"] == lock_dr4["sum"]
                and lock_back["weighted"] == lock_dr4["weighted"]
                and lock_back["nonZero"] == lock_dr4["nonZero"]
                and lock_back["maxClass"] == 255,
                (lock_dr4["sum"], lock_back["sum"]))

        # Deverrouillage : retour aux bornes automatiques de la population active.
        set_lock(page, False)
        vol_auto = snapshot(page)
        c.check("Verrou volumique : deverrouillage -> bornes automatiques",
                vol_auto["locked"] is False
                and vol_auto["min"] == "" and vol_auto["max"] == ""
                and "gaia.density-bounds-volumetric" not in vol_auto["keys"]
                and "échelle automatique" in vol_auto["legendDetail"]
                and "12 → 180" not in vol_auto["legendMeta"]
                and vol_auto["sum"] != lock_back["sum"],
                (vol_auto["keys"], vol_auto["legendMeta"]))

        # --- Scenario 12 : verrou inter-catalogues, densite angulaire. ---
        set_mode(page, "angular")
        set_lock(page, True)
        set_bounds(page, 20, 5000)
        lock_ang4 = snapshot(page)
        c.check("Verrou angulaire DR4 : bornes 20 -> 5000, unite degre carre",
                lock_ang4["mode"] == "angular"
                and lock_ang4["locked"] is True
                and (lock_ang4["min"], lock_ang4["max"]) == ("20", "5000")
                and "20 → 5" in lock_ang4["legendMeta"]
                and "échelle verrouillée" in lock_ang4["legendDetail"]
                and "degré carré" in lock_ang4["legendMeta"]
                and lock_ang4["population"] == 1864797
                and lock_ang4["maxClass"] == 255
                and lock_ang4["nonZero"] > 0
                and json.loads(lock_ang4["keys"].get("gaia.density-bounds-angular", "{}"))
                == {"min": 20, "max": 5000},
                lock_ang4)

        post_release(base, "DR3", "raw")
        open_page(page, base, "DR3", "raw")
        lock_ang3 = snapshot(page)
        c.check("Verrou angulaire DR3 : memes bornes, mode et verrou conserves",
                lock_ang3["mode"] == "angular"
                and lock_ang3["locked"] is True
                and (lock_ang3["min"], lock_ang3["max"]) == ("20", "5000")
                and "20 → 5" in lock_ang3["legendMeta"]
                and "échelle verrouillée" in lock_ang3["legendDetail"]
                and "degré carré" in lock_ang3["legendMeta"]
                and lock_ang3["population"] == 372226
                and json.loads(lock_ang3["keys"].get("gaia.density-bounds-angular", "{}"))
                == {"min": 20, "max": 5000}
                and lock_ang3["nonZero"] > 0,
                lock_ang3)
        c.check("Verrou angulaire : densites recalculees pour DR3",
                lock_ang3["sum"] != lock_ang4["sum"]
                and lock_ang4["maxClass"] == 255
                and lock_ang3["maxClass"] == 170,
                (lock_ang4["sum"], lock_ang3["sum"],
                 lock_ang4["maxClass"], lock_ang3["maxClass"]))

        post_release(base, "DR4", "raw")
        open_page(page, base, "DR4", "raw")
        lock_ang_back = snapshot(page)
        c.check("Verrou angulaire DR4 -> DR3 -> DR4 : retour identique",
                lock_ang_back["mode"] == "angular"
                and lock_ang_back["locked"] is True
                and (lock_ang_back["min"], lock_ang_back["max"]) == ("20", "5000")
                and lock_ang_back["population"] == 1864797
                and lock_ang_back["sum"] == lock_ang4["sum"]
                and lock_ang_back["weighted"] == lock_ang4["weighted"],
                (lock_ang4["sum"], lock_ang_back["sum"]))

        # Volumique verrouille sans borne memorisee (effacee au deverrouillage) :
        # capture sa propre echelle, jamais les bornes angulaires 20 -> 5000.
        set_mode(page, "volumetric")
        cross = snapshot(page)
        c.check("Angulaire -> volumique : aucune borne 20 -> 5000 reprise",
                cross["mode"] == "volumetric"
                and "parsec cube" in cross["legendMeta"]
                and "20 → 5" not in cross["legendMeta"]
                and "échelle verrouillée" in cross["legendDetail"]
                and cross["min"] != "20"
                and json.loads(cross["keys"].get("gaia.density-bounds-angular", "{}"))
                == {"min": 20, "max": 5000}
                and "gaia.density-bounds-volumetric" in cross["keys"],
                (cross["min"], cross["max"], cross["legendMeta"]))

        # Retour en angulaire puis deverrouillage : bornes automatiques deg².
        set_mode(page, "angular")
        set_lock(page, False)
        ang_auto = snapshot(page)
        c.check("Verrou angulaire : deverrouillage -> bornes automatiques",
                ang_auto["mode"] == "angular"
                and ang_auto["locked"] is False
                and ang_auto["min"] == "" and ang_auto["max"] == ""
                and "gaia.density-bounds-angular" not in ang_auto["keys"]
                and "gaia.density-bounds-volumetric" not in ang_auto["keys"]
                and "échelle automatique" in ang_auto["legendDetail"]
                and "20 → 5" not in ang_auto["legendMeta"]
                and ang_auto["sum"] != lock_ang_back["sum"],
                (ang_auto["keys"], ang_auto["legendMeta"]))

        # L'echec de changement volontaire (scenario 10) produit une ligne
        # reseau 400 attendue : elle n'est pas une erreur de l'application.
        unexpected = [text for text in console_errors if "status of 400" not in text]
        c.check("Aucune erreur JavaScript de page", not page_errors, page_errors)
        c.check("Aucune erreur console", not unexpected, unexpected)

        browser.close()

    for name, ok, detail in c.rows:
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else " :: " + str(detail)))

    print("\n%d verifications, %d echec(s)" % (len(c.rows), len(c.failures)))

    return 1 if c.failures else 0


if __name__ == "__main__":
    sys.exit(main())
