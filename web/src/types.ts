// 서버(계산 검증층)가 돌려주는 데이터 형식. Python 쪽 server.py와 맞춘다.

export type Level = "초등" | "중등" | "고등" | "성인";
export const LEVELS: Level[] = ["초등", "중등", "고등", "성인"];

export interface Slider {
  name: string;
  min: number;
  max: number;
  step: number;
  unit: string;
}

export type VisualKind = "projectile" | "ascent" | "crater" | "heat";

export interface CaseInfo {
  id: string;
  title: string;
  difficulty: string;
  source: { kind: string; work?: string };
  scene: string;
  concepts: string[];
  targets: { id: string; label: string; levels: Level[] }[];
  variables: { name: string; label: string }[];
  visual: { kind: VisualKind; bind: Record<string, string>; show: string[] };
  sliders: Slider[];
}

export interface SceneInput {
  name: string;
  label: string;
  value: string;
  source: string;
  rationale: string;
}

export interface SceneDerived {
  name: string;
  label: string;
  expression: string;
  value: string;
}

export interface ScenePayload {
  inputs: SceneInput[];
  derived: SceneDerived[];
  known_concepts: string[];
  values: Record<string, { si: number; unit: string }>;
  sliders: Record<string, number>;
  level: Level;
  case_id: string | null;
}

export interface ToolCall {
  name: string;
  input: Record<string, unknown>;
  output: string;
  is_error: boolean;
}

export interface ChatMessage {
  role: "user" | "tutor" | "system";
  text: string;
  toolCalls?: ToolCall[];
  image?: string;
}

export interface ConceptStep {
  id: string;
  name: string;
  known: boolean;
  foundational: boolean;
  curriculum: Record<string, string>;
}
