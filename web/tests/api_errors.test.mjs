import test from "node:test";
import assert from "node:assert/strict";

import {
    validateApiResponse,
    formatApiError
} from "../binary_protocol.js";


test("API : reponse valide conservee", () => {

    const response = new Response("{}", {
        status: 200
    });

    assert.equal(
        validateApiResponse(response),
        response
    );

});


const httpCases = [
    [400, "Requete invalide"],
    [401, "Acces non autorise"],
    [403, "Acces non autorise"],
    [404, "Ressource introuvable"],
    [409, "Rechargez la page"],
    [422, "Parametres de requete invalides"],
    [429, "Trop de requetes"],
    [500, "Erreur interne du serveur"],
    [502, "Erreur interne du serveur"],
    [503, "Service temporairement indisponible"],
    [504, "Erreur interne du serveur"],
    [418, "Erreur HTTP"]
];


for (const [status, message] of httpCases) {

    test(`API : erreur HTTP ${status}`, () => {

        const response = new Response(null, {
            status
        });

        assert.throws(
            () => validateApiResponse(response),
            error => {

                assert.ok(error instanceof Error);

                assert.ok(
                    error.message.includes(message)
                );

                assert.ok(
                    error.message.includes(
                        `HTTP ${status}`
                    )
                );

                return true;

            }
        );

    });

}


test("API : message 404 personnalise", () => {

    const response = new Response(null, {
        status: 404
    });

    assert.throws(
        () => validateApiResponse(
            response,
            "Source introuvable."
        ),
        /Source introuvable/
    );

});


test("API : erreur 500 distincte d'une source absente", () => {

    const response = new Response(null, {
        status: 500
    });

    assert.throws(
        () => validateApiResponse(
            response,
            "Source introuvable."
        ),
        error => {

            assert.ok(
                error.message.includes(
                    "Erreur interne du serveur"
                )
            );

            assert.ok(
                !error.message.includes(
                    "Source introuvable"
                )
            );

            return true;

        }
    );

});


test("API : message de generation obsolete conserve", () => {

    const message =
        "Le catalogue a ete actualise. Rechargez la page.";

    assert.equal(
        formatApiError(new Error(message)),
        message
    );

});


test("API : erreur de communication", () => {

    const message = formatApiError(
        new TypeError("Failed to fetch")
    );

    assert.ok(
        message.includes(
            "Erreur de communication ou de traitement"
        )
    );

    assert.ok(
        message.includes("Failed to fetch")
    );

});


test("API : JSON invalide", () => {

    let error;

    try {
        JSON.parse("{invalid");
    } catch (caught) {
        error = caught;
    }

    assert.equal(
        formatApiError(error),
        "Reponse du serveur illisible."
    );

});


test("API : erreur scientifique conservee", () => {

    assert.equal(
        formatApiError(
            new Error("Index incoherent")
        ),
        "Index incoherent"
    );

});


for (const [index, value] of [
    null,
    undefined,
    "Erreur",
    42,
    {}
].entries()) {

    test(`API : erreur inattendue ${index}`, () => {

        assert.equal(
            formatApiError(value),
            "Erreur inattendue."
        );

    });

}