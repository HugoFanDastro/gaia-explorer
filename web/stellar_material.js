import * as THREE from "three";

import { stellarProfileUniforms } from "./stellar_profiles.js";

/**
 * Rendu stellaire : un seul nuage de points, un seul shader, quatre variantes.
 *
 * Changer de variante ecrit des uniformes (voir `stellar_profiles.js`) : la
 * geometrie, les buffers, les positions, les couleurs BP-RP et les magnitudes
 * ne sont jamais reconstruits. Comparer les variantes ne peut donc ni deplacer
 * la camera, ni perdre la selection, ni recharger la page.
 *
 * Le profil radial est continu a l'ecran : un coeur gaussien, un halo dont la
 * forme change de variante (gaussien court pour la reference, loi de puissance
 * longue pour les trois autres), un voile large, et pour certaines variantes
 * des pointes de diffraction discretes, visibles seulement sur les sources les
 * plus lumineuses. La teinte du halo peut deriver vers l'ambre : c'est une
 * lumiere illustrative, pas la couleur scientifique, qui reste celle de BP-RP.
 *
 * Photometrie : voir l'en-tete de `stellar_profiles.js`. La magnitude
 * apparente ne sert qu'a dimensionner un point ; aucune magnitude Gaia n'est
 * reecrite et aucune source n'est retiree du catalogue.
 *
 * Les attributs restent ceux du catalogue : `stellarColor` (sRGB converti en
 * lineaire au chargement), `absoluteMagnitude`, `magnitudeValid`,
 * `scientificVisible`, `stellarVelocity`, `motionStatus`.
 */

export function createStellarMaterial(renderer) {

    const profile = stellarProfileUniforms(0);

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
                value: 22.0
            },

            uNightVision: {
                value: false
            },

            // Visibilite des etoiles faibles (DR4-07). Zero conserve le rendu
            // historique a l'identique : le plancher d'opacite et la taille
            // minimale ne sont releves que si l'utilisateur le demande.
            uFaintAlpha: {
                value: 0.0
            },

            uFaintSize: {
                value: 0.0
            },

            // Mode densite : 0 = couleur BP-RP, 1 = rampe de densite.
            uDensityMode: {
                value: 0.0
            },

            // Gain de champ (DR4-08) : 1 en rendu de reference. En rendu
            // d'exploration, il releve l'opacite quand la population servie
            // est petite (Standard, Strict), pour que la meme exposition donne
            // une lisibilite comparable. C'est une amplification esthetique
            // nommee, appliquee a l'opacite seule : ni la magnitude, ni la
            // position, ni la taille ne changent.
            uFieldGain: {
                value: 1.0
            },

            // Compression de saturation (DR4-09). A zero, rien ne change : le
            // rendu reste celui de DR4-08. Au-dela, la contribution d'un
            // sprite sature est reduite avant le melange additif, ce qui
            // limite l'empilement lumineux au coeur des regions denses. C'est
            // une transformation illustrative : elle ne cree ni ne retire
            // aucune etoile et ne modifie aucune magnitude.
            uSaturationGuard: {
                value: 0.0
            },

            // Rendu analytique des densites (DR4-09). A 1, la taille et
            // l'opacite d'un point sont fixes et sa couleur vient de la seule
            // rampe de densite : la luminosite stellaire n'entre plus dans la
            // couleur affichee.
            uDensityAnalytic: {
                value: 0.0
            },

            ...Object.fromEntries(
                Object.entries(profile).map(
                    ([name, value]) => [name, { value }]
                )
            )

        },

        vertexShader: `

            attribute vec3 stellarColor;

            attribute float absoluteMagnitude;

            attribute float magnitudeValid;

            attribute float scientificVisible;

            attribute vec3 stellarVelocity;

            attribute float motionStatus;

            attribute float densityClass;

            uniform float uDeltaYears;

            uniform bool uIncludePartial;

            uniform bool uPhotometric;

            uniform float uExposure;

            uniform float uPixelRatio;

            uniform float uMagnitudeLimit;

            uniform float uResponseSlope;

            uniform float uResponseRef;

            uniform float uResponseMin;

            uniform float uResponseMax;

            uniform float uSizeGain;

            uniform float uSizeGamma;

            uniform float uSizeMin;

            uniform float uSizeMax;

            uniform float uOpacityGain;

            uniform float uOpacityGamma;

            uniform float uAlphaMin;

            uniform float uAlphaMax;

            uniform float uFaintAlpha;

            uniform float uFaintSize;

            uniform float uFieldGain;

            uniform float uSaturationGuard;

            uniform float uDensityAnalytic;

            varying vec3 vColor;

            varying float vOpacity;

            varying float vVisible;

            varying float vDensity;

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
                vDensity = densityClass;

                if (!uPhotometric) {

                    gl_PointSize = 1.0 * uPixelRatio;
                    vOpacity = 0.35;

                } else if (magnitudeValid < 0.5) {

                    gl_PointSize = 1.0 * uPixelRatio;
                    vOpacity = 0.15;

                } else {

                    // Loi de Pogson, appliquee a la position simulee.
                    float apparentMagnitude =
                        absoluteMagnitude
                        + 5.0 * log(distancePc / 10.0)
                        / log(10.0);

                    float displayedMagnitude =
                        apparentMagnitude - uExposure;

                    // Reponse lumineuse compressee, propre a la variante :
                    // la pente fixe le contraste du champ, les bornes
                    // evitent toute divergence numerique.
                    float logBrightness = clamp(
                        uResponseSlope *
                        (uResponseRef - displayedMagnitude),
                        uResponseMin,
                        uResponseMax
                    );

                    float brightness = pow(10.0, logBrightness);

                    gl_PointSize = clamp(
                        uSizeGain * pow(brightness, uSizeGamma),
                        uSizeMin,
                        uSizeMax
                    ) * uPixelRatio;

                    vOpacity = clamp(
                        uOpacityGain *
                        pow(brightness, uOpacityGamma) *
                        uFieldGain,
                        uAlphaMin,
                        uAlphaMax
                    );

                    // Plancher de lisibilite : il ne releve que les points
                    // deja faibles (opacite sous 0,30) et laisse les etoiles
                    // brillantes a leur taille et a leur opacite. A zero, la
                    // branche ne fait rien : le rendu de reference est
                    // inchange.
                    if (uFaintAlpha > 0.0 || uFaintSize > 0.0) {

                        float faint = 1.0 - smoothstep(
                            0.0,
                            0.30,
                            vOpacity
                        );

                        vOpacity = max(
                            vOpacity,
                            uFaintAlpha * faint
                        );

                        // Le gain de taille est borne : le cout par image
                        // est proportionnel a la surface des sprites, et
                        // 2,4 px coutait 5,8 fois un point d'un pixel.
                        gl_PointSize = max(
                            gl_PointSize,
                            min(uFaintSize * faint, 1.6) * uPixelRatio
                        );

                    }

                    // Compression de saturation : seule la partie saturee de
                    // l'opacite est compressee. Une etoile faible garde son
                    // opacite, un coeur brillant en perd une part.
                    if (uSaturationGuard > 0.0) {

                        vOpacity = vOpacity /
                            (1.0 + uSaturationGuard * 3.0 * vOpacity);

                    }

                    // Rendu analytique : taille et opacite fixes, donc la
                    // couleur seule porte la densite.
                    if (uDensityAnalytic > 0.5) {

                        gl_PointSize = 3.0 * uPixelRatio;
                        vOpacity = 0.40;

                    }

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

            uniform float uCoreSharp;

            uniform float uHaloShape;

            uniform float uHaloSharp;

            uniform float uHaloFalloff;

            uniform float uHaloPower;

            uniform float uHaloWeight;

            uniform float uBloomWeight;

            uniform float uSpikeWeight;

            uniform float uSpikeGate;

            uniform float uEdgeSoft;

            uniform float uHaloWarmth;

            uniform float uDensityMode;

            uniform float uDensityAnalytic;

            varying vec3 vColor;

            varying float vOpacity;

            varying float vVisible;

            varying float vDensity;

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

                    vec2 centered = gl_PointCoord - vec2(0.5);

                    float radius = length(centered) * 2.0;

                    if (radius > 1.0) {

                        discard;

                    }

                    float core = exp(
                        -radius * radius * uCoreSharp
                    );

                    // Halo : gaussien court (reference) ou loi de puissance,
                    // dont la queue longue porte la lumiere diffuse.
                    float halo = uHaloShape < 0.5
                        ? exp(-radius * radius * uHaloSharp)
                        : pow(
                            1.0 + radius * radius * uHaloFalloff,
                            -uHaloPower
                        );

                    float bloom = exp(
                        -radius * radius * 1.1
                    );

                    float edge =
                        1.0 - smoothstep(
                            uEdgeSoft,
                            1.0,
                            radius
                        );

                    float coreWeight =
                        core * (1.0 - uHaloWeight - uBloomWeight);

                    float haloWeight =
                        halo * uHaloWeight +
                        bloom * uBloomWeight;

                    // Pointes de diffraction : deux bras fins, gates sur la
                    // luminosite affichee, donc visibles seulement sur les
                    // sources les plus brillantes. Cout nul si le poids est 0.
                    float spike = 0.0;

                    if (uSpikeWeight > 0.0) {

                        float gate = smoothstep(
                            uSpikeGate,
                            1.0,
                            vOpacity
                        );

                        if (gate > 0.0) {

                            float arms =
                                exp(-abs(centered.y) * 22.0) +
                                exp(-abs(centered.x) * 22.0);

                            spike =
                                arms *
                                exp(-radius * 2.2) *
                                gate *
                                uSpikeWeight;

                        }

                    }

                    float total = coreWeight + haloWeight + spike;

                    // Teinte du halo : la lumiere diffuse peut deriver vers
                    // l'ambre sans toucher a la couleur BP-RP du coeur.
                    vec3 haloColor = mix(
                        vColor,
                        vec3(1.0, 0.90, 0.76),
                        uHaloWarmth
                    );

                    vec3 mixed = total > 0.00001
                        ? (
                            vColor * coreWeight +
                            haloColor * (haloWeight + spike)
                        ) / total
                        : vColor;

                    float alpha = clamp(
                        total * vOpacity * edge,
                        0.0,
                        1.0
                    );

                    // Mode densite : la couleur scientifique BP-RP est
                    // remplacee par une rampe de densite, sans toucher a la
                    // position ni a la taille des points.
                    if (uDensityMode > 0.5) {

                        float level = clamp(vDensity, 0.0, 1.0);

                        vec3 low = vec3(0.16, 0.22, 0.42);
                        vec3 mid = vec3(0.43, 0.83, 0.91);
                        vec3 high = vec3(0.95, 0.70, 0.37);
                        vec3 peak = vec3(1.0, 0.95, 0.86);

                        vec3 ramp = mix(
                            low,
                            mid,
                            smoothstep(0.0, 0.5, level)
                        );

                        ramp = mix(
                            ramp,
                            high,
                            smoothstep(0.5, 0.85, level)
                        );

                        ramp = mix(
                            ramp,
                            peak,
                            smoothstep(0.85, 1.0, level)
                        );

                        // Analytique : la rampe remplace la couleur
                        // stellaire, elle ne la teinte pas. Le melange
                        // additif est alors desactive cote JavaScript, donc
                        // deux points superposes ne s'additionnent plus.
                        mixed = uDensityAnalytic > 0.5
                            ? ramp
                            : mix(mixed, ramp, 0.85);

                    }

                    gl_FragColor = vec4(
                        uNightVision ? nightColor : mixed,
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
