/**
 * Reglage du tone mapping (DR4-09-B).
 *
 * Le choix de l'operateur est expose, jamais impose : la liste vient de
 * `tone_mapping.js`, et chaque entree porte sa description. Quand le materiel
 * ne sait pas accumuler en haute dynamique, la liste est desactivee et la
 * raison est ecrite, plutot que de laisser croire a un traitement qui n'a pas
 * lieu.
 */

import {
    TONE_DEFAULT,
    TONE_LABELS,
    TONE_NOTES,
    TONE_OPERATORS
} from "./tone_mapping.js";

import {
    readPreference,
    writePreference
} from "./graphics_preferences.js";

export function setupToneControls(pipeline) {

    const select = document.getElementById("tone-mapping");

    const note = document.getElementById("tone-mapping-note");

    const status = document.getElementById("tone-mapping-status");

    if (!select || !pipeline) {
        return null;
    }

    select.replaceChildren();

    for (const operator of TONE_OPERATORS) {

        const option = document.createElement("option");

        option.value = operator;
        option.textContent = TONE_LABELS[operator];

        select.append(option);

    }

    const stored = readPreference("toneMapping");

    let operator = TONE_OPERATORS.includes(stored) ? stored : TONE_DEFAULT;

    function apply() {

        pipeline.setOperator(operator);

        select.value = operator;

        if (note) {
            note.textContent = TONE_NOTES[operator];
        }

        if (status) {

            const report = pipeline.report();

            status.textContent = report.available
                ? "Accumulation en haute dynamique active " +
                    "(tampon " + report.width + " × " + report.height +
                    ", " + Math.round(report.memoryBytes / 1048576) +
                    " Mio)."
                : report.reason;

        }

    }

    const report = pipeline.report();

    select.disabled = !report.available;

    if (!report.available) {

        select.title = report.reason;

    }

    select.addEventListener("change", () => {

        operator = TONE_OPERATORS.includes(select.value)
            ? select.value
            : TONE_DEFAULT;

        writePreference("toneMapping", operator);

        apply();

    });

    apply();

    return {

        apply,

        getOperator: () => operator,

        /** Etat publie apres un redimensionnement, pour que le texte suive. */
        refresh: apply

    };

}
