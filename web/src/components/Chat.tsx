import { Fragment, useEffect, useRef, useState } from "react";
import type { ChatMessage, ToolCall } from "../types";

interface Props {
  messages: ChatMessage[];
  busy: boolean;
  onSend: (text: string, image?: { base64: string; mediaType: string; preview: string }) => void;
}

const TOOL_LABEL: Record<string, string> = {
  record_value: "값 기록",
  calculate: "계산",
  check_answer: "답 확인",
  lookup_formula: "공식 찾기",
  concept_path: "개념 경로",
  mark_concept: "개념 표시",
  scene_state: "상태 확인",
  web_search: "웹 검색",
};

const VERDICT: Record<string, string> = { correct: "맞음", too_high: "큼", too_low: "작음", wrong_dimension: "단위 종류 다름" };

function toolSummary(c: ToolCall): string {
  let out: Record<string, unknown> = {};
  try {
    out = JSON.parse(c.output);
  } catch {
    /* 무시 */
  }
  if (c.is_error) return String(out.error ?? c.output);
  const i = c.input as Record<string, string>;
  switch (c.name) {
    case "record_value":
      return `${i.label || i.name} = ${i.value}`;
    case "calculate":
      return `${i.store_as ? i.store_as + " = " : ""}${i.expression} → ${out.display}`;
    case "check_answer":
      return `${i.user_value}: ${VERDICT[String(out.verdict)] ?? out.verdict}`;
    default:
      return "";
  }
}

// 백틱으로 감싼 수식은 코드로, 나머지는 줄바꿈을 살려 보여 준다.
function RichText({ text }: { text: string }) {
  return (
    <>
      {text.split("\n").map((line, li) => (
        <Fragment key={li}>
          {li > 0 && <br />}
          {line.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((part, pi) =>
            part.startsWith("`") ? (
              <code key={pi}>{part.slice(1, -1)}</code>
            ) : part.startsWith("**") ? (
              <b key={pi}>{part.slice(2, -2)}</b>
            ) : (
              <Fragment key={pi}>{part}</Fragment>
            ),
          )}
        </Fragment>
      ))}
    </>
  );
}

export function Chat({ messages, busy, onSend }: Props) {
  const [text, setText] = useState("");
  const [image, setImage] = useState<{ base64: string; mediaType: string; preview: string } | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, busy]);

  const submit = () => {
    const t = text.trim();
    if (!t || busy) return;
    onSend(t, image ?? undefined);
    setText("");
    setImage(null);
  };

  return (
    <div className="chat">
      <div className="chat-log">
        {messages.map((m, i) => (
          <div key={i} className={`msg msg-${m.role}`}>
            {m.image && <img src={m.image} alt="올린 사진" className="msg-image" />}
            <RichText text={m.text} />
            {m.toolCalls && m.toolCalls.length > 0 && (
              <details className="tools">
                <summary>계산 도구 {m.toolCalls.length}번 사용</summary>
                <ul>
                  {m.toolCalls.map((c, j) => (
                    <li key={j} className={c.is_error ? "error" : ""}>
                      <span className="tool-name">{TOOL_LABEL[c.name] ?? c.name}</span> {toolSummary(c)}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        ))}
        {busy && <div className="msg msg-tutor typing">생각하는 중…</div>}
        <div ref={end} />
      </div>
      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        {image && (
          <div className="attach">
            <img src={image.preview} alt="첨부 미리보기" />
            <button type="button" className="link" onClick={() => setImage(null)}>
              빼기
            </button>
          </div>
        )}
        <textarea
          value={text}
          placeholder="궁금한 장면, 내가 계산한 값, 막힌 곳을 적어 보세요 (Enter 보내기, Shift+Enter 줄바꿈)"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          rows={2}
        />
        <div className="chat-actions">
          <input
            ref={file}
            type="file"
            accept="image/png,image/jpeg,image/gif,image/webp"
            hidden
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              const reader = new FileReader();
              reader.onload = () => {
                const url = String(reader.result);
                setImage({ base64: url.split(",")[1], mediaType: f.type, preview: url });
              };
              reader.readAsDataURL(f);
              e.target.value = "";
            }}
          />
          <button type="button" className="secondary" onClick={() => file.current?.click()} title="장면 사진 올리기">
            사진
          </button>
          <button type="submit" disabled={busy || !text.trim()}>
            보내기
          </button>
        </div>
      </form>
    </div>
  );
}
