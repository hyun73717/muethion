import { useEffect, useState } from "react";
import { api } from "../api";
import type { CaseInfo, ConceptStep } from "../types";

interface Props {
  sid: string;
  caseInfo: CaseInfo | null;
  known: string[];
}

// 사례에 쓰이는 개념을 고르면, 그 개념까지 내려가는 경로(먼저 배울 것부터)를 보여 준다.
export function ConceptPanel({ sid, caseInfo, known }: Props) {
  const [target, setTarget] = useState<string | null>(caseInfo?.concepts.at(-1) ?? null);
  const [path, setPath] = useState<ConceptStep[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setTarget(caseInfo?.concepts.at(-1) ?? null);
  }, [caseInfo]);
  useEffect(() => {
    if (!target) return;
    api
      .conceptPath(sid, target)
      .then((r) => {
        setPath(r.path);
        setErr(null);
      })
      .catch((e) => setErr(String(e.message)));
  }, [sid, target, known.join(",")]);

  if (!caseInfo) return <p className="muted pad">사례를 고르면 필요한 개념 지도가 보입니다.</p>;
  return (
    <div className="concepts">
      <p className="muted">이 장면에 쓰이는 개념</p>
      <div className="chips">
        {caseInfo.concepts.map((c) => (
          <button key={c} className={`chip ${c === target ? "active" : ""}`} onClick={() => setTarget(c)}>
            {c}
          </button>
        ))}
      </div>
      {err && <p className="error">{err}</p>}
      <ol className="path">
        {path.map((s) => (
          <li key={s.id} className={s.known ? "known" : ""}>
            <b>{s.name}</b>
            {s.known && <span className="tag tag-user">알고 있음</span>}
            {s.foundational && <span className="tag">기초 산수</span>}
            <span className="muted"> {Object.entries(s.curriculum).map(([k, v]) => `${k.toUpperCase()} ${v}`).join(" · ")}</span>
          </li>
        ))}
      </ol>
      <p className="muted small">위에서부터 순서대로 빈칸을 채우면 마지막 개념에 도달합니다. 이해한 개념은 튜터가 "알고 있음"으로 표시합니다.</p>
    </div>
  );
}
