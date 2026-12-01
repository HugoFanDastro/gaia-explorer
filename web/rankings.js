import {
    fetchCatalogue,
    validateApiResponse,
    formatApiError
} from "./binary_protocol.js";
import {
    MAX_SIMULATION_YEARS
} from "./time_science.js";
export function setupRankings(
    selection,
    timeController,
    catalogueRelease
) {

    const panel = document.getElementById("rankings-panel");
    const openButton = document.getElementById("rankings-open");
    const closeButton = document.getElementById("rankings-close");

    const mode = document.getElementById("rankings-mode");
    const horizon = document.getElementById("rankings-horizon");
    const limit = document.getElementById("rankings-limit");

    const horizonRow = document.getElementById("rankings-horizon-row");

        const availableHorizons = [
        ...new Set([
            ...[10000, 25000, 50000].filter(
                years => years <= MAX_SIMULATION_YEARS
            ),
            MAX_SIMULATION_YEARS
        ])
    ].sort((a, b) => a - b);

    horizon.replaceChildren();

    for (const years of availableHorizons) {

        const option = document.createElement("option");

        option.value = String(years);

        option.textContent =
            years.toLocaleString("fr-FR") + " ans";

        horizon.appendChild(option);

    }

    horizon.value = String(MAX_SIMULATION_YEARS);

    const status = document.getElementById("rankings-status");
    const results = document.getElementById("rankings-results");

    let controller = null;
    let version = 0;

    function format(value, digits = 2) {

        return Number(value).toLocaleString("fr-FR", {
            maximumFractionDigits: digits
        });
    }

    function createResult(row, rank, isVelocity) {

        const card = document.createElement("div");
        card.className = "ranking-result";

        const title = document.createElement("strong");

        title.textContent =
    "#" + rank + " - Gaia " +
    catalogueRelease + " " +
    row.source_id;

        const information = document.createElement("div");
        information.className = "ranking-information";

        if (isVelocity) {

            information.textContent =
                "Vitesse : " +
                format(row.speed_km_s, 3) +
                " km/s";

        } else {

            information.textContent =
                "Distance minimale : " +
                format(row.closest_distance_ly, 5) +
                " a.l.\n" +
                "Epoque relative : " +
                format(row.closest_time_years, 1) +
                " ans\n" +
                "Vitesse : " +
                format(row.speed_km_s) +
                " km/s";

        }

        const actions = document.createElement("div");
        actions.className = "ranking-actions";

        const selectButton = document.createElement("button");

        selectButton.textContent = "Explorer";

        selectButton.addEventListener("click", async () => {

            const selected =
                await selection.selectSource(row.index);

            if (selected === true) {

                document.getElementById(
                    "center-source"
                ).click();

            }

        });

        actions.appendChild(selectButton);

        if (!isVelocity) {

            const jumpButton =
                document.createElement("button");

            jumpButton.textContent = "Rejoindre l'epoque";

            jumpButton.addEventListener("click", async () => {

                const selected =
                    await selection.selectSource(row.index);

                if (selected !== true) {
                    return;
                }

                timeController.setEpoch(
                    row.closest_time_years
                );

                document.getElementById(
                    "time-panel"
                ).open = true;

                const checkbox = document.getElementById(
                    "trajectory-enabled"
                );

                checkbox.checked = true;

                checkbox.dispatchEvent(
                    new Event("change")
                );

                // Attendre la mise a jour de la position
                // selectionnee avant de centrer la camera.

                requestAnimationFrame(() => {

                    selection.update();

                    document.getElementById(
                        "center-source"
                    ).click();

                });

            });

            actions.appendChild(jumpButton);

        }

        card.append(title, information, actions);

        return card;
    }

    async function refresh() {

        const requestVersion = ++version;

        controller?.abort();

        controller = new AbortController();

        const isVelocity = mode.value === "speed";

        horizonRow.hidden = isVelocity;

        const params = new URLSearchParams({
            limit: limit.value
        });

        if (!isVelocity) {

            params.set("direction", mode.value);

            params.set("max_years", horizon.value);

        }

        const endpoint = isVelocity
            ? "/api/velocities"
            : "/api/encounters";

        status.textContent = "Calcul du classement...";

        results.replaceChildren();

        const start = performance.now();

        try {

            const response = await fetchCatalogue(
                endpoint + "?" + params.toString(),
                {
                    signal: controller.signal
                }
            );

            validateApiResponse(response);

            const data = await response.json();

            if (requestVersion !== version) {
                return;
            }

            if (
                !Array.isArray(data.results) ||
                data.count !== data.results.length
            ) {
                throw new Error("Resultat API incoherent");
            }

            const fragment =
                document.createDocumentFragment();

            data.results.forEach((row, index) => {

                fragment.appendChild(
                    createResult(
                        row,
                        index + 1,
                        isVelocity
                    )
                );

            });

            results.appendChild(fragment);

            status.textContent =
                format(data.count, 0) +
                " resultats / " +
                format(data.eligible_source_count, 0) +
                " sources a cinematique complete" +
                "\nCalcul et chargement : " +
                format(performance.now() - start, 0) +
                " ms";

            if (data.count === 0) {

                results.textContent =
                    "Aucun resultat pour ces criteres.";

            }

        } catch (error) {

            if (
                error.name === "AbortError" ||
                requestVersion !== version
            ) {
                return;
            }

            status.textContent =
    "ERREUR : " + formatApiError(error);

        }

    }

    openButton.addEventListener("click", () => {

        panel.hidden = !panel.hidden;

        if (!panel.hidden) {

            refresh();

        } else {

            version++;
            controller?.abort();

        }

    });

    closeButton.addEventListener("click", () => {

        panel.hidden = true;

        version++;

        controller?.abort();

    });

    for (const control of [mode, horizon, limit]) {

        control.addEventListener("change", refresh);

    }

}
