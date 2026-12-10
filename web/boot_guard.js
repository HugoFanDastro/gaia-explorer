/**
 * Garde de demarrage : aucun ecran d'attente indefini.
 *
 * `explorer.js` est un module : si une de ses dependances manque (404 sur un
 * fichier ajoute mais non declare, serveur reste sur une ancienne version), le
 * navigateur ne leve aucune exception visible et la page reste sur
 * « Chargement… » pour toujours. Ce script, charge avant le module, arme un
 * delai et ecoute les erreurs de chargement de ressources.
 *
 * Il n'ecrit jamais de HTML dynamique et ne modifie rien d'autre que le texte
 * d'etat et l'indicateur du bandeau.
 */

(function () {

    var TIMEOUT_MS = 20000;

    var watchdog = null;

    function report(message) {

        var status = document.getElementById("status");

        if (status) {
            status.textContent = "ERREUR : " + message;
        }

        var badge = document.getElementById("badge");

        if (badge) {
            badge.setAttribute("data-state", "error");
        }

        // Le message complet reste lisible dans la console pour le diagnostic.
        console.error("GAIA Explorer : " + message);

    }

    window.gaiaBootFailure = report;

    window.addEventListener("error", function (event) {

        if (window.__gaiaReady) {
            return;
        }

        var target = event && event.target;

        if (target && target.tagName === "SCRIPT") {
            report(
                "ressource JavaScript indisponible (" +
                (target.src || "module") +
                "). Rechargez la page après avoir mis à jour le serveur."
            );
            return;
        }

        if (event && event.message && /import|module/i.test(event.message)) {
            report(event.message);
        }

    }, true);

    window.addEventListener("unhandledrejection", function (event) {

        if (window.__gaiaReady) {
            return;
        }

        var reason = event && event.reason;

        report(
            "chargement interrompu (" +
            (reason && reason.message ? reason.message : "erreur inconnue") +
            ")."
        );

    });

    watchdog = window.setTimeout(function () {

        if (window.__gaiaReady || window.__gaiaBooted) {
            return;
        }

        report(
            "le chargement n'a pas démarré (" + (TIMEOUT_MS / 1000) +
            " s). Vérifiez que le serveur est à jour, puis rechargez la page."
        );

    }, TIMEOUT_MS);

    window.__gaiaClearWatchdog = function () {

        if (watchdog !== null) {
            window.clearTimeout(watchdog);
            watchdog = null;
        }

    };

})();
