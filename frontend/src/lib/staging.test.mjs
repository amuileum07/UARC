import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { addComponent, componentRemovalIssue } from "./edit.ts";
import { partDefinition } from "./parts.ts";
import { flightStages } from "./replay.ts";
import { stabilityIssue } from "./stability.ts";
import {
  addUpperStage,
  chargeEstimate,
  defaultEjectionCharge,
  defaultStageTether,
  detachedStageCount,
  disableMultiStage,
  enableMultiStage,
  removeStageById,
  sampleMultistageAt,
} from "./staging.ts";

const example = JSON.parse(
  readFileSync(
    new URL("../../../examples/design.json", import.meta.url),
    "utf8",
  ),
);

test("enableMultiStage splits components into valid stages and disableMultiStage restores", () => {
  const twoStage = enableMultiStage(example, {
    stage1Id: "stage_1",
    stage2Id: "stage_2",
    stage1Name: "1단",
    stage2Name: "2단",
    boosterTubeId: "booster_tube",
    boosterTubeName: "부스터",
    materialId: "mat_1",
    materialName: "재질",
  });
  assert.equal(twoStage.stages.length, 2);
  assert.ok(twoStage.components.every((c) => c.stage_id));
  for (const stage of twoStage.stages) {
    assert.ok(
      twoStage.components.some(
        (c) => c.stage_id === stage.id && partDefinition(c).airframe,
      ),
    );
  }
  // The fins keep half of the tube that carries them; the outline does not change.
  const tubes = twoStage.components.filter(
    (c) => c.component_type === "body_tube",
  );
  const [whole] = example.components.filter(
    (c) => c.component_type === "body_tube",
  );
  assert.deepEqual(
    tubes.map((c) => c.stage_id),
    ["stage_1", "stage_2"],
  );
  assert.equal(tubes[0].position, whole.position);
  assert.ok(
    Math.abs(tubes[0].position + tubes[0].length - tubes[1].position) < 1e-9,
  );
  assert.ok(Math.abs(tubes[0].length + tubes[1].length - whole.length) < 1e-9);
  const tether = defaultStageTether(twoStage, "stage_1", "stage_2");
  assert.ok(
    tether.length_m >=
      Math.abs(tether.upper_attachment_m - tether.lower_attachment_m),
  );

  const withAdded = addComponent(
    twoStage,
    "mass",
    { id: "extra_mass", name: "탑재물", material: "m_extra", radius: 0.02 },
    "사용자 재질",
  );
  assert.equal(
    withAdded.components.find((c) => c.id === "extra_mass")?.stage_id,
    "stage_2",
  );

  // Sole airframe part of a stage cannot be deleted until another airframe part exists.
  const stage2Airframes = twoStage.components.filter(
    (c) => c.stage_id === "stage_2" && partDefinition(c).airframe,
  );
  if (stage2Airframes.length === 1) {
    assert.notEqual(componentRemovalIssue(twoStage, stage2Airframes[0].id), "");
  }

  const threeStage = addUpperStage(twoStage, {
    stageId: "stage_3",
    stageName: "3단",
    tubeId: "tube_3",
    tubeName: "3단 동체",
    materialId: "mat_3",
    materialName: "재질",
  });
  assert.equal(threeStage.stages.length, 3);
  assert.ok(threeStage.stages[0].separation);
  assert.ok(threeStage.stages[1].separation);
  assert.equal(threeStage.stages[2].separation, undefined);

  const backToTwo = removeStageById(threeStage, "stage_2");
  assert.equal(backToTwo.stages.length, 2);

  const single = disableMultiStage(backToTwo);
  assert.equal(single.stages.length, 0);
  assert.ok(single.components.every((c) => !("stage_id" in c)));
});

test("a separated stage and every stage below it leave the uppermost stage", () => {
  // The uppermost stage repeats the time it was released, which must not count twice.
  const stages = [3, 5, 5].map((separation_time_s) => ({ separation_time_s }));
  assert.deepEqual(
    [0, 2.9, 3, 4.9, 5, 9].map((time) => detachedStageCount(stages, time)),
    [0, 0, 1, 1, 2, 2],
  );
  stages[0].separation_time_s = null;
  assert.equal(detachedStageCount(stages, 4), 0);
  assert.equal(detachedStageCount(stages, 6), 2);
  assert.equal(detachedStageCount(undefined, 6), 0);
});

test("sampleMultistageAt, flightStages, and stabilityIssue handle tether & stage events", () => {
  const multistage = {
    stages: [
      {
        stage_id: "stage_1",
        name: "1단",
        order: 1,
        columns: [
          "time_s",
          "x_m",
          "y_m",
          "z_asl_m",
          "vx_m_s",
          "vy_m_s",
          "vz_m_s",
        ],
        data: [
          [0, 0, 0, 100, 0, 0, 0],
          [2, 10, 0, 200, 5, 0, 40],
        ],
      },
    ],
    tethers: [
      {
        lower_stage_id: "stage_1",
        upper_stage_id: "stage_2",
        name: "1단 ↔ 2단",
        length_m: 4,
        columns: [
          "time_s",
          "tension_n",
          "distance_m",
          "elongation_m",
          "extension_rate_m_s",
        ],
        data: [
          [1, 0, 2, 0, 3],
          [2, 500, 4.1, 0.1, 0],
        ],
      },
    ],
  };
  const sampled = sampleMultistageAt(multistage, 1.5);
  assert.equal(sampled.tethers[0].tension_n, 250);
  assert.equal(sampled.tethers[0].taut, true);
  assert.equal(sampled.stages[0].z_asl_m, 175);

  const stagesTimeline = flightStages(example, {
    name: "Flight",
    initial_mass_kg: 3,
    final_mass_kg: 2,
    initial_center_of_mass_m: 0.4,
    final_center_of_mass_m: 0.6,
    termination_reason: "impact",
    apogee_reached: true,
    landed: true,
    start_time_s: 0,
    end_time_s: 20,
    duration_s: 20,
    apogee_asl_m: 600,
    apogee_agl_m: 500,
    apogee_time_s: 8,
    max_altitude_asl_m: 600,
    max_altitude_agl_m: 500,
    max_speed_m_s: 120,
    max_speed_time_s: 3.5,
    impact_x_m: 40,
    impact_y_m: 10,
    impact_speed_m_s: 6,
    parachute_events: [],
    stages: [
      {
        stage_id: "s1",
        name: "1단",
        order: 1,
        initial_mass_kg: 1.5,
        final_mass_kg: 1.2,
        separated: true,
        separation_time_s: 1.5,
        ignition_time_s: 0,
        burn_end_time_s: 1.2,
        max_speed_m_s: 80,
        max_speed_time_s: 1.2,
        landed: true,
        end_time_s: 12,
      },
      {
        stage_id: "s2",
        name: "2단",
        order: 2,
        initial_mass_kg: 3.0,
        final_mass_kg: 1.1,
        separated: true,
        separation_time_s: 1.5,
        ignition_time_s: 2.0,
        burn_end_time_s: 3.5,
        max_speed_m_s: 120,
        max_speed_time_s: 3.5,
        landed: true,
        end_time_s: 20,
      },
    ],
    tethers: [
      {
        lower_stage_id: "s1",
        upper_stage_id: "s2",
        name: "1단 ↔ 2단",
        length_m: 4,
        stiffness_n_m: 5000,
        damping_ratio: 0.15,
        first_taut_time_s: 2.4,
        max_tension_n: 820,
        max_tension_time_s: 2.48,
        ruptured: true,
        rupture_time_s: 2.48,
      },
    ],
  });
  assert.equal(stagesTimeline.phaseAt(0.5), "power");
  assert.equal(stagesTimeline.phaseAt(1.6), "coast");
  assert.equal(stagesTimeline.phaseAt(2.5), "power");
  assert.ok(stagesTimeline.events.some((e) => e.kind === "separation"));
  assert.ok(stagesTimeline.events.some((e) => e.kind === "tetherTaut"));
  assert.ok(stagesTimeline.events.some((e) => e.kind === "tetherRupture"));

  const upperUnstable = stabilityIssue({
    stability_error: "",
    stability: {
      mach: 0.3,
      reference_diameter_m: 0.05,
      includes_motor: true,
      center_of_pressure_m: 0.2,
      lift_slope_per_rad: 10,
      ignition: { center_of_mass_m: 0.35, margin_calibers: 3 },
      burnout: { center_of_mass_m: 0.36, margin_calibers: 3.2 },
      minimum_margin_calibers: 3,
      status: "stable",
      stages: [
        {
          stage_id: "s1",
          name: "1단",
          order: 1,
          reference_diameter_m: 0.05,
          includes_motor: true,
          center_of_pressure_m: 0.2,
          lift_slope_per_rad: 10,
          ignition: { center_of_mass_m: 0.35, margin_calibers: 3 },
          burnout: { center_of_mass_m: 0.36, margin_calibers: 3.2 },
          minimum_margin_calibers: 3,
          status: "stable",
        },
        {
          stage_id: "s2",
          name: "2단",
          order: 2,
          reference_diameter_m: 0.05,
          includes_motor: true,
          center_of_pressure_m: 0.85,
          lift_slope_per_rad: 4,
          ignition: { center_of_mass_m: 0.75, margin_calibers: -2 },
          burnout: { center_of_mass_m: 0.78, margin_calibers: -1.4 },
          minimum_margin_calibers: -2,
          status: "unstable",
        },
      ],
    },
  });
  assert.match(upperUnstable, /2단/);
});

test("ejection charge defaults fit the joint and estimate its margin", () => {
  const design = {
    components: [
      {
        component_type: "body_tube",
        stage_id: "s1",
        outer_radius: 0.026,
        thickness: 0.001,
      },
      {
        component_type: "body_tube",
        stage_id: "s2",
        outer_radius: 0.05,
        thickness: 0.001,
      },
    ],
  };
  const charge = defaultEjectionCharge(design, "s1");
  assert.equal(charge.bay_diameter_m, 0.05);
  const { pressure_pa, force_n, held_n, margin } = chargeEstimate(charge);
  // p V = m R T for the closed bay.
  const area = (Math.PI * 0.05 ** 2) / 4;
  assert.ok(Math.abs(pressure_pa * area * 0.1 - 0.0005 * 219000) < 1e-9);
  assert.ok(Math.abs(force_n - 1095) < 1e-6);
  assert.equal(held_n, 320);
  assert.ok(Math.abs(margin - 1095 / 320) < 1e-9);
  const loose = { ...charge, shear_pins: 0, friction_n: 0 };
  assert.equal(chargeEstimate(loose).margin, null);
});
