import * as THREE from "three";

/**
 * Pilote automatique de camera.
 *
 * Deux responsabilites, et rien d'autre :
 *
 * 1. `flyTo` : transition de centrage continue (translation de la cible et,
 *    si l'utilisateur ne touche pas au zoom, ajustement de la distance).
 *    Toute commande manuelle interrompt immediatement la composante
 *    automatique concernee, sans retour force ni saut de camera (DA-R03).
 *
 * 2. `setAutoRotate` : rotation contemplative autour de la cible, uniquement
 *    en navigation orbitale, coupee a la moindre intervention (DA-R02).
 *    Aucune reprise automatique : seul l'utilisateur la reactive.
 *
 * Le module ne lit ni n'ecrit le DOM : il ne connait que la camera, les
 * controles OrbitControls et, facultativement, le canvas pour observer les
 * commandes manuelles. Les etats sont publies via `subscribe`.
 */

const DEFAULT_DURATION_MS = 620;

// Radians par seconde : un tour complet en ~2 min 20.
const AUTO_ROTATE_SPEED = 0.045;

const MOVEMENT_CODES = new Set([
    "KeyW",
    "KeyA",
    "KeyS",
    "KeyD",
    "Space",
    "ControlLeft",
    "ControlRight",
    "ShiftLeft",
    "ShiftRight",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight"
]);

function easeInOutCubic(value) {

    return value < 0.5
        ? 4 * value * value * value
        : 1 - Math.pow(-2 * value + 2, 3) / 2;

}

function prefersReducedMotion() {

    if (typeof window === "undefined" || !window.matchMedia) {
        return false;
    }

    return window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;

}

export function createCameraAutopilot(
    camera,
    controls,
    options = {}
) {

    if (!camera || !controls) {
        throw new Error("Camera ou controles absents.");
    }

    const canvas = options.canvas ?? null;

    const now = options.now ?? (() => performance.now());

    const reduceMotion =
        options.reduceMotion ?? prefersReducedMotion();

    const duration = Number.isFinite(options.duration)
        ? options.duration
        : DEFAULT_DURATION_MS;

    const listeners = new Set();

    const direction = new THREE.Vector3();

    const offset = new THREE.Vector3();

    const spherical = new THREE.Spherical();

    let transition = null;

    let autoRotate = false;

    let lastRotationTime = null;

    let rotationReason = null;

    let detachInputs = null;

    function publish() {

        const state = {
            autoRotate,
            flying: transition !== null,
            reducedMotion: reduceMotion
        };

        for (const listener of listeners) {
            listener(state);
        }

    }

    function currentDistance() {

        return Math.max(
            camera.position.distanceTo(controls.target),
            controls.minDistance || 0.001
        );

    }

    /**
     * Centre la camera sur `target`.
     *
     * `distance` est facultatif : par defaut le zoom courant est conserve.
     * Un appel remplace immediatement la transition precedente, sans
     * accumulation ni retour en arriere.
     */

    function flyTo(target, flyOptions = {}) {

        if (!target || !Number.isFinite(target.x)) {
            return false;
        }

        const requested = Number(flyOptions.distance);

        const fromDistance = currentDistance();

        const toDistance = Number.isFinite(requested) && requested > 0
            ? THREE.MathUtils.clamp(
                requested,
                controls.minDistance || 0.001,
                controls.maxDistance || 2000
            )
            : fromDistance;

        offset.copy(camera.position).sub(controls.target);

        if (offset.lengthSq() < 1e-12) {
            offset.set(1, 1, 1);
        }

        direction.copy(offset).normalize();

        const fromTarget = controls.target.clone();

        const toTarget = new THREE.Vector3(
            target.x,
            target.y,
            target.z
        );

        if (
            reduceMotion ||
            fromTarget.distanceToSquared(toTarget) < 1e-12 &&
            Math.abs(fromDistance - toDistance) < 1e-9
        ) {

            controls.target.copy(toTarget);
            camera.position.copy(toTarget)
                .addScaledVector(direction, toDistance);
            controls.update();
            transition = null;
            publish();
            return true;

        }

        transition = {
            start: now(),
            fromTarget,
            toTarget,
            direction: direction.clone(),
            fromDistance,
            toDistance,
            zoomLocked: false,
            previousTarget: fromTarget.clone()
        };

        publish();

        return true;

    }

    function cancel() {

        if (transition === null) {
            return false;
        }

        transition = null;
        publish();

        return true;

    }

    function cancelZoom() {

        if (transition === null || transition.zoomLocked) {
            return;
        }

        transition.zoomLocked = true;

        // La distance courante devient la reference : le pan continue,
        // le zoom manuel de l'utilisateur est desormais seul maitre.
        transition.fromDistance = currentDistance();
        transition.toDistance = transition.fromDistance;

    }

    function setAutoRotate(value) {

        const next = Boolean(value);

        if (next && reduceMotion) {
            autoRotate = false;
            rotationReason = "reduced-motion";
            publish();
            return false;
        }

        if (next === autoRotate) {
            publish();
            return autoRotate;
        }

        autoRotate = next;
        rotationReason = next ? null : "requested";
        lastRotationTime = null;

        publish();

        return autoRotate;

    }

    /**
     * Coupe la rotation automatique a la premiere intervention. Renvoie vrai
     * si elle etait active, ce qui permet a l'interface de refleter l'arret
     * sans jamais le relancer d'elle-meme.
     */

    function stopAutoRotation(reason = "interaction") {

        if (!autoRotate) {
            return false;
        }

        autoRotate = false;
        rotationReason = reason;
        lastRotationTime = null;

        publish();

        return true;

    }

    function toggleAutoRotate() {

        return setAutoRotate(!autoRotate);

    }

    function update() {

        const time = now();

        if (transition !== null) {

            const elapsed = time - transition.start;

            const progress = duration > 0
                ? Math.min(1, elapsed / duration)
                : 1;

            const eased = easeInOutCubic(progress);

            const target = transition.previousTarget
                .copy(transition.fromTarget)
                .lerp(transition.toTarget, eased);

            if (transition.zoomLocked) {

                // Pan seul : la camera conserve exactement le zoom et
                // l'orientation choisis par l'utilisateur.
                offset.copy(camera.position)
                    .sub(controls.target);

                controls.target.copy(target);

                camera.position.copy(target).add(offset);

            } else {

                const distance = THREE.MathUtils.lerp(
                    transition.fromDistance,
                    transition.toDistance,
                    eased
                );

                controls.target.copy(target);

                camera.position.copy(target)
                    .addScaledVector(
                        transition.direction,
                        distance
                    );

            }

            if (progress >= 1) {
                transition = null;
                publish();
            }

        }

        if (!autoRotate) {
            lastRotationTime = null;
            return;
        }

        if (lastRotationTime === null) {
            lastRotationTime = time;
            return;
        }

        const dt = Math.min(
            Math.max((time - lastRotationTime) / 1000, 0),
            0.1
        );

        lastRotationTime = time;

        if (dt <= 0) {
            return;
        }

        offset.copy(camera.position).sub(controls.target);

        spherical.setFromVector3(offset);

        spherical.theta -= AUTO_ROTATE_SPEED * dt;

        offset.setFromSpherical(spherical);

        camera.position.copy(controls.target).add(offset);

    }

    /**
     * Commandes manuelles : elles gagnent toujours.
     *
     * - molette ou pincement : coupe la rotation et poursuit le pan seul ;
     * - appui sur la carte : coupe la rotation et annule la transition ;
     * - touches de deplacement : coupe la rotation et annule la transition.
     *
     * On observe `pointerdown` et non `click` : un clic de selection est deja
     * une intervention manuelle, et une fin de glisser ne doit jamais laisser
     * une animation reprendre la main.
     */

    function attachInputs() {

        if (!canvas) {
            return () => {};
        }

        const onWheel = () => {

            stopAutoRotation("pointer");
            cancelZoom();

        };

        const onPointerDown = () => {

            stopAutoRotation("pointer");
            cancel();

        };

        const movementActive = options.movementActive ?? (() => true);

        const onKeyDown = event => {

            if (event.ctrlKey || event.metaKey) {
                return;
            }

            if (!MOVEMENT_CODES.has(event.code)) {
                return;
            }

            if (!movementActive()) {
                return;
            }

            stopAutoRotation("keyboard");
            cancel();

        };

        canvas.addEventListener("wheel", onWheel, {
            passive: true
        });

        canvas.addEventListener(
            "pointerdown",
            onPointerDown,
            true
        );

        const keyTarget = options.keyTarget ?? (
            typeof window !== "undefined" ? window : null
        );

        keyTarget?.addEventListener("keydown", onKeyDown);

        return () => {

            canvas.removeEventListener("wheel", onWheel);
            canvas.removeEventListener(
                "pointerdown",
                onPointerDown,
                true
            );
            keyTarget?.removeEventListener("keydown", onKeyDown);

        };

    }

    detachInputs = attachInputs();

    return {

        flyTo,

        cancel,

        cancelZoom,

        setAutoRotate,

        stopAutoRotation,

        toggleAutoRotate,

        update,

        isAutoRotating: () => autoRotate,

        isFlying: () => transition !== null,

        isReducedMotion: () => reduceMotion,

        lastStopReason: () => rotationReason,

        subscribe(listener) {

            listeners.add(listener);

            return () => listeners.delete(listener);

        },

        dispose() {

            detachInputs?.();
            detachInputs = null;
            listeners.clear();
            transition = null;
            autoRotate = false;

        }

    };

}
