import { expect, it } from "vitest";
import { hitRate, targetCone } from "@/user/lib/targets";
import { TARGETS } from "@/user/test/indicatorData";

it("draws the cone from the analysis close to each target", () => {
  const cone = targetCone(TARGETS);
  expect(cone.buy).toEqual([
    { time: "2026-10-23", value: 101 },
    { time: "2026-10-27", value: 97 },
  ]);
  expect(cone.sell.at(-1)?.value).toBe(105);
});

it("counts realized closes inside the interval", () => {
  expect(hitRate(TARGETS)).toEqual({ hits: 0, known: 0 });
  const [first] = TARGETS.targets;
  const past = {
    ...TARGETS,
    targets: [
      { ...first!, within: true },
      { ...first!, within: false },
    ],
  };
  expect(hitRate(past)).toEqual({ hits: 1, known: 2 });
});
