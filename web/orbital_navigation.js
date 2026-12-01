
import * as THREE from "three";

export function createOrbitalNavigation(
    camera,
    renderer,
    controls,
    getSpeed
) {

    const canvas = renderer.domElement;

    const keys = new Set();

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

    const forward = new THREE.Vector3();

    const right = new THREE.Vector3();

    const direction = new THREE.Vector3();

    const displacement = new THREE.Vector3();

    const worldUp = new THREE.Vector3(0, 1, 0);

    const rotation = new THREE.Euler(
        0, 0, 0, "YXZ"
    );

    let enabled = false;

    let looking = false;

    let pointerId = null;

    let pivotDistance = 10;

    function clearMovement() {

        keys.clear();

    }

    function stopLooking() {

        if (!looking) {
            return;
        }

        looking = false;

        if (
            pointerId !== null &&
            canvas.hasPointerCapture(pointerId)
        ) {

            canvas.releasePointerCapture(pointerId);

        }

        pointerId = null;

        controls.enabled = enabled;

    }

    function setEnabled(value) {

        stopLooking();

        clearMovement();

        enabled = value;

    }

    function isEditing(event) {

        const element = event.target;

        return element instanceof HTMLElement && (
            element.matches(
                "input, textarea, select, button"
            ) ||
            element.isContentEditable
        );

    }

    document.addEventListener("keydown", event => {

        if (
            !enabled ||
            isEditing(event) ||
            !movementKeys.has(event.code)
        ) {

            return;

        }

        event.preventDefault();

        keys.add(event.code);

    });

    document.addEventListener("keyup", event => {

        keys.delete(event.code);

    });

    window.addEventListener("blur", () => {

        clearMovement();

        stopLooking();

    });

    document.addEventListener(
        "visibilitychange",
        () => {

            clearMovement();

            stopLooking();

        }
    );

    canvas.addEventListener("pointerdown", event => {

        if (
            !enabled ||
            !event.altKey ||
            event.button !== 0 ||
            event.pointerType !== "mouse"
        ) {

            return;

        }

        event.preventDefault();

        event.stopImmediatePropagation();

        controls.enabled = false;

        looking = true;

        pointerId = event.pointerId;

        pivotDistance = Math.max(
            camera.position.distanceTo(
                controls.target
            ),
            0.1
        );

        rotation.setFromQuaternion(
            camera.quaternion,
            "YXZ"
        );

        canvas.setPointerCapture(pointerId);

    }, true);

    canvas.addEventListener("pointermove", event => {

        if (
            !looking ||
            event.pointerId !== pointerId
        ) {

            return;

        }

        event.preventDefault();

        event.stopImmediatePropagation();

        const sensitivity = 0.003;

        rotation.y -=
            event.movementX * sensitivity;

        rotation.x -=
            event.movementY * sensitivity;

        const limit = Math.PI / 2 - 0.001;

        rotation.x = THREE.MathUtils.clamp(
            rotation.x,
            -limit,
            limit
        );

        rotation.z = 0;

        camera.quaternion.setFromEuler(rotation);

        camera.getWorldDirection(forward);

        controls.target.copy(
            camera.position
        ).addScaledVector(
            forward,
            pivotDistance
        );

    }, true);

    function finishPointer(event) {

        if (
            !looking ||
            event.pointerId !== pointerId
        ) {

            return;

        }

        event.preventDefault();

        event.stopImmediatePropagation();

        stopLooking();

    }

    canvas.addEventListener(
        "pointerup",
        finishPointer,
        true
    );

    canvas.addEventListener(
        "pointercancel",
        finishPointer,
        true
    );

    canvas.addEventListener(
        "lostpointercapture",
        stopLooking
    );

    function update(dt) {

        if (!enabled) {
            return;
        }

        direction.set(0, 0, 0);

        camera.getWorldDirection(forward);

        right.set(1, 0, 0).applyQuaternion(
            camera.quaternion
        );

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

            direction.add(worldUp);

        }

        if (
            keys.has("ControlLeft") ||
            keys.has("ControlRight")
        ) {

            direction.sub(worldUp);

        }

        if (direction.lengthSq() === 0) {

            return;

        }

        const boost = (
            keys.has("ShiftLeft") ||
            keys.has("ShiftRight")
        ) ? 5 : 1;

        direction.normalize();

        displacement.copy(
            direction
        ).multiplyScalar(
            getSpeed() * boost * dt
        );

        camera.position.add(displacement);

        controls.target.add(displacement);

    }

    return {

        update,

        setEnabled,

        isLooking: () => looking

    };

}
