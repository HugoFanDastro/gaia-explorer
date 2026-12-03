import test from "node:test";
import assert from "node:assert/strict";
import * as THREE from "three";
import { createCameraAutopilot } from "../camera_autopilot.js";

/**
 * Non-regression DA-R02 / DA-R03 :
 * - les commandes manuelles interrompent la composante automatique ;
 * - un nouveau centrage remplace le precedent ;
 * - aucun saut de camera, aucune reprise automatique de la rotation.
 */

function createCanvas() {

    const listeners = new Map();

    return {

        listeners,

        addEventListener(type, callback) {

            if (!listeners.has(type)) {
                listeners.set(type, []);
            }

            listeners.get(type).push(callback);

        },

        removeEventListener(type, callback) {

            const handlers = listeners.get(type) ?? [];

            const index = handlers.indexOf(callback);

            if (index >= 0) {
                handlers.splice(index, 1);
            }

        },

        emit(type, event = {}) {

            for (const handler of listeners.get(type) ?? []) {
                handler(event);
            }

        }

    };

}

function createRig(options = {}) {

    const camera = new THREE.PerspectiveCamera(60, 1, 0.01, 2000);

    camera.position.set(10, 5, 10);

    const controls = {

        target: new THREE.Vector3(0, 0, 0),

        minDistance: 0.1,

        maxDistance: 600,

        updates: 0,

        update() {
            this.updates++;
        }

    };

    const canvas = createCanvas();

    let clock = 0;

    const autopilot = createCameraAutopilot(camera, controls, {

        canvas,

        now: () => clock,

        duration: 1000,

        reduceMotion: options.reduceMotion ?? false

    });

    return {

        camera,
        controls,
        canvas,
        autopilot,

        advance(milliseconds) {
            clock += milliseconds;
        },

        tick() {
            autopilot.update();
        }

    };

}

test("Centrage : la cible est atteinte et le zoom est conserve", () => {

    const rig = createRig();

    const distanceBefore = rig.camera.position.distanceTo(
        rig.controls.target
    );

    const destination = new THREE.Vector3(3, 4, 5);

    assert.equal(rig.autopilot.flyTo(destination), true);

    assert.equal(rig.autopilot.isFlying(), true);

    rig.advance(500);
    rig.tick();

    const midway = rig.controls.target.clone();

    assert.ok(midway.length() > 0);
    assert.ok(midway.distanceTo(destination) > 0);

    rig.advance(600);
    rig.tick();

    assert.equal(rig.autopilot.isFlying(), false);
    assert.ok(rig.controls.target.distanceTo(destination) < 1e-9);

    assert.ok(
        Math.abs(
            rig.camera.position.distanceTo(rig.controls.target) -
            distanceBefore
        ) < 1e-9
    );

});

test("Centrage : la translation reste continue, sans saut", () => {

    const rig = createRig();

    rig.autopilot.flyTo(new THREE.Vector3(10, 0, 0));

    let previous = rig.controls.target.clone();

    for (let step = 0; step < 20; step++) {

        rig.advance(50);
        rig.tick();

        const current = rig.controls.target.clone();

        // 10 pc en 1 s avec une courbe d'acceleration douce : le pas le plus
        // rapide vaut ~1,4 pc. Un saut direct a la destination (10 pc en une
        // image) est donc exclu.
        assert.ok(
            current.distanceTo(previous) < 1.6,
            "deplacement d'une image trop grand"
        );

        previous = current;

    }

});

test("Zoom manuel : le centrage continue, le zoom automatique s'arrete", () => {

    const rig = createRig();

    const destination = new THREE.Vector3(-6, 2, 4);

    rig.autopilot.flyTo(destination, { distance: 2 });

    rig.advance(200);
    rig.tick();

    const distanceAtInterruption =
        rig.camera.position.distanceTo(rig.controls.target);

    rig.canvas.emit("wheel", { deltaY: -120 });

    rig.advance(400);
    rig.tick();

    const distanceLater =
        rig.camera.position.distanceTo(rig.controls.target);

    assert.ok(
        Math.abs(distanceLater - distanceAtInterruption) < 1e-9,
        "le zoom manuel doit rester maitre"
    );

    rig.advance(600);
    rig.tick();

    assert.equal(rig.autopilot.isFlying(), false);

    assert.ok(
        rig.controls.target.distanceTo(destination) < 1e-9,
        "le centrage spatial doit aboutir malgre le zoom manuel"
    );

});

test("Glisser sur la carte interrompt tout sans retour en arriere", () => {

    const rig = createRig();

    rig.autopilot.flyTo(new THREE.Vector3(20, 0, 0));

    rig.advance(300);
    rig.tick();

    const cameraBefore = rig.camera.position.clone();
    const targetBefore = rig.controls.target.clone();

    rig.canvas.emit("pointerdown", {});

    assert.equal(rig.autopilot.isFlying(), false);

    const cameraAfter = rig.camera.position.clone();
    const targetAfter = rig.controls.target.clone();

    assert.ok(cameraBefore.distanceTo(cameraAfter) < 1e-9);
    assert.ok(targetBefore.distanceTo(targetAfter) < 1e-9);

    rig.advance(2000);
    rig.tick();

    assert.ok(
        targetAfter.distanceTo(rig.controls.target) < 1e-9,
        "aucune reprise apres interruption"
    );

});

test("Un nouveau centrage remplace immediatement le precedent", () => {

    const rig = createRig();

    rig.autopilot.flyTo(new THREE.Vector3(50, 0, 0));

    rig.advance(400);
    rig.tick();

    const destination = new THREE.Vector3(0, 0, -12);

    rig.autopilot.flyTo(destination);

    rig.advance(1100);
    rig.tick();

    assert.ok(rig.controls.target.distanceTo(destination) < 1e-9);

});

test("Animations reduites : le centrage est instantane", () => {

    const rig = createRig({ reduceMotion: true });

    const destination = new THREE.Vector3(7, 1, -3);

    rig.autopilot.flyTo(destination);

    assert.equal(rig.autopilot.isFlying(), false);

    assert.ok(rig.controls.target.distanceTo(destination) < 1e-9);

});

test("Rotation automatique : orbite autour de la cible", () => {

    const rig = createRig();

    rig.controls.target.set(2, 0, 0);

    rig.camera.position.set(12, 0, 0);

    const radius = rig.camera.position.distanceTo(rig.controls.target);

    assert.equal(rig.autopilot.setAutoRotate(true), true);

    rig.tick();
    rig.advance(1000);
    rig.tick();

    const moved = rig.camera.position.distanceTo(
        new THREE.Vector3(12, 0, 0)
    );

    assert.ok(moved > 0.01, "la camera doit tourner");

    assert.ok(
        Math.abs(
            rig.camera.position.distanceTo(rig.controls.target) - radius
        ) < 1e-9
    );

});

test("Rotation automatique : arret definitif a la premiere intervention", () => {

    const rig = createRig();

    rig.autopilot.setAutoRotate(true);

    rig.tick();
    rig.advance(500);
    rig.tick();

    assert.equal(rig.autopilot.stopAutoRotation("selection"), true);

    const position = rig.camera.position.clone();

    rig.advance(5000);
    rig.tick();

    assert.ok(position.distanceTo(rig.camera.position) < 1e-9);
    assert.equal(rig.autopilot.isAutoRotating(), false);

});

test("Rotation automatique : refusee si animations reduites", () => {

    const rig = createRig({ reduceMotion: true });

    assert.equal(rig.autopilot.setAutoRotate(true), false);
    assert.equal(rig.autopilot.isAutoRotating(), false);

});

test("Deplacement clavier : coupe la rotation et la transition", () => {

    const rig = createRig();

    rig.autopilot.setAutoRotate(true);

    rig.tick();
    rig.advance(200);
    rig.tick();

    const keyTarget = createCanvas();

    rig.autopilot.dispose();

    const canvas = createCanvas();

    const autopilot = createCameraAutopilot(
        rig.camera,
        rig.controls,
        {
            canvas,
            keyTarget,
            now: () => 0,
            duration: 1000,
            reduceMotion: false
        }
    );

    autopilot.setAutoRotate(true);

    keyTarget.emit("keydown", {
        code: "KeyW",
        ctrlKey: false,
        metaKey: false
    });

    assert.equal(autopilot.isAutoRotating(), false);

    autopilot.flyTo(new THREE.Vector3(1, 0, 0));

    keyTarget.emit("keydown", {
        code: "KeyS",
        ctrlKey: false,
        metaKey: false
    });

    assert.equal(autopilot.isFlying(), false);

});
