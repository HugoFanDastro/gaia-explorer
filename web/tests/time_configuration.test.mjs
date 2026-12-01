import test from "node:test";
import assert from "node:assert/strict";

async function freshModule(name) {
    return import(
        `../time_science.js?configuration=${name}`
    );
}

const alternateMetadata = {
    reference_epoch: 2020.0,
    max_simulation_years: 30000
};

test("Configuration : valeurs initiales DR3", async () => {
    const m = await freshModule("defaults");

    assert.equal(m.REFERENCE_EPOCH, 2016);
    assert.equal(m.MAX_SIMULATION_YEARS, 100000);
    assert.equal(m.referenceEpochLabel(), "J2016.0");
});

test("Configuration : parametres alternatifs", async () => {
    const m = await freshModule("alternate");

    m.configureTimeScience(alternateMetadata);

    assert.equal(m.REFERENCE_EPOCH, 2020);
    assert.equal(m.MAX_SIMULATION_YEARS, 30000);
    assert.equal(m.referenceEpochLabel(), "J2020.0");
});

test("Configuration : epoque fractionnaire", async () => {
    const m = await freshModule("fractional");

    m.configureTimeScience({
        reference_epoch: 2020.25,
        max_simulation_years: 30000
    });

    assert.equal(m.referenceEpochLabel(), "J2020.25");
});

test("Configuration : initialisation identique repetee", async () => {
    const m = await freshModule("same");

    m.configureTimeScience(alternateMetadata);
    m.configureTimeScience(alternateMetadata);

    assert.equal(m.REFERENCE_EPOCH, 2020);
});

test("Configuration : changement epoque interdit", async () => {
    const m = await freshModule("epoch-change");

    m.configureTimeScience(alternateMetadata);

    assert.throws(() => m.configureTimeScience({
        ...alternateMetadata,
        reference_epoch: 2021
    }));

    assert.equal(m.REFERENCE_EPOCH, 2020);
});

test("Configuration : changement horizon interdit", async () => {
    const m = await freshModule("horizon-change");

    m.configureTimeScience(alternateMetadata);

    assert.throws(() => m.configureTimeScience({
        ...alternateMetadata,
        max_simulation_years: 50000
    }));

    assert.equal(m.MAX_SIMULATION_YEARS, 30000);
});

for (const [index, epoch] of [
    undefined, null, NaN, Infinity, -Infinity,
    0, -2020, "2020"
].entries()) {

    test(`Configuration : epoque invalide ${index}`, async () => {
        const m = await freshModule(`bad-epoch-${index}`);

        assert.throws(() => m.configureTimeScience({
            ...alternateMetadata,
            reference_epoch: epoch
        }));

        assert.equal(m.REFERENCE_EPOCH, 2016);
        assert.equal(m.MAX_SIMULATION_YEARS, 100000);
    });
}

for (const [index, horizon] of [
    undefined, null, NaN, Infinity, -Infinity,
    0, -30000, 30000.5, "30000",
    Number.MAX_SAFE_INTEGER + 1
].entries()) {

    test(`Configuration : horizon invalide ${index}`, async () => {
        const m = await freshModule(`bad-horizon-${index}`);

        assert.throws(() => m.configureTimeScience({
            ...alternateMetadata,
            max_simulation_years: horizon
        }));

        assert.equal(m.REFERENCE_EPOCH, 2016);
        assert.equal(m.MAX_SIMULATION_YEARS, 100000);
    });
}

test("Configuration : bornes temporelles dynamiques", async () => {
    const m = await freshModule("bounds");

    m.configureTimeScience(alternateMetadata);

    assert.equal(m.validateEpoch(30000), 30000);
    assert.equal(m.validateEpoch(-30000), -30000);

    assert.throws(() => m.validateEpoch(30001));
    assert.throws(() => m.validateEpoch(-30001));
});

test("Configuration : saturation vers le futur", async () => {
    const m = await freshModule("future");

    m.configureTimeScience(alternateMetadata);

    assert.equal(
        m.advanceEpoch(29999, 1, 100, 1),
        30000
    );
});

test("Configuration : saturation vers le passe", async () => {
    const m = await freshModule("past");

    m.configureTimeScience(alternateMetadata);

    assert.equal(
        m.advanceEpoch(-29999, 1, 100, -1),
        -30000
    );
});

test("Configuration : propagation hors horizon refusee", async () => {
    const m = await freshModule("propagation");

    m.configureTimeScience(alternateMetadata);

    assert.throws(() => m.propagatePosition(
        {x: 1, y: 2, z: 3},
        {x: 0.001, y: 0, z: 0},
        m.MOTION_COMPLETE,
        30001
    ));
});

test("Configuration : reprise apres initialisation invalide", async () => {
    const m = await freshModule("recovery");

    assert.throws(() => m.configureTimeScience({
        reference_epoch: 2020,
        max_simulation_years: -1
    }));

    m.configureTimeScience(alternateMetadata);

    assert.equal(m.REFERENCE_EPOCH, 2020);
    assert.equal(m.MAX_SIMULATION_YEARS, 30000);
});