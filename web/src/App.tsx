import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { Chat } from "./components/Chat";
import { ConceptPanel } from "./components/ConceptPanel";
import { ScenePanel } from "./components/ScenePanel";
import { Sim } from "./sim";
import { LEVELS, type CaseInfo, type ChatMessage, type Level, type ScenePayload } from "./types";
import { Viz } from "./viz/Viz";

export function App() {
  const [cases, setCases] = useState<CaseInfo[]>([]);
  const [caseId, setCaseId] = useState<string>("cannon");
  const [level, setLevel] = useState<Level>("고등");
  const [sid, setSid] = useState<string | null>(null);
  const [scene, setScene] = useState<ScenePayload | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"chat" | "concepts">("chat");
  const [sim, setSim] = useState<Sim | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);

  const caseInfo = cases.find((c) => c.id === caseId) ?? null;

  useEffect(() => {
    api.cases().then(setCases).catch((e) => setFatal(`서버에 연결할 수 없습니다: ${e.message}`));
    Sim.load().then(setSim).catch((e) => setFatal(String(e.message)));
  }, []);

  const start = useCallback(async (id: string, lv: Level) => {
    const r = await api.newSession(id, lv);
    setSid(r.id);
    setScene(r.scene);
    const c = cases.find((x) => x.id === id);
    setMessages(
      c
        ? [{ role: "system", text: `${c.title} (${c.difficulty})\n${c.scene}\n\n무엇부터 구해 볼까요? 아래에 궁금한 점이나 시작할 말을 적어 보세요.` }]
        : [],
    );
  }, [cases]);

  useEffect(() => {
    if (cases.length) start(caseId, level).catch((e) => setFatal(e.message));
    // 사례나 수준을 바꾸면 새 세션
  }, [cases, caseId, level, start]);

  const send = async (text: string, image?: { base64: string; mediaType: string; preview: string }) => {
    if (!sid) return;
    setMessages((m) => [...m, { role: "user", text, image: image?.preview }]);
    setBusy(true);
    try {
      const r = await api.send(sid, text, image);
      setScene(r.scene);
      setMessages((m) => [...m, { role: "tutor", text: r.text, toolCalls: r.tool_calls }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "system", text: `⚠ ${(e as Error).message}` }]);
    } finally {
      setBusy(false);
    }
  };

  const setInput = async (name: string, value: string) => {
    if (!sid) return;
    const r = await api.setInput(sid, name, value);
    setScene(r.scene);
  };

  const loadReference = async () => {
    if (!sid) return;
    const r = await api.loadReference(sid);
    setScene(r.scene);
    if (r.added.length)
      setMessages((m) => [...m, { role: "system", text: `예시 추정값을 채웠어요: ${r.added.join(", ")}. 슬라이더로 바꿔 보거나, 튜터에게 이 추정이 맞는지 물어보세요.` }]);
  };

  return (
    <div className="app">
      <header>
        <h1>궁금증을 수학으로</h1>
        <select value={caseId} onChange={(e) => setCaseId(e.target.value)} aria-label="사례">
          {cases.map((c) => (
            <option key={c.id} value={c.id}>
              [{c.difficulty}] {c.title}
            </option>
          ))}
        </select>
        <select value={level} onChange={(e) => setLevel(e.target.value as Level)} aria-label="수준">
          {LEVELS.map((l) => (
            <option key={l}>{l}</option>
          ))}
        </select>
        <button className="secondary" onClick={() => start(caseId, level)}>
          새로 시작
        </button>
        {sid && (
          <button className="secondary" onClick={() => api.save(sid).then((r) => setMessages((m) => [...m, { role: "system", text: `저장했어요: ${r.path}` }]))}>
            저장
          </button>
        )}
      </header>
      {fatal && <div className="banner error">{fatal}</div>}
      <main>
        <section className="left">
          {caseInfo && scene && <Viz sim={sim} caseInfo={caseInfo} scene={scene} onLoadReference={loadReference} />}
          {scene && <ScenePanel caseInfo={caseInfo} scene={scene} onSetInput={setInput} />}
        </section>
        <section className="right">
          <nav className="tabs">
            <button className={tab === "chat" ? "active" : ""} onClick={() => setTab("chat")}>
              대화
            </button>
            <button className={tab === "concepts" ? "active" : ""} onClick={() => setTab("concepts")}>
              개념 지도
            </button>
          </nav>
          {tab === "chat" ? (
            <Chat messages={messages} busy={busy} onSend={send} />
          ) : (
            sid && <ConceptPanel sid={sid} caseInfo={caseInfo} known={scene?.known_concepts ?? []} />
          )}
        </section>
      </main>
    </div>
  );
}
