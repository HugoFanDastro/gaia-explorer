
import { buildHRHistogram } from "./hr_science.js";

export function setupHRDiagram(
    geometry,
    scientificData,
    filters
) {

    const panel = document.getElementById("hr-panel");

    const canvas = document.getElementById("hr-canvas");

    const context = canvas.getContext("2d");

    const stats = document.getElementById("hr-stats");

    const hover = document.getElementById("hr-hover");

    const magnitudes =
        geometry.attributes.absoluteMagnitude.array;

    const magnitudeValid =
        geometry.attributes.magnitudeValid.array;

    const initialBounds = {

        colorMin: -1,

        colorMax: 6,

        magMin: -10,

        magMax: 25

    };

    let bounds = { ...initialBounds };

    const margins = {

        left: 60,

        right: 20,

        top: 20,

        bottom: 50

    };

    const densityCanvas =
        document.createElement("canvas");

    const densityContext =
        densityCanvas.getContext("2d");

    let histogram = null;

    let drag = null;

    let selectedIndex = null;

    let scheduled = false;

    function plotArea() {

        return {

            x: margins.left,

            y: margins.top,

            width: canvas.width -
                margins.left -
                margins.right,

            height: canvas.height -
                margins.top -
                margins.bottom

        };

    }

    function toPixel(color, magnitude) {

        const area = plotArea();

        return {

            x: area.x +
                (color - bounds.colorMin) /
                (bounds.colorMax - bounds.colorMin) *
                area.width,

            y: area.y +
                (magnitude - bounds.magMin) /
                (bounds.magMax - bounds.magMin) *
                area.height

        };

    }

    function toScience(x, y) {

        const area = plotArea();

        return {

            color: bounds.colorMin +
                (x - area.x) /
                area.width *
                (bounds.colorMax - bounds.colorMin),

            magnitude: bounds.magMin +
                (y - area.y) /
                area.height *
                (bounds.magMax - bounds.magMin)

        };

    }

    function pointerPosition(event) {

        const rect = canvas.getBoundingClientRect();

        return {

            x: (event.clientX - rect.left) *
                canvas.width / rect.width,

            y: (event.clientY - rect.top) *
                canvas.height / rect.height

        };

    }

    function insidePlot(point) {

        const area = plotArea();

        return (
            point.x >= area.x &&
            point.x <= area.x + area.width &&
            point.y >= area.y &&
            point.y <= area.y + area.height
        );

    }

    function clampPoint(point) {

        const area = plotArea();

        return {

            x: Math.max(
                area.x,
                Math.min(area.x + area.width, point.x)
            ),

            y: Math.max(
                area.y,
                Math.min(area.y + area.height, point.y)
            )

        };

    }

    function densityColor(value) {

        const stops = [

            [0, 0, 0],

            [40, 35, 100],

            [50, 105, 190],

            [65, 200, 190],

            [255, 215, 90],

            [255, 255, 245]

        ];

        const position = Math.max(
            0,
            Math.min(1, value)
        ) * (stops.length - 1);

        const index = Math.min(
            stops.length - 2,
            Math.floor(position)
        );

        const fraction = position - index;

        return stops[index].map((channel, i) =>

            Math.round(
                channel +
                fraction *
                (stops[index + 1][i] - channel)
            )

        );

    }

    function rebuildHistogram() {

        const area = plotArea();

        const width = Math.max(
            1,
            Math.floor(area.width)
        );

        const height = Math.max(
            1,
            Math.floor(area.height)
        );

        histogram = buildHRHistogram(

            scientificData,

            magnitudes,

            magnitudeValid,

            index => filters.isBaseVisible(index),

            bounds,

            width,

            height

        );

        densityCanvas.width = width;

        densityCanvas.height = height;

        const image = densityContext.createImageData(
            width,
            height
        );

        const scale = Math.log1p(
            histogram.maxDensity
        );

        for (
            let i = 0;
            i < histogram.bins.length;
            i++
        ) {

            const count = histogram.bins[i];

            if (count === 0) {

                continue;

            }

            const value =
                Math.log1p(count) / scale;

            const rgb = densityColor(value);

            image.data[i * 4] = rgb[0];

            image.data[i * 4 + 1] = rgb[1];

            image.data[i * 4 + 2] = rgb[2];

            image.data[i * 4 + 3] = 255;

        }

        densityContext.putImageData(image, 0, 0);

        // Un libelle et une valeur par ligne : les nombres ne se collent plus
        // aux mots et la ligne se replie proprement.
        stats.replaceChildren();

        const rows = [

            ["Représentables dans le cadre", histogram.plotted],

            ["Mesures manquantes", histogram.missing],

            ["Hors cadre", histogram.outside],

            ["Retenues en 3D", filters.getRetainedCount()]

        ];

        for (const [label, value] of rows) {

            const labelNode = document.createElement("span");
            labelNode.className = "stat-label";
            labelNode.textContent = label;

            const valueNode = document.createElement("span");
            valueNode.className = "stat-value";
            valueNode.textContent = Number(value).toLocaleString("fr-FR");

            stats.append(labelNode, valueNode);

        }

    }

    function drawAxes() {

        const area = plotArea();

        context.font = "12px Arial";

        context.lineWidth = 1;

        for (let i = 0; i <= 7; i++) {

            const x =
                area.x + i / 7 * area.width;

            const value =
                bounds.colorMin +
                i / 7 *
                (bounds.colorMax - bounds.colorMin);

            context.strokeStyle =
                "rgba(255,255,255,0.12)";

            context.beginPath();

            context.moveTo(x, area.y);

            context.lineTo(x, area.y + area.height);

            context.stroke();

            context.fillStyle = "#b9c9e2";

            context.textAlign = "center";

            context.fillText(
                value.toFixed(1),
                x,
                area.y + area.height + 18
            );

        }

        for (let i = 0; i <= 7; i++) {

            const y =
                area.y + i / 7 * area.height;

            const value =
                bounds.magMin +
                i / 7 *
                (bounds.magMax - bounds.magMin);

            context.strokeStyle =
                "rgba(255,255,255,0.12)";

            context.beginPath();

            context.moveTo(area.x, y);

            context.lineTo(area.x + area.width, y);

            context.stroke();

            context.fillStyle = "#b9c9e2";

            context.textAlign = "right";

            context.fillText(
                value.toFixed(1),
                area.x - 8,
                y + 4
            );

        }

        context.strokeStyle = "#64748b";

        context.strokeRect(
            area.x,
            area.y,
            area.width,
            area.height
        );

        context.fillStyle = "#e4eaff";

        context.textAlign = "center";

        context.fillText(
            "Indice de couleur BP - RP (mag)",
            area.x + area.width / 2,
            canvas.height - 8
        );

        context.save();

        context.translate(
            15,
            area.y + area.height / 2
        );

        context.rotate(-Math.PI / 2);

        context.fillText(
            "Magnitude absolue G",
            0,
            0
        );

        context.restore();

    }

    function drawRegion(region) {

        if (region === null) {

            return;

        }

        const a = toPixel(
            region.colorMin,
            region.magMin
        );

        const b = toPixel(
            region.colorMax,
            region.magMax
        );

        context.fillStyle =
            "rgba(100,160,255,0.13)";

        context.strokeStyle = "#80b5ff";

        context.lineWidth = 2;

        context.fillRect(
            a.x,
            a.y,
            b.x - a.x,
            b.y - a.y
        );

        context.strokeRect(
            a.x,
            a.y,
            b.x - a.x,
            b.y - a.y
        );

    }

    function drawMarker(
        color,
        magnitude,
        label,
        stroke
    ) {

        const point = toPixel(color, magnitude);

        if (!insidePlot(point)) {

            return;

        }

        context.strokeStyle = stroke;

        context.lineWidth = 2;

        context.beginPath();

        context.arc(
            point.x,
            point.y,
            6,
            0,
            Math.PI * 2
        );

        context.stroke();

        context.fillStyle = stroke;

        context.font = "12px Arial";

        context.textAlign = "left";

        context.fillText(
            label,
            point.x + 10,
            point.y - 7
        );

    }

    function draw() {

        const area = plotArea();

        context.fillStyle = "#080d18";

        context.fillRect(
            0,
            0,
            canvas.width,
            canvas.height
        );

        context.drawImage(
            densityCanvas,
            area.x,
            area.y,
            area.width,
            area.height
        );

        drawAxes();

        context.save();

        context.beginPath();

        context.rect(
            area.x,
            area.y,
            area.width,
            area.height
        );

        context.clip();

        drawRegion(filters.getHRRegion());

        if (drag && drag.type === "select") {

            context.strokeStyle = "#ffffff";

            context.setLineDash([5, 4]);

            context.strokeRect(

                drag.start.x,

                drag.start.y,

                drag.current.x - drag.start.x,

                drag.current.y - drag.start.y

            );

            context.setLineDash([]);

        }

        // Repere solaire approximatif.

        drawMarker(
            0.82,
            4.67,
            "Soleil (approx.)",
            "#ffda65"
        );

        if (
    selectedIndex !== null &&
    filters.isBaseVisible(selectedIndex) &&
    magnitudeValid[selectedIndex] > 0.5
) {

            const color =
                scientificData[selectedIndex * 5 + 1];

            const magnitude =
                magnitudes[selectedIndex];

            if (
                Number.isFinite(color) &&
                Number.isFinite(magnitude)
            ) {

                drawMarker(
                    color,
                    magnitude,
                    "Source selectionnee",
                    "#ffffff"
                );

            }

        }

        context.restore();

    }

    function refresh() {

        if (panel.hidden) {

            return;

        }

        rebuildHistogram();

        draw();

    }

    function scheduleRefresh() {

        if (scheduled || panel.hidden) {

            return;

        }

        scheduled = true;

        requestAnimationFrame(() => {

            scheduled = false;

            refresh();

        });

    }

    canvas.addEventListener("pointerdown", event => {

        const point = pointerPosition(event);

        if (!insidePlot(point)) {

            return;

        }

        if (
            event.button !== 0 &&
            event.button !== 2
        ) {

            return;

        }

        event.preventDefault();

        drag = {

            type: event.button === 2 ||
                event.shiftKey
                    ? "pan"
                    : "select",

            pointerId: event.pointerId,

            start: point,

            current: point,

            initialBounds: { ...bounds }

        };

        canvas.setPointerCapture(event.pointerId);

    });

    canvas.addEventListener("pointermove", event => {

        const point = pointerPosition(event);

        if (insidePlot(point)) {

            const values = toScience(
                point.x,
                point.y
            );

            hover.textContent =

                "BP-RP : " +
                values.color.toFixed(3) +

                " | M_G : " +
                values.magnitude.toFixed(3);

        }

        if (
            !drag ||
            drag.pointerId !== event.pointerId
        ) {

            return;

        }

        drag.current = clampPoint(point);

        if (drag.type === "select") {

            draw();

            return;

        }

        const area = plotArea();

        const initial = drag.initialBounds;

        const dx =
            (point.x - drag.start.x) /
            area.width *
            (initial.colorMax - initial.colorMin);

        const dy =
            (point.y - drag.start.y) /
            area.height *
            (initial.magMax - initial.magMin);

        bounds = {

            colorMin: initial.colorMin - dx,

            colorMax: initial.colorMax - dx,

            magMin: initial.magMin - dy,

            magMax: initial.magMax - dy

        };

        scheduleRefresh();

    });

    canvas.addEventListener("pointerup", event => {

        if (
            !drag ||
            drag.pointerId !== event.pointerId
        ) {

            return;

        }

        const previous = drag;

        drag = null;

        if (
            canvas.hasPointerCapture(event.pointerId)
        ) {

            canvas.releasePointerCapture(
                event.pointerId
            );

        }

        if (previous.type === "select") {

            const end = clampPoint(
                pointerPosition(event)
            );

            if (
                Math.abs(end.x - previous.start.x) >= 5 &&
                Math.abs(end.y - previous.start.y) >= 5
            ) {

                const a = toScience(
                    previous.start.x,
                    previous.start.y
                );

                const b = toScience(
                    end.x,
                    end.y
                );

                filters.setHRRegion({

                    colorMin: Math.min(
                        a.color,
                        b.color
                    ),

                    colorMax: Math.max(
                        a.color,
                        b.color
                    ),

                    magMin: Math.min(
                        a.magnitude,
                        b.magnitude
                    ),

                    magMax: Math.max(
                        a.magnitude,
                        b.magnitude
                    )

                });

            }

        }

        scheduleRefresh();

    });

    function cancelDrag() {

        drag = null;

        scheduleRefresh();

    }

    canvas.addEventListener(
        "pointercancel",
        cancelDrag
    );

    canvas.addEventListener(
        "lostpointercapture",
        cancelDrag
    );

    canvas.addEventListener("contextmenu", event => {

        event.preventDefault();

    });

    canvas.addEventListener("wheel", event => {

        const point = pointerPosition(event);

        if (!insidePlot(point)) {

            return;

        }

        event.preventDefault();

        const center = toScience(
            point.x,
            point.y
        );

        const factor = Math.exp(
            Math.max(
                -1,
                Math.min(1, event.deltaY * 0.001)
            )
        );

        const colorSpan =
            (bounds.colorMax - bounds.colorMin) *
            factor;

        const magSpan =
            (bounds.magMax - bounds.magMin) *
            factor;

        if (
            colorSpan < 0.05 ||
            colorSpan > 50 ||
            magSpan < 0.1 ||
            magSpan > 150
        ) {

            return;

        }

        bounds = {

            colorMin: center.color +
                (bounds.colorMin - center.color) *
                factor,

            colorMax: center.color +
                (bounds.colorMax - center.color) *
                factor,

            magMin: center.magnitude +
                (bounds.magMin - center.magnitude) *
                factor,

            magMax: center.magnitude +
                (bounds.magMax - center.magnitude) *
                factor

        };

        scheduleRefresh();

    }, { passive: false });

    function setVisible(visible) {

        const shown = Boolean(visible);

        panel.hidden = !shown;

        if (shown) {
            refresh();
        }

        return shown;

    }

    document.getElementById("hr-reset-view")
        .addEventListener("click", () => {

            bounds = { ...initialBounds };

            refresh();

        });

    document.getElementById("hr-clear-selection")
        .addEventListener("click", () => {

            filters.setHRRegion(null);

        });

    filters.subscribe(scheduleRefresh);

    return {

        refresh,

        setVisible,

        setSelectedSource(index) {

            selectedIndex = index;

            if (!panel.hidden) {

                draw();

            }

        }

    };

}
