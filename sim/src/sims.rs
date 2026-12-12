//! 순수 Rust 시뮬레이션 함수. wasm 경계와 분리해 네이티브 테스트(서버 실행)도 가능하게 둔다.

/// 공기 저항이 있으면 반암시적 오일러로, 없으면 해석해로 [t, x, y] 프레임을 채운다.
/// 마지막 프레임은 정확히 지면(y = 0)에 닿는 지점으로 보간한다.
pub fn projectile(v0: f64, theta: f64, g: f64, drag_per_mass: f64, dt: f64, out: &mut [f64]) -> usize {
    let max = out.len() / 3;
    if max < 2 || !(v0 > 0.0) || !(g > 0.0) || !(dt > 0.0) {
        return 0;
    }
    let (mut x, mut y) = (0.0_f64, 0.0_f64);
    let (mut vx, mut vy) = (v0 * theta.cos(), v0 * theta.sin());
    let mut t = 0.0;
    let mut n = 0;
    let mut push = |n: &mut usize, t: f64, x: f64, y: f64| {
        out[*n * 3] = t;
        out[*n * 3 + 1] = x;
        out[*n * 3 + 2] = y;
        *n += 1;
    };
    push(&mut n, 0.0, 0.0, 0.0);
    if drag_per_mass <= 0.0 {
        let t_end = 2.0 * vy / g;
        if t_end <= 0.0 {
            return n;
        }
        let steps = ((t_end / dt).ceil() as usize).clamp(1, max - 1);
        for i in 1..=steps {
            let t = t_end * i as f64 / steps as f64;
            let y = (vy * t - 0.5 * g * t * t).max(0.0);
            push(&mut n, t, vx * t, if i == steps { 0.0 } else { y });
        }
        return n;
    }
    while n < max {
        let v = (vx * vx + vy * vy).sqrt();
        let ax = -drag_per_mass * v * vx;
        let ay = -g - drag_per_mass * v * vy;
        vx += ax * dt;
        vy += ay * dt;
        let (px, py) = (x, y);
        x += vx * dt;
        y += vy * dt;
        t += dt;
        if y <= 0.0 {
            let f = py / (py - y);
            push(&mut n, t - dt + f * dt, px + f * (x - px), 0.0);
            break;
        }
        push(&mut n, t, x, y);
    }
    n
}

/// 일정한 추진력으로 위로 오른다. 공기 저항 ½ρC_dA v² 가 커지면 종단 속력에 가까워진다.
pub fn ascent(mass: f64, thrust: f64, g: f64, rho: f64, cd: f64, area: f64, dt: f64, duration: f64, out: &mut [f64]) -> usize {
    let max = out.len() / 4;
    if max == 0 || !(mass > 0.0) || !(dt > 0.0) {
        return 0;
    }
    let k = 0.5 * rho * cd * area;
    let (mut y, mut v, mut t) = (0.0_f64, 0.0_f64, 0.0_f64);
    let mut n = 0;
    while n < max && t <= duration + 1e-9 {
        let drag = k * v * v.abs();
        out[n * 4] = t;
        out[n * 4 + 1] = y;
        out[n * 4 + 2] = v;
        out[n * 4 + 3] = drag;
        n += 1;
        let a = (thrust - mass * g - drag) / mass;
        v += a * dt;
        if y <= 0.0 && v < 0.0 {
            v = 0.0; // 추진력이 무게보다 작으면 땅에 머문다
        }
        y = (y + v * dt).max(0.0);
        t += dt;
    }
    n
}

/// 결정적 의사난수(xorshift32). 같은 seed면 같은 장면이 재생된다.
struct Rng(u32);
impl Rng {
    fn next(&mut self) -> f64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 17;
        x ^= x << 5;
        self.0 = x;
        (x as f64) / (u32::MAX as f64)
    }
}

/// 구의 일부(그릇) 모양 구덩이 안의 흙·잔해 조각을 바깥으로 45°로 날려 보낸다.
/// 조각마다 수평 비거리는 구덩이 가장자리에서 throw × (0.2~1.0), 속력은 v = √(g·R) (계산층과 같은 식).
pub fn crater_debris(radius: f64, depth: f64, throw: f64, g: f64, seed: u32, out: &mut [f64]) -> usize {
    let n = out.len() / 8;
    if radius <= 0.0 || depth <= 0.0 || g <= 0.0 {
        return 0;
    }
    // 구의 일부: 구 반지름 Rs = (a² + h²) / 2h, 바닥 깊이 프로파일 z(r) = -(h - (Rs - √(Rs² - r²)))
    let rs = (radius * radius + depth * depth) / (2.0 * depth);
    let mut rng = Rng(seed.max(1));
    for i in 0..n {
        let r = radius * rng.next().sqrt();
        let ang = rng.next() * std::f64::consts::TAU;
        let floor = -(depth - (rs - (rs * rs - r * r).max(0.0).sqrt()));
        let y0 = floor * rng.next(); // 바닥과 지면 사이 어딘가의 흙
        let reach = throw * (0.2 + 0.8 * rng.next());
        let v = (g * reach).sqrt();
        let (c, s) = (ang.cos(), ang.sin());
        let vh = v * std::f64::consts::FRAC_1_SQRT_2;
        let vy = vh;
        // 착지 시각: 지면 높이(y = 0)로 돌아오는 때. y0 + vy·t − ½g·t² = 0 (y0 ≤ 0)
        let t_land = (vy + (vy * vy + 2.0 * g * y0).max(0.0).sqrt()) / g;
        let size = 0.5 + 4.5 * rng.next().powi(3); // 작은 조각이 많고 큰 조각은 드물다
        let o = &mut out[i * 8..i * 8 + 8];
        o.copy_from_slice(&[r * c, y0, r * s, vh * c, vy, vh * s, t_land, size]);
    }
    n
}

#[cfg(test)]
mod tests {
    use super::*;
    const G: f64 = 9.80665;

    #[test]
    fn projectile_matches_calculation_layer() {
        // 대포 기준 풀이: v0 = 100 m/s, 30° → R = 883.10 m, H = 127.47 m
        let mut buf = vec![0.0; 3 * 2000];
        let n = projectile(100.0, 30f64.to_radians(), G, 0.0, 0.01, &mut buf);
        let last_x = buf[(n - 1) * 3 + 1];
        assert!((last_x - 883.10).abs() < 0.05, "{last_x}");
        let h = (0..n).map(|i| buf[i * 3 + 2]).fold(0.0, f64::max);
        assert!((h - 127.47).abs() < 0.1, "{h}");
    }

    #[test]
    fn drag_shortens_range() {
        let mut buf = vec![0.0; 3 * 20000];
        let n = projectile(100.0, 30f64.to_radians(), G, 1e-3, 0.001, &mut buf);
        let x = buf[(n - 1) * 3 + 1];
        assert!(x < 883.0 && x > 300.0, "{x}");
        assert_eq!(buf[(n - 1) * 3 + 2], 0.0);
    }

    #[test]
    fn ascent_approaches_terminal_speed() {
        // 아이언맨 기준 풀이: m = 180 kg, F = 3565.2 N, ½ρC_dA = 0.42
        let (m, f, k) = (180.0, 180.0 * (G + 10.0), 0.5 * 1.2 * 1.0 * 0.7);
        let mut buf = vec![0.0; 4 * 4001];
        let n = ascent(m, f, G, 1.2, 1.0, 0.7, 0.01, 40.0, &mut buf);
        let v_end = buf[(n - 1) * 4 + 2];
        let v_term = ((f - m * G) / k).sqrt();
        assert!((v_end - v_term).abs() / v_term < 0.01, "{v_end} vs {v_term}");
    }

    #[test]
    fn weak_thrust_stays_on_ground() {
        let mut buf = vec![0.0; 4 * 100];
        let n = ascent(100.0, 500.0, G, 1.2, 1.0, 0.7, 0.1, 5.0, &mut buf);
        assert!((0..n).all(|i| buf[i * 4 + 1] == 0.0));
    }

    #[test]
    fn debris_is_deterministic_and_inside_crater() {
        let mut a = vec![0.0; 8 * 200];
        let mut b = vec![0.0; 8 * 200];
        crater_debris(250.0, 50.0, 500.0, G, 7, &mut a);
        crater_debris(250.0, 50.0, 500.0, G, 7, &mut b);
        assert_eq!(a, b);
        for i in 0..200 {
            let p = &a[i * 8..i * 8 + 8];
            assert!((p[0] * p[0] + p[2] * p[2]).sqrt() <= 250.0 + 1e-9);
            assert!(p[1] <= 0.0 && p[1] >= -50.0 - 1e-9);
            assert!(p[6] > 0.0);
        }
    }
}
