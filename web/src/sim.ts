// 시뮬레이션층(Rust → WebAssembly) 래퍼. 입력은 계산 검증층의 SI 숫자, 출력은 프레임 배열.

interface SimExports {
  memory: WebAssembly.Memory;
  alloc_f64(n: number): number;
  free_f64(ptr: number, n: number): void;
  projectile(v0: number, theta: number, g: number, dragPerMass: number, dt: number, buf: number, maxFrames: number): number;
  ascent(mass: number, thrust: number, g: number, rho: number, cd: number, area: number, dt: number, duration: number, buf: number, maxFrames: number): number;
  crater_debris(radius: number, depth: number, reach: number, g: number, n: number, seed: number, buf: number): number;
}

export const G = 9.80665;

export class Sim {
  private constructor(private ex: SimExports) {}

  static async fromBytes(bytes: BufferSource): Promise<Sim> {
    const { instance } = await WebAssembly.instantiate(bytes, {});
    return new Sim(instance.exports as unknown as SimExports);
  }

  static async load(url = "/sim.wasm"): Promise<Sim> {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`시뮬레이션 모듈을 불러오지 못했습니다 (${res.status})`);
    return Sim.fromBytes(await res.arrayBuffer());
  }

  private run(len: number, fn: (ptr: number) => number, stride: number): Float64Array {
    const ptr = this.ex.alloc_f64(len);
    try {
      const n = fn(ptr);
      // memory.buffer는 할당 중 커질 수 있으므로 호출 뒤에 읽는다
      return new Float64Array(this.ex.memory.buffer, ptr, n * stride).slice();
    } finally {
      this.ex.free_f64(ptr, len);
    }
  }

  /** [t, x, y] 프레임 */
  projectile(v0: number, theta: number, dragPerMass = 0, maxFrames = 4000): Float64Array {
    const tEnd = (2 * v0 * Math.sin(theta)) / G;
    const dt = Math.max(tEnd / 600, 1e-3);
    return this.run(maxFrames * 3, (p) => this.ex.projectile(v0, theta, G, dragPerMass, dt, p, maxFrames), 3);
  }

  /** [t, y, v, drag] 프레임 */
  ascent(mass: number, thrust: number, rho: number, cd: number, area: number, duration = 30, maxFrames = 3001): Float64Array {
    const dt = duration / (maxFrames - 1);
    return this.run(maxFrames * 4, (p) => this.ex.ascent(mass, thrust, G, rho, cd, area, dt, duration, p, maxFrames), 4);
  }

  /** 조각마다 [x0, y0, z0, vx, vy, vz, tLand, size] */
  craterDebris(radius: number, depth: number, thrw: number, n = 600, seed = 7): Float64Array {
    return this.run(n * 8, (p) => this.ex.crater_debris(radius, depth, thrw, G, n, seed, p), 8);
  }
}
