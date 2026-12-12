import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Sim } from "../sim";
import type { CaseInfo, ScenePayload } from "../types";
import { build, missing, type Inputs, type Playable } from "./scenes";

interface Props {
  sim: Sim | null;
  caseInfo: CaseInfo;
  scene: ScenePayload;
  onLoadReference: () => void;
}

const SPEEDS = [0.5, 1, 2, 4];

export function Viz({ sim, caseInfo, scene, onLoadReference }: Props) {
  const mount = useRef<HTMLDivElement>(null);
  const three = useRef<{ renderer: THREE.WebGLRenderer; camera: THREE.PerspectiveCamera; scene: THREE.Scene; controls: OrbitControls } | null>(null);
  const playable = useRef<Playable | null>(null);
  const fittedCase = useRef<string | null>(null);
  const clock = useRef({ t: 0, playing: true, speed: 1 });
  const [readout, setReadout] = useState<string[]>([]);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const [error, setError] = useState<string | null>(null);

  // 시각화 입력: 사례의 bind 표에 따라 계산층 값(SI)을 고른다
  const inputs: Inputs = useMemo(() => {
    const out: Inputs = {};
    for (const [key, name] of Object.entries(caseInfo.visual.bind)) out[key] = scene.values[name]?.si;
    return out;
  }, [caseInfo, scene.values]);
  const lacking = missing(caseInfo.visual.kind, inputs);
  const inputsKey = JSON.stringify(inputs);

  // Three.js 준비 (한 번)
  useEffect(() => {
    const el = mount.current!;
    const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setClearColor(0xf4f6fa);
    el.appendChild(renderer.domElement);
    const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 1e7);
    const s = new THREE.Scene();
    s.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 2.2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.5);
    sun.position.set(1, 2, 1.5);
    s.add(sun);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    three.current = { renderer, camera, scene: s, controls };

    const resize = () => {
      const { clientWidth: w, clientHeight: h } = el;
      renderer.setSize(w, h);
      camera.aspect = w / Math.max(h, 1);
      camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();

    let last = performance.now();
    let frame = 0;
    let lastUi = 0;
    const loop = (now: number) => {
      frame = requestAnimationFrame(loop);
      const dt = (now - last) / 1000;
      last = now;
      const p = playable.current;
      const c = clock.current;
      if (p) {
        if (c.playing) {
          // 긴 현상도 수 초 안에 보이도록 재생 길이를 4~12초로 맞춘다
          const wall = Math.min(12, Math.max(4, p.duration));
          c.t = Math.min(p.duration, c.t + dt * c.speed * (p.duration / wall));
          if (c.t >= p.duration) c.playing = false;
        }
        const lines = p.update(c.t);
        if (now - lastUi > 80) {
          lastUi = now;
          setReadout(lines);
          setT(c.t);
          setPlaying(c.playing);
        }
      }
      controls.update();
      renderer.render(s, camera);
    };
    frame = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(frame);
      ro.disconnect();
      controls.dispose();
      renderer.dispose();
      el.removeChild(renderer.domElement);
    };
  }, []);

  // 값이 바뀌면 시뮬레이션을 다시 돌리고 처음부터 재생
  useEffect(() => {
    const th = three.current;
    if (!th || !sim) return;
    if (playable.current) th.scene.remove(playable.current.root);
    playable.current = null;
    if (lacking.length) return;
    try {
      const p = build(caseInfo.visual.kind, sim, inputs);
      th.scene.add(p.root);
      // 사례가 바뀌었거나 장면 크기가 크게 달라졌을 때만 카메라를 다시 맞춘다(사용자가 돌려 놓은 시점 유지)
      const dist = th.camera.position.distanceTo(th.controls.target);
      if (fittedCase.current !== caseInfo.id || dist > p.fit.distance * 3 || dist < p.fit.distance / 3) {
        fittedCase.current = caseInfo.id;
        th.controls.target.copy(p.fit.target);
        th.camera.position.copy(p.fit.target).add(new THREE.Vector3(0.35, 0.45, 1).normalize().multiplyScalar(p.fit.distance));
      }
      playable.current = p;
      clock.current.t = 0;
      clock.current.playing = true;
      setError(null);
    } catch (e) {
      setError(String(e));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sim, caseInfo.id, inputsKey]);

  const dur = playable.current?.duration ?? 0;
  const label = (name: string) => caseInfo.variables.find((x) => x.name === name)?.label ?? name;
  const shown = caseInfo.visual.show
    .map((name) => ({ name, d: scene.derived.find((x) => x.name === name) ?? scene.inputs.find((x) => x.name === name) }))
    .filter((x) => x.d);

  return (
    <div className="viz">
      <div className="viz-canvas" ref={mount} />
      {lacking.length > 0 && (
        <div className="viz-empty">
          <p>
            시각화에 필요한 값이 아직 없어요: {lacking.map((k) => label(caseInfo.visual.bind[k])).join(", ")}
          </p>
          <p className="muted">대화로 값을 정하거나, 예시 추정값으로 먼저 둘러볼 수 있어요.</p>
          <button onClick={onLoadReference}>예시값으로 채우기</button>
        </div>
      )}
      {!sim && <div className="viz-empty">시뮬레이션 모듈을 불러오는 중…</div>}
      {error && <div className="viz-empty error">{error}</div>}
      {playable.current && (
        <>
          <div className="viz-readout">
            {readout.map((r) => (
              <div key={r}>{r}</div>
            ))}
          </div>
          {shown.length > 0 && (
            <div className="viz-calc" title="계산 검증층이 만든 값">
              {shown.map(({ name, d }) => (
                <div key={name}>
                  <span className="muted">{d!.label || label(name)}</span> <b>{d!.value}</b>
                </div>
              ))}
            </div>
          )}
          <div className="viz-controls">
            <button
              onClick={() => {
                const c = clock.current;
                if (c.t >= dur) c.t = 0;
                c.playing = !c.playing;
                setPlaying(c.playing);
              }}
            >
              {playing ? "일시정지" : t >= dur ? "다시 재생" : "재생"}
            </button>
            <input
              type="range"
              min={0}
              max={dur}
              step={dur / 500 || 0.01}
              value={t}
              onChange={(e) => {
                clock.current.t = Number(e.target.value);
                clock.current.playing = false;
                setPlaying(false);
              }}
              aria-label="재생 위치"
            />
            <select
              value={speed}
              onChange={(e) => {
                const v = Number(e.target.value);
                clock.current.speed = v;
                setSpeed(v);
              }}
              aria-label="재생 속도"
            >
              {SPEEDS.map((s) => (
                <option key={s} value={s}>
                  {s}×
                </option>
              ))}
            </select>
          </div>
        </>
      )}
    </div>
  );
}
