
import * as THREE from "three";

import { createOrbitalNavigation } from "./orbital_navigation.js";

export function setupNavigation(
    camera,
    renderer,
    controls
) {

    const canvas = renderer.domElement;

    const modeButton = document.getElementById(
        "navigation-mode"
    );

    const sunButton = document.getElementById(
        "return-sun"
    );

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

    const initialPosition = camera.position.clone();

    const initialTarget = controls.target.clone();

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

    let speed = Number(speedInput.value);

    const orbital = createOrbitalNavigation(
    camera,
    renderer,
    controls,
    () => speed
);

controls.enablePan = false;

    let lastTime = performance.now();

    let lastHudUpdate = 0;

    function clearMovement() {

        keys.clear();

        velocity.set(0, 0, 0);

    }

    function isLocked() {

        return document.pointerLockElement === canvas;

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

    mode = nextMode;

    if (mode === "flight") {

        controls.enabled = false;

        rotation.setFromQuaternion(
            camera.quaternion,
            "YXZ"
        );

        modeButton.textContent =
            "Mode : vol libre";

        hint.textContent =
            "Clique dans la carte pour piloter. " +
            "Echap pour liberer la souris.";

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

    if (mode === "orbit_free") {

        modeButton.textContent =
            "Mode : orbital libre";

        hint.textContent =
            "Clic gauche : rotation. " +
            "Clic droit : translation. " +
            "Alt + clic gauche : orientation. " +
            "Clavier : deplacement.";

    } else {

        modeButton.textContent =
            "Mode : orbital centre";

        hint.textContent =
            "Rotation et zoom autour du pivot fixe.";

    }

}


    modeButton.addEventListener("click", () => {

    const modes = [
        "orbit",
        "orbit_free",
        "flight"
    ];

    const index = modes.indexOf(mode);

    setMode(
        modes[(index + 1) % modes.length]
    );

});
    speedInput.addEventListener("input", () => {

        speed = Number(speedInput.value);

        speedLabel.textContent =
            speed.toFixed(2) + " pc/s";

    });

    canvas.addEventListener("click", () => {

        if (mode !== "flight" || isLocked()) {
            return;
        }

        try {

            const result = canvas.requestPointerLock();

            if (result && result.catch) {

                result.catch(() => {

                    hint.textContent =
                        "Capture de la souris impossible.";

                });

            }

        } catch {

            hint.textContent =
                "Capture de la souris impossible.";

        }

    });

    document.addEventListener(
        "pointerlockchange",
        () => {

            clearMovement();

            if (mode !== "flight") {
                return;
            }

            hint.textContent = isLocked()
                ? "Vol actif - Echap pour liberer la souris."
                : "Clique dans la carte pour reprendre le vol.";

        }
    );

    document.addEventListener(
        "pointerlockerror",
        () => {

            clearMovement();

            hint.textContent =
                "Capture de la souris impossible.";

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

    sunButton.addEventListener("click", () => {

    setMode("orbit");

    clearMovement();

    controls.target.set(0, 0, 0);

    camera.position.set(1, 0.5, 1);

    controls.update();

});

    document.getElementById("global-view")
    .addEventListener("click", () => {

        setMode("orbit");

        clearMovement();

        camera.position.copy(initialPosition);

        controls.target.copy(initialTarget);

        controls.update();

    });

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

        positionLabel.textContent =
            "X : " + p.x.toFixed(2) +
            " | Y : " + p.y.toFixed(2) +
            " | Z : " + p.z.toFixed(2) +
            " pc";

        distanceLabel.textContent =
            "Distance au Soleil : " +
            p.length().toFixed(2) +
            " pc";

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

    speedLabel.textContent =
        speed.toFixed(2) + " pc/s";

    return {

    update,

    setMode,

    isFlightMode: () => mode === "flight",

    isOrbitFreeMode: () => mode === "orbit_free",

    isLooking: () => orbital.isLooking(),

    shouldUpdateOrbit: () =>
        mode !== "flight" &&
        !orbital.isLooking()

};

}
