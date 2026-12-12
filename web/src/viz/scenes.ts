// 렌더링층: 시뮬레이션 프레임을 Three.js 장면으로 옮긴다.
// 원칙: 화면은 계산층·시뮬레이션층이 낸 숫자만 따른다. 꾸미기용 물리는 넣지 않는다.

import * as THREE from "three";
import { G, Sim } from "../sim";
import type { VisualKind } from "../types";

export interface Playable {
  /** 재생 길이(시뮬레이션 시간, 초) */
  duration: number;
  /** 시뮬레이션 시각 t에 맞춰 물체를 옮기고, 화면에 띄울 읽기값을 돌려준다 */
  update(t: number): string[];
  /** 카메라가 바라볼 중심과 거리 */
  fit: { target: THREE.Vector3; distance: number };
  /** 장면에 넣은 물체 */
  root: THREE.Object3D;
}

export type Inputs = Record<string, number | undefined>;

const fmt = (x: number, unit: string) => {
  const a = Math.abs(x);
  const s = a !== 0 && (a >= 1e5 || a < 1e-2) ? x.toExponential(2) : x.toFixed(a >= 100 ? 0 : 1);
  return `${s} ${unit}`;
};

function mat(color: number, opts: Partial<THREE.MeshStandardMaterialParameters> = {}) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.8, ...opts });
}

function line(points: THREE.Vector3[], color: number, opacity = 1) {
  const g = new THREE.BufferGeometry().setFromPoints(points);
  return new THREE.Line(g, new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity }));
}

function ground(size: number, color = 0xdfe6d8) {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(size, size), mat(color));
  m.rotation.x = -Math.PI / 2;
  m.receiveShadow = true;
  return m;
}

export function missing(kind: VisualKind, v: Inputs): string[] {
  const need: Record<VisualKind, string[]> = {
    projectile: ["v0", "theta"],
    ascent: ["mass", "thrust", "rho", "cd", "area"],
    crater: ["radius", "depth", "throw"],
    heat: ["mass", "ships", "energy"],
  };
  return need[kind].filter((k) => v[k] === undefined || !Number.isFinite(v[k]!));
}

// ---- 대포 ---------------------------------------------------------------

function projectile(sim: Sim, v: Inputs): Playable {
  const v0 = v.v0!;
  const theta = v.theta!;
  const f = sim.projectile(v0, theta);
  const n = f.length / 3;
  const range = f[(n - 1) * 3 + 1];
  let hMax = 0;
  for (let i = 0; i < n; i++) hMax = Math.max(hMax, f[i * 3 + 2]);
  const target = v.target;
  const span = Math.max(range, target ?? 0, 10);
  const s = span / 100; // 물체 크기 기준

  const root = new THREE.Group();
  root.add(ground(span * 4));
  const pts = Array.from({ length: n }, (_, i) => new THREE.Vector3(f[i * 3 + 1], f[i * 3 + 2], 0));
  root.add(line(pts, 0x8a94a6, 0.6));
  const cannon = new THREE.Mesh(new THREE.CylinderGeometry(s * 0.5, s * 0.7, s * 4), mat(0x333a44));
  cannon.position.set(0, s, 0);
  cannon.rotation.z = theta - Math.PI / 2;
  root.add(cannon);
  const ball = new THREE.Mesh(new THREE.SphereGeometry(s * 0.9, 16, 12), mat(0x222222));
  root.add(ball);
  if (target !== undefined) {
    const flag = new THREE.Mesh(new THREE.CylinderGeometry(s * 1.5, s * 1.5, s * 0.4, 24), mat(0xd9534f));
    flag.position.set(target, s * 0.2, 0);
    root.add(flag);
  }
  // 최고점 표시
  const iTop = pts.reduce((best, p, i) => (p.y > pts[best].y ? i : best), 0);
  root.add(line([new THREE.Vector3(pts[iTop].x, 0, 0), pts[iTop].clone()], 0xf0ad4e, 0.8));

  const duration = f[(n - 1) * 3];
  return {
    duration,
    root,
    fit: { target: new THREE.Vector3(span / 2, hMax / 2, 0), distance: span * 0.9 + hMax },
    update(t) {
      let i = 0;
      while (i < n - 1 && f[(i + 1) * 3] <= t) i++;
      const j = Math.min(i + 1, n - 1);
      const t0 = f[i * 3];
      const t1 = f[j * 3];
      const k = t1 > t0 ? Math.min(1, (t - t0) / (t1 - t0)) : 0;
      const x = f[i * 3 + 1] + k * (f[j * 3 + 1] - f[i * 3 + 1]);
      const y = f[i * 3 + 2] + k * (f[j * 3 + 2] - f[i * 3 + 2]);
      ball.position.set(x, y + s * 0.9, 0);
      const out = [`t = ${fmt(t, "s")}`, `x = ${fmt(x, "m")}`, `y = ${fmt(y, "m")}`];
      if (target !== undefined && t >= duration) {
        const miss = range - target;
        out.push(Math.abs(miss) < Math.max(5, target * 0.01) ? "명중!" : `목표보다 ${fmt(Math.abs(miss), "m")} ${miss > 0 ? "멀리" : "짧게"}`);
      }
      return out;
    },
  };
}

// ---- 아이언맨 -------------------------------------------------------------

function ascent(sim: Sim, v: Inputs): Playable {
  const duration = 20;
  const f = sim.ascent(v.mass!, v.thrust!, v.rho!, v.cd!, v.area!, duration, 2001);
  const n = f.length / 4;
  const yEnd = f[(n - 1) * 4 + 1];
  const top = Math.max(yEnd, 50);
  const root = new THREE.Group();
  root.add(ground(top * 2));
  // 높이 눈금 (자릿수에 맞춰)
  const stepPow = Math.pow(10, Math.floor(Math.log10(top / 2)));
  for (let y = 0; y <= top * 1.05; y += stepPow) {
    const tick = line([new THREE.Vector3(-top * 0.06, y, 0), new THREE.Vector3(top * 0.06, y, 0)], 0x9aa3b2, 0.7);
    root.add(tick);
  }
  root.add(line([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, top * 1.05, 0)], 0x9aa3b2, 0.5));
  const body = new THREE.Mesh(new THREE.CapsuleGeometry(top * 0.012, top * 0.03, 4, 8), mat(0xb5332e, { metalness: 0.6, roughness: 0.4 }));
  root.add(body);
  const flame = new THREE.Mesh(new THREE.ConeGeometry(top * 0.01, top * 0.04, 12), new THREE.MeshBasicMaterial({ color: 0xffc04d }));
  flame.rotation.x = Math.PI;
  root.add(flame);
  const lift = v.thrust! > v.mass! * G;

  return {
    duration,
    root,
    fit: { target: new THREE.Vector3(0, top / 2, 0), distance: top * 1.4 },
    update(t) {
      const i = Math.min(n - 1, Math.round((t / duration) * (n - 1)));
      const y = f[i * 4 + 1];
      const vel = f[i * 4 + 2];
      const drag = f[i * 4 + 3];
      body.position.set(0, y + top * 0.03, 0);
      flame.position.set(0, y + top * 0.005, 0);
      flame.scale.setScalar(lift ? 1 : 0.5);
      return [
        `t = ${fmt(t, "s")}`,
        `높이 = ${fmt(y, "m")}`,
        `속력 = ${fmt(vel, "m/s")} (${fmt(vel * 3.6, "km/h")})`,
        `공기 저항 = ${fmt(drag, "N")}`,
        lift ? "" : "추진력이 무게보다 작아 뜨지 못합니다",
      ].filter(Boolean);
    },
  };
}

// ---- 신라천정(단순화) -------------------------------------------------------

function crater(sim: Sim, v: Inputs): Playable {
  const a = v.radius!;
  const h = v.depth!;
  const reach = v.throw!;
  const count = 600;
  const d = sim.craterDebris(a, h, reach, count, 7);
  const span = a + reach;
  const root = new THREE.Group();
  // 땅은 구덩이 자리만 비운 고리 모양
  const groundMesh = new THREE.Mesh(new THREE.RingGeometry(a, span * 1.5, 96, 1), mat(0xdfe6d8, { side: THREE.DoubleSide }));
  groundMesh.rotation.x = -Math.PI / 2;
  root.add(groundMesh);
  // 구의 일부 모양 그릇: 단면 곡선을 회전시킨다
  const rs = (a * a + h * h) / (2 * h);
  const prof: THREE.Vector2[] = [];
  for (let i = 0; i <= 32; i++) {
    const r = (a * i) / 32;
    prof.push(new THREE.Vector2(r, -(h - (rs - Math.sqrt(Math.max(0, rs * rs - r * r))))));
  }
  const bowl = new THREE.Mesh(new THREE.LatheGeometry(prof, 64), mat(0x8b6f4e, { side: THREE.DoubleSide }));
  root.add(bowl);
  // 입구 테두리
  const rim = new THREE.Mesh(new THREE.RingGeometry(a, a * 1.02, 64), mat(0x5c4a35, { side: THREE.DoubleSide }));
  rim.rotation.x = -Math.PI / 2;
  rim.position.y = 0.02 * h;
  root.add(rim);
  // 파편 최대 비거리 원
  const ringPts = Array.from({ length: 129 }, (_, i) => {
    const t = (i / 128) * Math.PI * 2;
    return new THREE.Vector3(Math.cos(t) * span, 0.03 * h, Math.sin(t) * span);
  });
  root.add(line(ringPts, 0xd9534f, 0.7));

  const geo = new THREE.BoxGeometry(1, 1, 1);
  const pieces = new THREE.InstancedMesh(geo, mat(0x6b5440), count);
  const m = new THREE.Matrix4();
  const q = new THREE.Quaternion();
  const scaleBase = Math.max(span / 400, 0.5);
  let tMax = 0;
  for (let i = 0; i < count; i++) tMax = Math.max(tMax, d[i * 8 + 6]);
  root.add(pieces);

  return {
    duration: tMax,
    root,
    fit: { target: new THREE.Vector3(0, 0, 0), distance: span * 1.6 },
    update(t) {
      let flying = 0;
      for (let i = 0; i < count; i++) {
        const o = i * 8;
        const tt = Math.min(t, d[o + 6]);
        if (t < d[o + 6]) flying++;
        const x = d[o] + d[o + 3] * tt;
        const y = d[o + 1] + d[o + 4] * tt - 0.5 * G * tt * tt;
        const z = d[o + 2] + d[o + 5] * tt;
        const sz = d[o + 7] * scaleBase;
        q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), i);
        m.compose(new THREE.Vector3(x, Math.max(y, -h) + sz / 2, z), q, new THREE.Vector3(sz, sz, sz));
        pieces.setMatrixAt(i, m);
      }
      pieces.instanceMatrix.needsUpdate = true;
      return [`t = ${fmt(t, "s")}`, `날고 있는 조각 ${flying} / ${count}`];
    },
  };
}

// ---- 에이스: 열 ------------------------------------------------------------

function heat(_sim: Sim, v: Inputs): Playable {
  const ships = Math.max(1, Math.round(v.ships!));
  const total = v.energy!;
  const root = new THREE.Group();
  root.add(ground(200, 0x4a7bb7));
  const hulls: THREE.Mesh[] = [];
  const shown = Math.min(ships, 20);
  for (let i = 0; i < shown; i++) {
    const hull = new THREE.Mesh(new THREE.BoxGeometry(30, 6, 8), mat(0x8b5a2b));
    hull.position.set((i - (shown - 1) / 2) * 12, 3, (i % 2) * 14 - 7);
    hull.rotation.y = Math.PI / 2;
    root.add(hull);
    hulls.push(hull);
  }
  const wood = new THREE.Color(0x8b5a2b);
  const hot = new THREE.Color(0xff5a1f);
  const duration = 5;
  return {
    duration,
    root,
    fit: { target: new THREE.Vector3(0, 0, 0), distance: 60 + shown * 10 },
    update(t) {
      const p = Math.min(1, t / duration);
      for (const hull of hulls) (hull.material as THREE.MeshStandardMaterial).color.copy(wood).lerp(hot, p);
      return [`전달된 열 = ${fmt(total * p, "J")}`, `${Math.round(p * 100)}% (불붙는 온도까지)`];
    },
  };
}

export function build(kind: VisualKind, sim: Sim, v: Inputs): Playable {
  switch (kind) {
    case "projectile":
      return projectile(sim, v);
    case "ascent":
      return ascent(sim, v);
    case "crater":
      return crater(sim, v);
    case "heat":
      return heat(sim, v);
  }
}
