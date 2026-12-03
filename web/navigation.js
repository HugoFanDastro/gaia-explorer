import * as THREE from "three";

import { createOrbitalNavigation } from "./orbital_navigation.js";

/**
 * Navigation de la carte : trois modes (orbital centre, pivot libre, vol
 * libre), capture de la souris et commandes clavier.
 *
 * Depuis l'integration Atlas, la navigation ne decide plus de l'apparence :
 * elle publie son mode (`onModeChange`) et delegue les transitions et la
 * rotation automatique au pilote automatique (`attachAutopilot`). Les
 * boutons Soleil et Vue globale appartiennent a la coque d'interface.
 */

function formatCoordinate(value) {

    return Number(value)
        .toLocaleString("fr-FR", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2
        })
        .replace(/-/g, "\u2212");

}

export function setupNavigation(
    camera,
    renderer,
    controls
) {

    const canvas = renderer.domElement;

    const speedInput = document.getElementById(
        "flight-speed"
    );

    const speedLabel = document.getElementById(
        "flight-speed-label"
    );

    const positionLabel = document.getElementById(
        "navigation-position"
    );

    const distanceLabel = document.getElementById(
        "navigation-distance"
    );

    const hint = document.getElementById(
        "navigation-hint"
    );

    let mode = "orbit";

    let autopilot = null;

    const modeListeners = new Set();

    const keys = new Set();

    const velocity = new THREE.Vector3();

    const direction = new THREE.Vector3();

    const forward = new THREE.Vector3();

    const right = new THREE.Vector3();

    const up = new THREE.Vector3();

    const targetVelocity = new THREE.Vector3();

    const rotation = new THREE.Euler(
        0, 0, 0, "YXZ"
    );

    const movementKeys = new Set([
        "KeyW",
        "KeyA",
        "KeyS",
        "KeyD",
        "Space",
        "ControlLeft",
        "ControlRight",
        "ShiftLeft",
        "ShiftRight"
    ]);

    let speed = Number(speedInput?.value ?? 1);

    const orbital = createOrbitalNavigation(
        camera,
        renderer,
        controls,
        () => speed
    );

    controls.enablePan = false;

    let lastTime = performance.now();

    let lastHudUpdate = 0;

    let suppressLock = false;

    const dragLook = {
        active: false,
        pointerId: null,
        x: 0,
        y: 0,
        distance: 0
    };

    function clearMovement() {

        keys.clear();

        velocity.set(0, 0, 0);

    }

    function isLocked() {

        return document.pointerLockElement === canvas;

    }

    function publishMode() {

        for (const listener of modeListeners) {
            listener(mode);
        }

    }

    function requestPointerLock() {

        if (isLocked()) {
            return Promise.resolve(true);
        }

        try {

            const result = canvas.requestPointerLock();

            if (result && typeof result.then === "function") {

                return result.then(
                    () => true,
                    () => false
                );

            }

            return Promise.resolve(true);

        } catch {

            return Promise.resolve(false);

        }

    }

    function setMode(nextMode) {

        if (
            !["orbit", "orbit_free", "flight"]
                .includes(nextMode)
        ) {

            throw new Error(
                "Mode de navigation invalide."
            );

        }

        if (nextMode === mode) {
            return;
        }

        const previousMode = mode;

        clearMovement();

        orbital.setEnabled(false);

        dragLook.active = false;
        dragLook.pointerId = null;

        mode = nextMode;

        if (mode === "flight") {

            controls.enabled = false;

            rotation.setFromQuaternion(
                camera.quaternion,
                "YXZ"
            );

            publishMode();

            return;

        }

        if (isLocked()) {

            document.exitPointerLock();

        }

        if (previousMode === "flight") {

            camera.getWorldDirection(forward);

            controls.target.copy(
                camera.position
            ).addScaledVector(forward, 10);

        }

        controls.enabled = true;

        controls.enablePan =
            mode === "orbit_free";

        orbital.setEnabled(
            mode === "orbit_free"
        );

        controls.update();

        publishMode();

    }

    if (speedInput) {

        speedInput.addEventListener("input", () => {

            speed = Number(speedInput.value);

            if (speedLabel) {
                speedLabel.textContent =
                    speed.toFixed(2) + " pc/s";
            }

        });

    }

    canvas.addEventListener("click", () => {

        if (mode !== "flight" || isLocked()) {
            return;
        }

        if (suppressLock) {
            suppressLock = false;
            return;
        }

        requestPointerLock().then(success => {

            if (!success && hint) {
                hint.textContent =
                    "Capture de la souris impossible.";
            }

        });

    });

    // Vol libre sans capture de la souris (tactile, ou refus du navigateur) :
    // glisser regarde autour de soi. Le clic de capture reste disponible.

    canvas.addEventListener("pointerdown", event => {

        if (mode !== "flight" || isLocked()) {
            return;
        }

        if (
            event.pointerType === "mouse" &&
            event.button !== 0
        ) {
            return;
        }

        dragLook.active = true;
        dragLook.pointerId = event.pointerId;
        dragLook.x = event.clientX;
        dragLook.y = event.clientY;
        dragLook.distance = 0;

        rotation.setFromQuaternion(
            camera.quaternion,
            "YXZ"
        );

        canvas.setPointerCapture(event.pointerId);

    });

    canvas.addEventListener("pointermove", event => {

        if (
            !dragLook.active ||
            event.pointerId !== dragLook.pointerId
        ) {
            return;
        }

        const dx = event.clientX - dragLook.x;
        const dy = event.clientY - dragLook.y;

        dragLook.x = event.clientX;
        dragLook.y = event.clientY;
        dragLook.distance += Math.abs(dx) + Math.abs(dy);

        if (dragLook.distance > 6) {
            suppressLock = true;
        }

        const sensitivity = 0.004;

        rotation.y -= dx * sensitivity;
        rotation.x -= dy * sensitivity;

        const limit = Math.PI / 2 - 0.001;

        rotation.x = THREE.MathUtils.clamp(
            rotation.x,
            -limit,
            limit
        );

        rotation.z = 0;

        camera.quaternion.setFromEuler(rotation);

    });

    function endDragLook(event) {

        if (
            !dragLook.active ||
            event.pointerId !== dragLook.pointerId
        ) {
            return;
        }

        dragLook.active = false;
        dragLook.pointerId = null;

        if (canvas.hasPointerCapture(event.pointerId)) {
            canvas.releasePointerCapture(event.pointerId);
        }

    }

    canvas.addEventListener("pointerup", endDragLook);
    canvas.addEventListener("pointercancel", endDragLook);

    document.addEventListener(
        "pointerlockchange",
        () => {

            clearMovement();

            if (mode !== "flight") {
                return;
            }

            if (hint) {
                hint.textContent = isLocked()
                    ? "Vol actif - Échap pour libérer la souris."
                    : "Cliquez dans la carte pour reprendre le vol.";
            }

        }
    );

    document.addEventListener(
        "pointerlockerror",
        () => {

            clearMovement();

            if (hint) {
                hint.textContent =
                    "Capture de la souris impossible.";
            }

        }
    );

    document.addEventListener("mousemove", event => {

        if (mode !== "flight" || !isLocked()) {
            return;
        }

        const sensitivity = 0.002;

        rotation.y -= event.movementX * sensitivity;

        rotation.x -= event.movementY * sensitivity;

        const limit = Math.PI / 2 - 0.001;

        rotation.x = THREE.MathUtils.clamp(
            rotation.x,
            -limit,
            limit
        );

        rotation.z = 0;

        camera.quaternion.setFromEuler(rotation);

    });

    document.addEventListener("keydown", event => {

        if (mode !== "flight" || !isLocked()) {
            return;
        }

        if (!movementKeys.has(event.code)) {
            return;
        }

        event.preventDefault();

        keys.add(event.code);

    });

    document.addEventListener("keyup", event => {

        keys.delete(event.code);

    });

    window.addEventListener(
        "blur",
        clearMovement
    );

    document.addEventListener(
        "visibilitychange",
        () => {

            clearMovement();

            lastTime = performance.now();

        }
    );

    function updateFlight(dt) {

        direction.set(0, 0, 0);

        camera.getWorldDirection(forward);

        right.set(1, 0, 0).applyQuaternion(
            camera.quaternion
        );

        up.set(0, 1, 0);

        if (keys.has("KeyW")) {
            direction.add(forward);
        }

        if (keys.has("KeyS")) {
            direction.sub(forward);
        }

        if (keys.has("KeyA")) {
            direction.sub(right);
        }

        if (keys.has("KeyD")) {
            direction.add(right);
        }

        if (keys.has("Space")) {
            direction.add(up);
        }

        if (
            keys.has("ControlLeft") ||
            keys.has("ControlRight")
        ) {
            direction.sub(up);
        }

        const boost = (
            keys.has("ShiftLeft") ||
            keys.has("ShiftRight")
        ) ? 5 : 1;

        if (direction.lengthSq() > 0) {
            direction.normalize();
        }

        targetVelocity.copy(direction).multiplyScalar(
            speed * boost
        );

        const smoothing = 1 - Math.exp(-8 * dt);

        velocity.lerp(
            targetVelocity,
            smoothing
        );

        if (velocity.lengthSq() < 0.00000001) {
            velocity.set(0, 0, 0);
        }

        camera.position.addScaledVector(
            velocity,
            dt
        );

    }

    function updateHud(now) {

        if (now - lastHudUpdate < 100) {
            return;
        }

        lastHudUpdate = now;

        const p = camera.position;

        if (positionLabel) {

            positionLabel.textContent =
                "X " + formatCoordinate(p.x) +
                " · Y " + formatCoordinate(p.y) +
                " · Z " + formatCoordinate(p.z) +
                " pc";

        }

        if (distanceLabel) {

            distanceLabel.textContent =
                formatCoordinate(p.length()) +
                " pc du Soleil";

        }

    }

    function update() {

        const now = performance.now();

        const dt = Math.min(
            (now - lastTime) / 1000,
            0.05
        );

        lastTime = now;

        if (mode === "flight" && isLocked()) {

            updateFlight(dt);

        } else if (mode === "orbit_free") {

            orbital.update(dt);

        }

        updateHud(now);

    }

    if (speedLabel) {
        speedLabel.textContent =
            speed.toFixed(2) + " pc/s";
    }

    return {

        update,

        setMode,

        getMode: () => mode,

        onModeChange(listener) {

            modeListeners.add(listener);

            listener(mode);

            return () => modeListeners.delete(listener);

        },

        attachAutopilot(pilot) {

            autopilot = pilot;

        },

        requestPointerLock,

        flyTo: (target, options) =>
            autopilot ? autopilot.flyTo(target, options) : false,

        cancelCameraMotion: () =>
            autopilot ? autopilot.cancel() : false,

        setAutoRotate: value =>
            autopilot ? autopilot.setAutoRotate(value) : false,

        stopAutoRotation: reason =>
            autopilot ? autopilot.stopAutoRotation(reason) : false,

        isAutoRotating: () =>
            autopilot ? autopilot.isAutoRotating() : false,

        isFlightMode: () => mode === "flight",

        isOrbitFreeMode: () => mode === "orbit_free",

        isLooking: () => orbital.isLooking() || dragLook.active,

        shouldUpdateOrbit: () =>
            mode !== "flight" &&
            !orbital.isLooking() &&
            !dragLook.active

    };

}
