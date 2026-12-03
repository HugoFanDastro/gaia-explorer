/**
 * Chargement des designations d'une source, sans DOM.
 *
 * Deux garanties, testables sans navigateur :
 *
 * - une reponse tardive ne peut pas ecraser la fiche d'une autre etoile :
 *   chaque chargement porte un jeton, et seule la reponse du dernier
 *   chargement demande est retenue ;
 * - une source deja consultee n'est pas redemandee pendant la session.
 *
 * Le cache memoire est volontairement limite a la session : le cache
 * persistant vit cote serveur, dans le repertoire de donnees du projet.
 */

export function createDesignationLoader(fetchDesignations, options = {}) {

    if (typeof fetchDesignations !== "function") {
        throw new TypeError("Chargeur de designations invalide.");
    }

    const memory = options.memory ?? new Map();

    let token = 0;

    function keyFor(index, offline) {
        return String(index) + (offline ? "|offline" : "");
    }

    async function load(index, settings = {}) {

        const offline = Boolean(settings.offline);

        const key = keyFor(index, offline);

        const request = ++token;

        if (!settings.refresh && memory.has(key)) {

            return {
                response: memory.get(key),
                stale: false,
                fromMemory: true
            };

        }

        let response;

        try {

            response = await fetchDesignations(index, { offline });

        } catch (error) {

            if (request !== token) {
                return { response: null, stale: true, fromMemory: false };
            }

            throw error;

        }

        if (request !== token) {
            return { response: null, stale: true, fromMemory: false };
        }

        memory.set(key, response);

        return { response, stale: false, fromMemory: false };

    }

    function cancel() {
        token++;
    }

    function clear(index) {

        if (index === undefined) {
            memory.clear();
            return;
        }

        memory.delete(keyFor(index, false));
        memory.delete(keyFor(index, true));

    }

    return { load, cancel, clear, memory };

}
