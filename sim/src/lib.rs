//! 시뮬레이션층.
//!
//! 입력은 모두 계산 검증층(Python)이 만든 SI 단위 숫자이고, 출력은 렌더링층이 그대로
//! 그리는 프레임 데이터다. 화면을 그럴듯하게 꾸미기 위한 임의의 물리는 넣지 않는다.
//!
//! 의존성 없이 `wasm32-unknown-unknown` 으로 빌드되며, 브라우저에는 다음 C ABI 함수를 내보낸다.
//! 결과는 `alloc` 으로 받은 f64 버퍼에 쓰고, 쓴 프레임(또는 조각) 수를 돌려준다.

pub mod sims;

use std::alloc::{alloc as raw_alloc, dealloc as raw_dealloc, Layout};

/// f64 `n` 개짜리 버퍼를 할당한다.
#[no_mangle]
pub extern "C" fn alloc_f64(n: usize) -> *mut f64 {
    if n == 0 {
        return std::ptr::null_mut();
    }
    let layout = Layout::array::<f64>(n).expect("layout");
    unsafe { raw_alloc(layout) as *mut f64 }
}

/// `alloc_f64` 로 받은 버퍼를 돌려준다.
#[no_mangle]
pub extern "C" fn free_f64(ptr: *mut f64, n: usize) {
    if ptr.is_null() || n == 0 {
        return;
    }
    let layout = Layout::array::<f64>(n).expect("layout");
    unsafe { raw_dealloc(ptr as *mut u8, layout) }
}

fn out<'a>(ptr: *mut f64, len: usize) -> &'a mut [f64] {
    unsafe { std::slice::from_raw_parts_mut(ptr, len) }
}

/// 포물선 운동. 프레임마다 [t, x, y] 3개. `drag_per_mass` = (½ρC_dA)/m [1/m], 0이면 공기 저항 없음.
#[no_mangle]
pub extern "C" fn projectile(v0: f64, theta: f64, g: f64, drag_per_mass: f64, dt: f64, buf: *mut f64, max_frames: usize) -> usize {
    sims::projectile(v0, theta, g, drag_per_mass, dt, out(buf, max_frames * 3))
}

/// 수직 상승. 프레임마다 [t, y, v, 공기 저항] 4개.
#[no_mangle]
pub extern "C" fn ascent(mass: f64, thrust: f64, g: f64, rho: f64, cd: f64, area: f64, dt: f64, duration: f64, buf: *mut f64, max_frames: usize) -> usize {
    sims::ascent(mass, thrust, g, rho, cd, area, dt, duration, out(buf, max_frames * 4))
}

/// 구덩이 파편. 조각마다 [x0, y0, z0, vx, vy, vz, 착지 시각, 크기] 8개. 렌더러는 이 값으로 위치를 그린다.
#[no_mangle]
pub extern "C" fn crater_debris(radius: f64, depth: f64, throw: f64, g: f64, n: usize, seed: u32, buf: *mut f64) -> usize {
    sims::crater_debris(radius, depth, throw, g, seed, out(buf, n * 8))
}
