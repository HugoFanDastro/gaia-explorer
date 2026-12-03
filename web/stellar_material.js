
import * as THREE from "three";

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

            varying vec3 vColor;

            varying float vOpacity;

            varying float vVisible;

            void main() {
            
            if (scientificVisible < 0.5) {

    vVisible = 0.0;

    vColor = vec3(0.0);

    vOpacity = 0.0;

    gl_PointSize = 1.0;

    gl_Position = vec4(
        2.0, 2.0, 2.0, 1.0
    );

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

                    gl_PointSize =
                        1.0 * uPixelRatio;

                    vOpacity = 0.35;

                } else if (magnitudeValid < 0.5) {

                    gl_PointSize =
                        1.0 * uPixelRatio;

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

                    float pointSize = clamp(
                        1.5 * brightness,
                        1.0,
                        24.0
                    );

                    gl_PointSize =
                        pointSize * uPixelRatio;

                    vOpacity = clamp(
                        brightness * 0.65,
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

                    float core = exp(
                        -radius * radius * 9.0
                    );

                    float halo = exp(
                        -radius * radius * 3.0
                    );

                    float edge =
                        1.0 - smoothstep(
                            0.8,
                            1.0,
                            radius
                        );

                    float alpha =
                        (core * 0.82 + halo * 0.18)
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
