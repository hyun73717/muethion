import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { G, Sim } from "./sim";

const wasm = readFileSync(fileURLToPath(new URL("../public/sim.wasm", import.meta.url)));

describe("시뮬레이션층 wasm", () => {
  it("대포 궤적이 계산 검증층의 R, H와 맞는다", async () => {
    const sim = await Sim.fromBytes(wasm);
    const f = sim.projectile(100, (30 * Math.PI) / 180);
    const n = f.length / 3;
    expect(f[(n - 1) * 3 + 1]).toBeCloseTo(883.1, 0); // R = v0² sin2θ / g
    let h = 0;
    for (let i = 0; i < n; i++) h = Math.max(h, f[i * 3 + 2]);
    expect(Math.abs(h - 127.47)).toBeLessThan(0.2);
  });

  it("아이언맨 상승이 종단 속력에 다가간다", async () => {
    const sim = await Sim.fromBytes(wasm);
    const m = 180;
    const F = m * (G + 10);
    const f = sim.ascent(m, F, 1.2, 1.0, 0.7, 40);
    const vEnd = f[f.length - 2];
    const vTerm = Math.sqrt((F - m * G) / (0.5 * 1.2 * 0.7));
    expect(Math.abs(vEnd - vTerm) / vTerm).toBeLessThan(0.02);
  });

  it("파편은 같은 seed면 같고 구덩이 안에서 출발한다", async () => {
    const sim = await Sim.fromBytes(wasm);
    const a = sim.craterDebris(250, 50, 500, 100, 3);
    const b = sim.craterDebris(250, 50, 500, 100, 3);
    expect(Array.from(a)).toEqual(Array.from(b));
    for (let i = 0; i < 100; i++) expect(Math.hypot(a[i * 8], a[i * 8 + 2])).toBeLessThanOrEqual(250 + 1e-9);
  });
});
