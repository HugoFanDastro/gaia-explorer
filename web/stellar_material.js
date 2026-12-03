import * as THREE from "three";

/**
 * Rendu stellaire : un seul nuage de points, trois profils de shader.
 *
 * Les trois variantes ne changent que la repartition entre le coeur et le halo,
 * la taille affichee et l'opacite (uniform `uProfile`) : la geometrie, les
 * buffers, les positions, les couleurs BP-RP et les magnitudes ne sont jamais
 * reconstruits. Comparer les profils ne coute donc qu'un changement d'uniform
 * et ne peut pas deplacer la camera ni perdre la selection.
 *
 * - 0 : realisme fin, proche du rendu historique (coeur serre, halo discret).
 * - 1 : equilibre, coeur fin et halo progressif modere (profil par defaut).
 * - 2 : immersion, halo plus large et plus lumineux, sans pastille nette.
 *
 * La taille et la luminosite affichees sont illustratives : elles servent la
 * lecture de la scene, elles ne representent pas des diametres physiques.
 */

export function createStellarMaterial(renderer) {

    const material = new THREE.ShaderMaterial({

        uniforms: {

            uDeltaYears: {
                value: 0.0
            },

            uIncludePartial: {
                value: false
            },

            uPhotometric: {
                value: true
            },

            uExposure: {
                value: 0.0
            },

            uPixelRatio: {
                value: renderer.getPixelRatio()
            },

            uMagnitudeLimit: {
                value: 18.0
            },

            uNightVision: {
                value: false
            },

            uProfile: {
                value: 1.0
            }

        },

        vertexShader: `

            attribute vec3 stellarColor;

            attribute float absoluteMagnitude;

            attribute float magnitudeValid;

            attribute float scientificVisible;

            attribute vec3 stellarVelocity;

            attribute float motionStatus;

            uniform float uDeltaYears;

            uniform bool uIncludePartial;

            uniform bool uPhotometric;

            uniform float uExposure;

            uniform float uPixelRatio;

            uniform float uMagnitudeLimit;

            uniform float uProfile;

            varying vec3 vColor;

            varying float vOpacity;

            varying float vVisible;

            void main() {

                if (scientificVisible < 0.5) {

                    vVisible = 0.0;
                    vColor = vec3(0.0);
                    vOpacity = 0.0;

                    gl_PointSize = 1.0;
                    gl_Position = vec4(2.0, 2.0, 2.0, 1.0);

                    return;

                }

                vec3 simulatedPosition = position;

                bool motionActive =
                    motionStatus > 1.5 ||
                    (
                        uIncludePartial &&
                        motionStatus > 0.5
                    );

                if (motionActive) {

                    simulatedPosition +=
                        stellarVelocity * uDeltaYears;

                }

                vec4 viewPosition =
                    modelViewMatrix *
                    vec4(simulatedPosition, 1.0);

                float distancePc = max(
                    length(viewPosition.xyz),
                    0.001
                );

                vColor = stellarColor;
                vVisible = 1.0;

                if (!uPhotometric) {

                    gl_PointSize = 1.0 * uPixelRatio;
                    vOpacity = 0.35;

                } else if (magnitudeValid < 0.5) {

                    gl_PointSize = 1.0 * uPixelRatio;
                    vOpacity = 0.15;

                } else {

                    float apparentMagnitude =
                        absoluteMagnitude
                        + 5.0 * log(distancePc / 10.0)
                        / log(10.0);

                    float displayedMagnitude =
                        apparentMagnitude - uExposure;

                    float brightness = pow(
                        10.0,
                        clamp(
                            -0.12 *
                            (displayedMagnitude - 6.0),
                            -6.0,
                            6.0
                        )
                    );

                    float sizeGain =
                        uProfile < 0.5
                            ? 1.50
                            : (uProfile < 1.5 ? 1.62 : 1.92);

                    float maxSize =
                        uProfile < 0.5
                            ? 24.0
                            : (uProfile < 1.5 ? 27.0 : 32.0);

                    float opacityGain =
                        uProfile < 0.5
                            ? 0.65
                            : (uProfile < 1.5 ? 0.72 : 0.80);

                    float pointSize = clamp(
                        sizeGain * brightness,
                        1.0,
                        maxSize
                    );

                    gl_PointSize =
                        pointSize * uPixelRatio;

                    vOpacity = clamp(
                        brightness * opacityGain,
                        0.04,
                        1.0
                    );

                    if (
                        apparentMagnitude >
                        uMagnitudeLimit
                    ) {

                        vVisible = 0.0;

                    }

                }

                gl_Position =
                    projectionMatrix * viewPosition;

            }

        `,

        fragmentShader: `

            uniform bool uPhotometric;

            uniform bool uNightVision;

            uniform float uProfile;

            varying vec3 vColor;

            varying float vOpacity;

            varying float vVisible;

            void main() {

                if (vVisible < 0.5) {

                    discard;

                }

                vec3 nightColor = vec3(1.0, 0.34, 0.26) *
                    (
                        0.22 +
                        dot(
                            vColor,
                            vec3(0.2126, 0.7152, 0.0722)
                        )
                    );

                if (!uPhotometric) {

                    gl_FragColor = vec4(
                        uNightVision ? nightColor : vColor,
                        vOpacity
                    );

                } else {

                    float radius = length(
                        gl_PointCoord - vec2(0.5)
                    ) * 2.0;

                    if (radius > 1.0) {

                        discard;

                    }

                    // Repartition coeur / halo / diffusion par profil.
                    float coreExponent =
                        uProfile < 0.5
                            ? 9.0
                            : (uProfile < 1.5 ? 16.0 : 24.0);

                    float haloExponent =
                        uProfile < 0.5
                            ? 3.0
                            : (uProfile < 1.5 ? 4.4 : 3.1);

                    float haloWeight =
                        uProfile < 0.5
                            ? 0.18
                            : (uProfile < 1.5 ? 0.26 : 0.34);

                    float bloomWeight =
                        uProfile < 0.5
                            ? 0.0
                            : (uProfile < 1.5 ? 0.05 : 0.11);

                    float core = exp(
                        -radius * radius * coreExponent
                    );

                    float halo = exp(
                        -radius * radius * haloExponent
                    );

                    float bloom = exp(
                        -radius * radius * 1.1
                    );

                    float edge =
                        1.0 - smoothstep(
                            0.78,
                            1.0,
                            radius
                        );

                    float alpha =
                        (
                            core * (1.0 - haloWeight - bloomWeight) +
                            halo * haloWeight +
                            bloom * bloomWeight
                        )
                        * vOpacity
                        * edge;

                    gl_FragColor = vec4(
                        uNightVision ? nightColor : vColor,
                        alpha
                    );

                }

                #include <colorspace_fragment>

            }

        `,

        transparent: true,

        depthWrite: false,

        depthTest: true,

        blending: THREE.AdditiveBlending

    });

    return material;

}
