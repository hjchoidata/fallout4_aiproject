"""
동료의 장기 기억: 대화하면서 플레이어가 알려 준 사실을 스스로 쌓는다.

- 저장 위치: 문서\\My Games\\Fallout4\\F4SE\\FalloutAICompanion_memory.json
- 플레이어가 말할 때마다(대답이 끝난 뒤 뒤에서 조용히) LLM에게
  "이 말에서 앞으로도 기억해 둘 만한 플레이어에 대한 사실이 있나? 기존 기억과 어긋나는 건?"을 묻는다.
- LLM의 답은 코드가 검사한다: 형식, 길이, 중복, 없는 번호 삭제 시도 등.
- 채팅 창에서 `/기억` 으로 목록 보기, `/잊어 3` 으로 3번 기억 지우기.

player_profile.md(사람이 직접 쓴 첫 기억)와는 따로 둔다. 기억이 프로필과 다르면 기억(최신)이 우선이다.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

OLLAMA_URL = "http://localhost:11434/api/chat"
MAX_FACT_LEN = 80
MAX_MEMORIES = 60

# 이런 말에서는 기억할 게 없으니 모델을 부르지 않는다
TRIVIAL = re.compile(r"^(응|어|네|넹|ㅇㅇ|ㅇㅋ|오케이|좋아|그래|아니|맞아|고마워|ㅋ+|ㅎ+|안녕)[.!?~ ]*$")


@dataclass
class Fact:
    id: int
    text: str
    said: str   # 근거가 된 플레이어의 말
    time: str


class Memory:
    def __init__(self, path: Path):
        self.path = path
        self.facts: list[Fact] = []
        self.trash: list[Fact] = []  # 지운 기억 (되살릴 수 있게 보관)
        self.learned: list[Fact] = []  # 플레이어가 알려 준 이 세계에 대한 것 (동료가 배운 것)
        self.next_id = 1
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        self.facts = [Fact(**f) for f in data.get("facts", [])]
        self.trash = [Fact(**f) for f in data.get("trash", [])]
        self.learned = [Fact(**f) for f in data.get("learned", [])]
        self.next_id = max((f.id for f in self.facts + self.trash + self.learned), default=0) + 1

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"facts": [f.__dict__ for f in self.facts], "learned": [f.__dict__ for f in self.learned],
                                   "trash": [f.__dict__ for f in self.trash[-50:]]},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, text: str, said: str) -> Fact:
        fact = Fact(self.next_id, text, said, time.strftime("%Y-%m-%d %H:%M"))
        self.next_id += 1
        self.facts.append(fact)
        if len(self.facts) > MAX_MEMORIES:  # 너무 많으면 오래된 것부터
            self.facts = self.facts[-MAX_MEMORIES:]
        return fact

    def learn(self, text: str, said: str) -> Fact:
        fact = Fact(self.next_id, text, said, time.strftime("%Y-%m-%d %H:%M"))
        self.next_id += 1
        self.learned.append(fact)
        self.learned = self.learned[-MAX_MEMORIES:]
        return fact

    def remove(self, fact_id: int) -> Fact | None:
        for bucket in (self.facts, self.learned):
            for i, f in enumerate(bucket):
                if f.id == fact_id:
                    removed = bucket.pop(i)
                    self.trash.append(removed)
                    return removed
        return None

    def learned_prompt(self) -> str:
        if not self.learned:
            return "(아직 없음)"
        return "\n".join(f"- {f.text}" for f in self.learned)

    def learned_list(self) -> str:
        if not self.learned:
            return "아직 배운 게 없어요."
        return "\n".join(f"{f.id}. {f.text}  ← \"{f.said}\"" for f in self.learned)

    def restore(self, fact_id: int) -> Fact | None:
        for i, f in enumerate(self.trash):
            if f.id == fact_id:
                fact = self.trash.pop(i)
                self.facts.append(fact)
                return fact
        return None

    def trash_list(self) -> str:
        if not self.trash:
            return "지운 기억이 없어요."
        return "\n".join(f"{f.id}. {f.text}" for f in self.trash[-15:])

    def as_prompt(self) -> str:
        if not self.facts:
            return "(아직 없음)"
        return "\n".join(f"- {f.text}  ({f.time})" for f in self.facts)

    def as_list(self) -> str:
        if not self.facts:
            return "아직 기억한 게 없어요."
        return "\n".join(f"{f.id}. {f.text}  ← \"{f.said}\"" for f in self.facts)


EXTRACT_PROMPT = """너는 폴아웃4 동료 NPC의 '기억 정리' 담당이다.
플레이어가 방금 한 말을 보고, 앞으로 대화에서도 기억해 둘 만한 **플레이어에 대한 사실**을 골라라.

기억할 것: 플레이어의 취향, 플레이 습관, 장비·진영에 대한 생각, 지금 하고 있는 일이나 계획, 싫어하는 것, 이름 등 다음에도 쓸 만한 것.
기억하지 않을 것: 인사, 맞장구, 지금 이 순간에만 해당하는 감탄("정신없어"), 동료에 대한 질문, 추측.

그리고 따로, 플레이어가 동료에게 **이 세계(커먼웰스)에 대해 알려 준 정보**가 있으면 learn에 넣는다.
(동료는 기억을 잃은 채 이 시대에 와서, 플레이어에게 세상을 배우는 중이다)
- 예: "이곳에는 러스트 데빌이 오지 않아, 레이더가 점령한 구역이니까" → learn: ["이 구역은 레이더가 점령해서 러스트 데빌이 오지 않는다."]
- learn 문장은 "플레이어는"으로 시작하지 않는다. 세상에 대한 사실 그대로 쓴다.
- 플레이어가 그렇게 **말한 것만** 쓴다. 네가 아는 지식을 덧붙이지 않는다.
**질문은 사실이 아니다.** "내가 싫어하는 게 뭐지?"처럼 묻기만 한 말에서는 아무것도 기억하지 않는다. ("플레이어는 ~을 물어본다" 같은 기억을 만들지 않는다)

규칙:
- 플레이어가 **직접 말한 것만** 쓴다. 추측해서 덧붙이지 않는다.
- 한 사실은 "플레이어는 ~"으로 시작해 "~한다/~이다/~했다"로 끝나는 짧은 한 문장 (80자 이내). 예: "플레이어는 슈퍼 뮤턴트를 싫어한다."
- 기존 기억과 같은 내용이면 새로 넣지 않는다.
- 새 사실이 기존 기억과 어긋나면(예: 기존 "파워아머를 자주 탄다" ↔ 새 말 "파워아머 안 타") 기존 기억의 번호를 remove에 넣는다.
- 기억할 게 없으면 add, remove, learn을 모두 빈 목록으로.

반드시 아래 JSON 형식으로만 답한다.
{"add": ["플레이어는 ..."], "remove": [번호, ...], "learn": ["..."]}

## 기존 기억 (번호. 내용)
{memories}

## 방금 동료가 한 말
{companion}

## 방금 플레이어가 한 말
{player}
"""


# 기억을 묻거나 확인하는 질문 (예: "내가 싫어하는 게 뭐지?") → 새로 기억할 게 없다
RECALL_QUESTION = re.compile(r"(뭐|무엇|뭘|어디|누구|언제|어떤|몇)\S*.*(지|야|였지|더라|니|냐|까)?\s*\?*$")
# 모델이 '질문했다는 사실'을 기억으로 만들어 낸 경우 (일지 #13)
NOT_A_FACT = ("물어본다", "물어봤다", "묻는다", "질문한다", "질문했다", "궁금해한다", "궁금해했다")


# "나에 대해 기억하는 거 다 말해 줘", "내 얘기 알려 줘" 같은 요청 (일지 #14)
RECALL_REQUEST = re.compile(r"(나|내|저)\S*.*(기억|말해|알려|얘기해|이야기해)")


def should_extract(player_text: str) -> bool:
    text = player_text.strip()
    if len(text) < 6 or TRIVIAL.match(text):
        return False
    if RECALL_REQUEST.search(text):
        return False  # 기억을 꺼내 달라는 요청에는 새로 기억할 게 없다
    if text.endswith("?") or text.endswith("지") or text.endswith("더라"):
        if RECALL_QUESTION.search(text) and re.search(r"(내가|나는|난|내)\s*", text):
            return False  # 나에 대해 기억하는 걸 묻는 질문
    return True


PLAN_WORDS = ("계획", "갈 거", "할 거", "하려고", "도우러", "가려고")  # 플레이어의 계획은 세상 이야기가 아니다


def validate_learn(raw: str, memory: Memory, player_text: str, adds: list[str] | None = None) -> list[str]:
    """플레이어가 알려 준 세상 이야기만 받는다: 플레이어 말에 근거가 있고, 이미 배운 것이 아니어야 한다."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    out: list[str] = []
    for text in data.get("learn", []):
        if not isinstance(text, str):
            continue
        text = text.strip().strip('"')
        if text.startswith("플레이어") or not (8 <= len(text) <= MAX_FACT_LEN):
            continue
        if grounding(text, player_text) < MIN_GROUNDING_LEARN:
            continue
        if any(w in text for w in PLAN_WORDS):
            continue  # "디콘을 도우러 갈 계획이다" 같은 건 플레이어 기억 쪽이다 (일지 #17)
        if adds and any(_similar(text, a) for a in adds):
            continue  # 같은 내용이 플레이어 기억으로 이미 들어감
        if any(_similar(text, f.text) for f in memory.learned) or any(_similar(text, o) for o in out):
            continue
        out.append(text)
    return out


def extract(model: str, memory: Memory, player_text: str, companion_text: str) -> tuple[list[str], list[int], str]:
    """LLM에게 기억할 사실을 뽑게 하고, 코드로 검사해서 (추가할 것, 지울 번호, 원문 답)을 돌려준다."""
    numbered = "\n".join(f"{f.id}. {f.text}" for f in memory.facts) or "(없음)"
    prompt = (EXTRACT_PROMPT
              .replace("{memories}", numbered)
              .replace("{companion}", companion_text or "(없음)")
              .replace("{player}", player_text))
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "think": False,
        "format": "json",          # Ollama가 JSON 형식으로만 답하게 강제
        "keep_alive": "30m",
        "options": {"temperature": 0.0},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        raw = json.loads(resp.read().decode("utf-8"))["message"]["content"]
    adds, removes = validate(raw, memory, player_text)
    return adds, removes, raw


MIN_GROUNDING = 0.3   # 새 기억의 핵심 낱말 조각 중 이만큼은 플레이어가 실제로 한 말에 있어야 한다
MAX_REMOVES = 2       # 한 번에 지울 수 있는 기억 수
MIN_GROUNDING_LEARN = 0.5  # 세상 이야기는 더 엄격하게: 플레이어 말에서 절반 이상 나와야 (모델 지식을 덧붙이지 못하게)


def _content_grams(text: str) -> set[str]:
    """'플레이어는', 문장 끝(~한다/~이다) 같은 틀을 빼고 내용만 두 글자 조각으로."""
    t = re.sub(r"^플레이어(는|가|의)?", "", text.strip())
    t = re.sub(r"(한다|이다|있다|없다|했다|된다|않는다|싶어한다|하는 편이다|편이다)\.?$", "", t.strip())
    t = re.sub(r"[\s.,!?~]+", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def grounding(fact: str, player_text: str) -> float:
    """기억이 플레이어의 실제 말에 얼마나 근거하는지 (0~1)."""
    fg = _content_grams(fact)
    pg = {re.sub(r"\s+", "", player_text)[i:i + 2] for i in range(len(re.sub(r"\s+", "", player_text)) - 1)}
    return len(fg & pg) / len(fg) if fg else 0.0


def validate(raw: str, memory: Memory, player_text: str | None = None) -> tuple[list[str], list[int]]:
    """모델의 답을 믿지 않고 검사한다. 형식이 틀리거나 이상한 건 버린다."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [], []
    if not isinstance(data, dict):
        return [], []

    existing_ids = {f.id for f in memory.facts}
    removes = [int(i) for i in data.get("remove", []) if str(i).isdigit() and int(i) in existing_ids]

    adds: list[str] = []
    for text in data.get("add", []):
        if not isinstance(text, str):
            continue
        text = text.strip().strip('"')
        if not text.startswith("플레이어"):
            continue  # 플레이어에 대한 사실이 아님
        if any(w in text for w in NOT_A_FACT):
            continue  # 질문했다는 것 자체는 사실이 아님
        if len(text) > MAX_FACT_LEN or len(text) < 8:
            continue
        if player_text is not None and grounding(text, player_text) < MIN_GROUNDING:
            continue  # 플레이어가 하지 않은 말 (예: 동료의 목적을 플레이어의 일로 착각)
        kept = [f.text for f in memory.facts if f.id not in removes]
        if any(_similar(text, k) for k in kept + adds):
            continue  # 이미 아는 것
        adds.append(text)

    # 지우기는 '새 기억과 같은 주제'일 때만, 한 번에 최대 2개. 새 기억 없이 지우기만 하는 건 막는다.
    by_id = {f.id: f.text for f in memory.facts}
    safe_removes = []
    for rid in removes:
        rg = _content_grams(by_id[rid])
        if any(rg and len(rg & _content_grams(a)) / len(rg) >= 0.2 for a in adds):
            safe_removes.append(rid)
    # 지운 것과 거의 같은 걸 다시 넣는 경우(예: "구울을 싫어한다" → 지우고 → 같은 문장 추가)는 둘 다 취소
    def near_same(a: str, b: str) -> bool:  # 양쪽이 거의 같은 문장 (한쪽이 다른 쪽을 포함하는 것과는 구분)
        ga, gb = _content_grams(a), _content_grams(b)
        return bool(ga and gb) and len(ga & gb) / len(ga | gb) >= 0.8
    same = [a for a in adds if any(near_same(a, by_id[r]) for r in safe_removes)]
    if same:
        adds = [a for a in adds if a not in same]
        safe_removes = [r for r in safe_removes if not any(near_same(by_id[r], a) for a in same)]
    return adds, safe_removes[:MAX_REMOVES]


def _similar(a: str, b: str) -> bool:
    def grams(t: str) -> set[str]:
        t = re.sub(r"\s+|플레이어는", "", t)
        return {t[i:i + 2] for i in range(len(t) - 1)}
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return False
    return len(ga & gb) / min(len(ga), len(gb)) >= 0.7
