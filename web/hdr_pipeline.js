import * as THREE from "three";

import {
    TONE_OPERATORS,
    TONE_DEFAULT,
    toneMapGlsl,
    toneOperatorIndex
} from "./tone_mapping.js";

/**
 * Accumulation lumineuse en haute dynamique, puis tone mapping (DR4-09-B).
 *
 * Avant cette mission, les sprites etaient melanges en additif directement
 * dans le framebuffer par defaut, en 8 bits. Des que la somme d'une region
 * depassait 1, la valeur etait ecretee : le detail interne des regions denses
 * etait perdu AVANT tout traitement, et aucune action sur l'opacite des
 * etoiles ne pouvait le retrouver.
 *
 * Ici, la scene est dessinee dans un tampon flottant (RGBA 16 bits par
 * composante), donc les intensites superieures a 1 sont conservees. Une passe
 * finale, sur un quad plein ecran, transforme la luminance accumulee avec un
 * operateur choisi, puis l'encode en sRGB pour l'ecran.
 *
 * Repli explicite : sans WebGL2 ni tampon flottant dessinable, la classe
 * reste inutilisable (`available` faux, `reason` renseignee) et l'appelant
 * dessine directement dans le canvas, comme avant. Aucun tone mapping n'est
 * alors annonce.
 *
 * Cout memoire : un tampon RGBA16F a la resolution du canvas, soit
 * 8 octets par pixel de dessin. Il est indique par `memoryBytes()`.
 */

const QUAD_VERTEX = `

    varying vec2 vUv;

    void main() {

        vUv = uv;
        gl_Position = vec4(position.xy, 0.0, 1.0);

    }

`;

function supportOf(renderer) {

    const capabilities = renderer?.capabilities;

    if (!capabilities) {

        return {
            available: false,
            reason: "Moteur graphique indisponible."
        };

    }

    if (!capabilities.isWebGL2) {

        return {
            available: false,
            reason:
                "WebGL 1 : tampon flottant dessinable indisponible. " +
                "Rendu direct, sans tone mapping."
        };

    }

    const extensions = renderer.extensions;

    const halfFloat = Boolean(
        extensions?.has?.("EXT_color_buffer_half_float")
    );

    const float = Boolean(
        extensions?.has?.("EXT_color_buffer_float")
    );

    if (!halfFloat && !float) {

        return {
            available: false,
            reason:
                "Tampon flottant non dessinable sur ce materiel. " +
                "Rendu direct, sans tone mapping."
        };

    }

    return {
        available: true,
        reason: float
            ? "WebGL 2, tampon flottant 16 bits dessinable."
            : "WebGL 2, tampon demi-flottant dessinable."
    };

}

export function createHdrPipeline(renderer, options = {}) {

    const support = supportOf(renderer);

    let operator = TONE_OPERATORS.includes(options.operator)
        ? options.operator
        : TONE_DEFAULT;

    // Le mode photometrique de reference reste sur le chemin direct : ses
    // conventions sont documentees depuis DR4-07 et ne doivent pas changer.
    let enabled = support.available && options.enabled !== false;

    let width = Math.max(1, Number(options.width) || 1);

    let height = Math.max(1, Number(options.height) || 1);

    let target = null;

    let quadScene = null;

    let quadCamera = null;

    let quadMaterial = null;

    let estimate = null;

    function buildTarget() {

        target?.dispose();

        target = new THREE.WebGLRenderTarget(width, height, {

            type: THREE.HalfFloatType,

            format: THREE.RGBAFormat,

            depthBuffer: true,

            stencilBuffer: false,

            // Aucun filtrage ni mipmap : la passe finale lit un texel par
            // pixel de dessin.
            minFilter: THREE.NearestFilter,

            magFilter: THREE.NearestFilter,

            generateMipmaps: false

        });

        // Le tampon contient de la lumiere lineaire : Three ne doit y
        // appliquer aucune conversion d'espace de couleur.
        target.texture.colorSpace = THREE.LinearSRGBColorSpace;

        estimate = null;

    }

    function buildQuad() {

        quadScene = new THREE.Scene();

        quadCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

        quadMaterial = new THREE.ShaderMaterial({

            uniforms: {

                uScene: { value: null },

                uToneOperator: { value: toneOperatorIndex(operator) },

                // Passe finale : aucune couleur n'est ecrite en dehors du quad.
                uEnabled: { value: 1 }

            },

            vertexShader: QUAD_VERTEX,

            fragmentShader: `

                uniform sampler2D uScene;

                uniform float uToneOperator;

                varying vec2 vUv;

                ${toneMapGlsl()}

                void main() {

                    vec4 radiance = texture2D(uScene, vUv);

                    // Luminance de la lumiere accumulee, non bornee : c'est
                    // cette valeur qui portait l'information perdue.
                    float luminance = max(
                        dot(
                            radiance.rgb,
                            vec3(0.2126, 0.7152, 0.0722)
                        ),
                        0.0
                    );

                    float mapped = toneMapLuminance(luminance);

                    // Teinte conservee : le rapport des canaux ne change pas,
                    // seule l'intensite est transformee.
                    vec3 hue = luminance > 0.000001
                        ? radiance.rgb / luminance
                        : vec3(0.0);

                    // Le canvas est premultiplie : la couleur porte deja
                    // l'alpha, donc la composition sur le ciel CSS reste un
                    // simple melange "over".
                    gl_FragColor = vec4(hue * mapped, mapped);

                    #include <colorspace_fragment>

                }

            `,

            transparent: true,

            blending: THREE.NoBlending,

            depthTest: false,

            depthWrite: false

        });

        quadMaterial.uniforms.uScene.value = target.texture;

        const quad = new THREE.Mesh(
            new THREE.PlaneGeometry(2, 2),
            quadMaterial
        );

        quad.frustumCulled = false;

        quadScene.add(quad);

    }

    if (support.available) {

        buildTarget();
        buildQuad();

    }

    function applyOperator(next) {

        operator = TONE_OPERATORS.includes(next) ? next : TONE_DEFAULT;

        if (quadMaterial) {
            quadMaterial.uniforms.uToneOperator.value =
                toneOperatorIndex(operator);
        }

        return operator;

    }

    function resize(nextWidth, nextHeight) {

        const w = Math.max(1, Math.round(Number(nextWidth) || 1));

        const h = Math.max(1, Math.round(Number(nextHeight) || 1));

        if (w === width && h === height) {
            return false;
        }

        width = w;
        height = h;

        if (target) {
            target.setSize(width, height);
            estimate = null;
        }

        return true;

    }

    /**
     * Dessine la scene. Rend la voie utilisee, pour qu'aucun rapport ne
     * pretende a une accumulation haute dynamique qui n'a pas eu lieu.
     */
    function render(scene, camera) {

        if (!enabled || !target || !quadScene) {

            renderer.setRenderTarget(null);
            renderer.render(scene, camera);

            return "direct";

        }

        const previousTarget = renderer.getRenderTarget();
        const previousAlpha = renderer.getClearAlpha();

        renderer.setRenderTarget(target);
        renderer.setClearAlpha(0);
        renderer.clear(true, true, false);
        renderer.render(scene, camera);

        renderer.setRenderTarget(previousTarget ?? null);
        renderer.setClearAlpha(previousAlpha);
        renderer.clear(true, true, false);
        renderer.render(quadScene, quadCamera);

        return "hdr";

    }

    return {

        get available() {
            return support.available;
        },

        get reason() {
            return support.reason;
        },

        get operator() {
            return operator;
        },

        getEnabled: () => enabled && support.available,

        setEnabled(value) {

            enabled = Boolean(value) && support.available;

            return enabled;

        },

        setOperator: applyOperator,

        resize,

        render,

        /** Octets estimes du tampon, sans compter les autres ressources. */
        memoryBytes() {

            if (estimate === null) {
                estimate = width * height * 8;
            }

            return estimate;

        },

        /** Etat publie dans l'interface et dans les rapports. */
        report() {

            return {
                available: support.available,
                reason: support.reason,
                active: enabled && support.available,
                operator,
                operatorIndex: toneOperatorIndex(operator),
                width,
                height,
                memoryBytes: this.memoryBytes(),
                path: enabled && support.available ? "hdr" : "direct"
            };

        },

        dispose() {

            target?.dispose();
            quadMaterial?.dispose();
            quadScene?.clear();

            target = null;
            quadMaterial = null;
            quadScene = null;

        }

    };

}
