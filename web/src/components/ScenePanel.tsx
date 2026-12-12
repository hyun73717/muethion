import { useEffect, useRef, useState } from "react";
import type { CaseInfo, ScenePayload, Slider } from "../types";

interface Props {
  caseInfo: CaseInfo | null;
  scene: ScenePayload;
  onSetInput: (name: string, value: string) => Promise<void>;
}

const SOURCE_LABEL: Record<string, string> = { estimate: "추정", user: "내가 정함", reference: "예시", web: "웹 자료" };

function SliderRow({ slider, value, label, onChange }: { slider: Slider; value: number | undefined; label: string; onChange: (v: number) => void }) {
  const [local, setLocal] = useState<number | undefined>(value);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    setLocal(value);
  }, [value]);
  const disabled = value === undefined;
  return (
    <label className={`slider ${disabled ? "disabled" : ""}`}>
      <span className="slider-label">
        {label} <code>{slider.name}</code>
      </span>
      <input
        type="range"
        min={slider.min}
        max={slider.max}
        step={slider.step}
        value={local ?? slider.min}
        disabled={disabled}
        onChange={(e) => {
          const v = Number(e.target.value);
          setLocal(v);
          window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => onChange(v), 150);
        }}
      />
      <span className="slider-value">
        {disabled ? "값 없음" : `${Number(local?.toPrecision(4))} ${slider.unit}`}
      </span>
    </label>
  );
}

export function ScenePanel({ caseInfo, scene, onSetInput }: Props) {
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const label = (name: string) => caseInfo?.variables.find((v) => v.name === name)?.label ?? "";

  const commit = async (name: string) => {
    try {
      await onSetInput(name, draft);
      setEditing(null);
      setErr(null);
    } catch (e) {
      setErr(String((e as Error).message));
    }
  };

  return (
    <div className="scene-panel">
      {caseInfo && caseInfo.sliders.length > 0 && (
        <section>
          <h3>변수 바꿔 보기</h3>
          {caseInfo.sliders.map((sl) => (
            <SliderRow
              key={sl.name}
              slider={sl}
              value={scene.sliders[sl.name]}
              label={label(sl.name) || sl.name}
              onChange={(v) => onSetInput(sl.name, `${v} ${sl.unit}`.trim())}
            />
          ))}
        </section>
      )}
      <section>
        <h3>추정값</h3>
        {scene.inputs.length === 0 && <p className="muted">아직 없어요. 대화하며 정한 값이 여기에 쌓입니다.</p>}
        <table>
          <tbody>
            {scene.inputs.map((i) => (
              <tr key={i.name} title={i.rationale}>
                <td>
                  {i.label || label(i.name)} <code>{i.name}</code>
                </td>
                <td>
                  {editing === i.name ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void commit(i.name);
                      }}
                    >
                      <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)} onBlur={() => setEditing(null)} />
                    </form>
                  ) : (
                    <button
                      className="link"
                      onClick={() => {
                        setEditing(i.name);
                        setDraft(i.value);
                      }}
                      title="눌러서 바꾸기"
                    >
                      {i.value}
                    </button>
                  )}
                </td>
                <td>
                  <span className={`tag tag-${i.source}`}>{SOURCE_LABEL[i.source] ?? i.source}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {err && <p className="error">{err}</p>}
      </section>
      <section>
        <h3>계산 결과</h3>
        {scene.derived.length === 0 && <p className="muted">계산 도구로 검증한 결과만 여기에 표시됩니다.</p>}
        <table>
          <tbody>
            {scene.derived.map((d) => (
              <tr key={d.name}>
                <td>
                  {d.label || label(d.name)} <code>{d.name}</code>
                </td>
                <td>
                  <b>{d.value}</b>
                </td>
                <td>
                  <code className="expr">{d.expression}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
