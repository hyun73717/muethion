"""사례, 개념 지도, 공식 라이브러리를 읽는다.

데이터는 저장소 루트의 data/ 에 YAML로 둔다. 나중에 웹 화면(TypeScript)도 같은 파일을 읽을 수 있다.
MUETHION_DATA 환경 변수로 다른 위치를 지정할 수 있다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]


def data_dir() -> Path:
    return Path(os.environ.get("MUETHION_DATA", REPO_ROOT / "data"))


def prompts_dir() -> Path:
    return Path(os.environ.get("MUETHION_PROMPTS", REPO_ROOT / "prompts"))


def _load(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ---- 사례 ---------------------------------------------------------------

def list_cases() -> list[dict]:
    out = []
    for p in sorted((data_dir() / "cases").glob("*.yaml")):
        c = _load(p)
        out.append({"id": c["id"], "title": c["title"], "difficulty": c.get("difficulty", "")})
    return out


def load_case(case_id: str) -> dict:
    path = data_dir() / "cases" / f"{case_id}.yaml"
    if not path.exists():
        known = ", ".join(c["id"] for c in list_cases())
        raise KeyError(f"사례 '{case_id}' 가 없습니다. 있는 사례: {known}")
    return _load(path)


# ---- 공식 ---------------------------------------------------------------

@lru_cache
def formulas() -> list[dict]:
    return _load(data_dir() / "formulas.yaml").get("formulas", [])


def find_formulas(query: str) -> list[dict]:
    q = query.strip().lower()
    hits = [
        f for f in formulas()
        if q in f["id"].lower() or q in f["name"].lower() or q in f.get("concept", "").lower()
    ]
    return hits or formulas()


# ---- 개념 지도 ------------------------------------------------------------

@dataclass(frozen=True)
class Concept:
    id: str
    name: dict
    prereqs: tuple[str, ...]
    curriculum: dict
    foundational: bool = False


class ConceptMap:
    def __init__(self, concepts: list[Concept]):
        self.by_id = {c.id: c for c in concepts}
        for c in concepts:
            for p in c.prereqs:
                if p not in self.by_id:
                    raise ValueError(f"개념 '{c.id}' 의 선수 개념 '{p}' 가 지도에 없습니다.")
        self._check_acyclic()

    @classmethod
    def load(cls, path: Path | None = None) -> "ConceptMap":
        raw = _load(path or data_dir() / "concepts" / "concepts.yaml")
        return cls([
            Concept(
                id=c["id"],
                name=c.get("name", {}),
                prereqs=tuple(c.get("prereqs", [])),
                curriculum=c.get("curriculum", {}),
                foundational=bool(c.get("foundational", False)),
            )
            for c in raw.get("concepts", [])
        ])

    def _check_acyclic(self) -> None:
        state: dict[str, int] = {}

        def visit(cid: str, trail: list[str]) -> None:
            if state.get(cid) == 1:
                raise ValueError("개념 지도에 순환이 있습니다: " + " -> ".join(trail + [cid]))
            if state.get(cid) == 2:
                return
            state[cid] = 1
            for p in self.by_id[cid].prereqs:
                visit(p, trail + [cid])
            state[cid] = 2

        for cid in self.by_id:
            visit(cid, [])

    def path_to(self, target: str, known: set[str] | frozenset[str] = frozenset()) -> list[dict]:
        """target을 이해하는 데 필요한 개념을, 먼저 배울 것부터 순서대로 돌려준다.

        이미 아는 개념에서는 더 내려가지 않는다(탑다운: 빈칸만 채운다).
        """
        if target not in self.by_id:
            raise KeyError(f"개념 '{target}' 가 지도에 없습니다.")
        order: list[str] = []
        seen: set[str] = set()

        def visit(cid: str) -> None:
            if cid in seen:
                return
            seen.add(cid)
            if cid not in known:
                for p in self.by_id[cid].prereqs:
                    visit(p)
            order.append(cid)

        visit(target)
        return [
            {
                "id": cid,
                "name": self.by_id[cid].name.get("ko") or cid,
                "known": cid in known,
                "foundational": self.by_id[cid].foundational,
                "curriculum": self.by_id[cid].curriculum,
            }
            for cid in order
        ]
