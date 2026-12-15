"""
동료가 '먼저 말 걸기'를 결정하는 부분.

게임 사건 기록 파일을 1초마다 읽어서, 동료가 한마디 할 만한 순간을 코드 규칙으로 고른다.
LLM은 "언제 말할지"는 정하지 않고, 여기서 고른 상황에 대해 "무슨 말을 할지"만 정한다.
(작은 모델에게 판단을 덜 맡겨서 엉뚱한 타이밍에 떠드는 걸 막기 위해)

먼저 말 거는 순간:
- fight_over    : 한 장소에서 여러 명을 처치한 전투가 끝났을 때 (마지막 처치 후 15초 조용)
- new_place     : 이번에 처음 간 장소에 도착했을 때
- new_weapon    : 지금까지 한 번도 안 든 무기를 들고 잠시 그대로 쓸 때 (무기 휠 돌리기는 무시)
- power_armor   : 파워아머를 탈 때
- met_someone   : 세계관 지식에 있는 인물(예: 성기사 댄스)과 대화했을 때
"""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# 수다 정도: 쿨다운에 곱하는 값 (None = 먼저 말 걸지 않음)
TALK_LEVELS: dict[str, float | None] = {"끄기": None, "조용": 2.0, "보통": 1.0, "수다": 0.5}

BASE_GLOBAL_COOLDOWN = 90  # 어떤 종류든 먼저 말한 뒤 최소 이만큼(초)은 쉰다
BASE_TYPE_COOLDOWN = {      # 같은 종류는 이만큼(초) 쉰다
    "fight_over": 300,
    "new_place": 60,
    "new_weapon": 30,
    "power_armor": 600,
    "met_someone": 300,
}
FIGHT_MIN_KILLS = 6        # 이만큼 처치해야 '전투'로 본다 (전설적인 적이 있으면 숫자와 상관없이)
FIGHT_QUIET_SECONDS = 40   # 마지막 처치 후 이만큼 조용하면 전투가 끝난 것으로 본다 (교전 중 잠깐 쉬는 틈은 같은 전투로)
WEAPON_SETTLE_SECONDS = 20  # 새 무기를 이만큼 계속 들고 있어야 말한다 (무기 휠 돌리기 무시)
DEFER_SECONDS = 90          # 쉬는 시간이라 바로 못 한 말은 이 시간 안에 기회가 오면 한다
GENERIC_PLACES = {"", "Commonwealth", "커먼웰스"}
RIFLE_WORDS = ("rifle", "소총", "carbine", "카빈")


@dataclass
class Situation:
    kind: str
    description: str          # LLM에게 넘길 상황 설명
    knowledge_query: str = ""  # 세계관 지식을 찾을 검색어
    created: float = 0.0


@dataclass
class Fight:
    location: str
    kills: list[dict] = field(default_factory=list)
    last_time: float = 0.0


class EventWatcher:
    def __init__(self, events_file: Path, known_people: set[str]):
        self.events_file = events_file
        self.known_people = known_people
        self.offset = 0
        self.seen_places: set[str] = set()
        self.seen_weapons: set[str] = set()
        self.current_place = ""
        self.fight: Fight | None = None
        self.pending_weapon: tuple[str, float] | None = None
        self.last_spoken = 0.0
        self.last_by_type: dict[str, float] = {}
        self.deferred: list[Situation] = []  # 쉬는 시간이라 못 한 말
        self._load_history()

    # 이미 있던 기록은 '이미 아는 것'으로만 쓰고, 그것에 대해 말하지는 않는다
    def _load_history(self) -> None:
        try:
            data = self.events_file.read_bytes()
        except OSError:
            return
        self.offset = len(data)
        for line in data.decode("utf-8", errors="ignore").splitlines():
            e = self._parse(line)
            if not e:
                continue
            if e.get("location") not in GENERIC_PLACES and e.get("location"):
                self.seen_places.add(e["location"])
                self.current_place = e["location"]
            if e.get("type") == "equip" and e.get("slot") == "weapon":
                self.seen_weapons.add(e.get("item", ""))

    @staticmethod
    def _parse(line: str) -> dict | None:
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            return None

    def _read_new(self) -> list[dict]:
        try:
            size = self.events_file.stat().st_size
        except OSError:
            return []
        if size < self.offset:  # 기록 파일을 지우고 새로 만든 경우
            self.offset = 0
        if size == self.offset:
            return []
        with self.events_file.open("rb") as f:
            f.seek(self.offset)
            chunk = f.read()
        # 아직 줄 끝까지 안 쓴 마지막 줄은 다음에 읽는다
        last_newline = chunk.rfind(b"\n")
        if last_newline < 0:
            return []
        self.offset += last_newline + 1
        lines = chunk[: last_newline + 1].decode("utf-8", errors="ignore").splitlines()
        return [e for e in (self._parse(l) for l in lines) if e]

    def _can_speak(self, kind: str, factor: float, now: float) -> bool:
        if now - self.last_spoken < BASE_GLOBAL_COOLDOWN * factor:
            return False
        last = self.last_by_type.get(kind, 0.0)
        return now - last >= BASE_TYPE_COOLDOWN.get(kind, 60) * factor

    def mark_spoken(self, kind: str) -> None:
        now = time.time()
        self.last_spoken = now
        self.last_by_type[kind] = now

    def poll(self, talk_factor: float | None) -> Situation | None:
        """새 기록을 읽고, 지금 먼저 말할 상황이 있으면 하나 돌려준다."""
        now = time.time()
        candidates: list[Situation] = []

        for e in self._read_new():
            t = e.get("type")
            loc = e.get("location", "")

            if loc and loc not in GENERIC_PLACES and loc != self.current_place:
                self.current_place = loc
                if loc not in self.seen_places:
                    self.seen_places.add(loc)
                    candidates.append(Situation(
                        "new_place",
                        f"플레이어와 함께 '{loc}'에 처음 도착했다.",
                        knowledge_query=loc,
                    ))

            if t == "kill":
                if not self.fight or self.fight.location != loc:
                    self.fight = Fight(location=loc)
                self.fight.kills.append(e)
                self.fight.last_time = now

            elif t == "equip" and e.get("slot") == "weapon":
                item = e.get("item", "")
                self.pending_weapon = (item, now) if item and item not in self.seen_weapons else None
                self.seen_weapons.add(item)

            elif t == "power_armor_enter":
                candidates.append(Situation(
                    "power_armor",
                    f"플레이어가 {loc or '이곳'}에서 파워아머에 탔다.",
                    knowledge_query="파워아머 핵융합 코어",
                ))

            elif t == "conversation":
                speaker = e.get("speaker", "")
                if any(p in speaker for p in self.known_people):
                    candidates.append(Situation(
                        "met_someone",
                        f"플레이어가 방금 {loc}에서 {speaker}와(과) 대화했다. (대화 내용은 모른다)",
                        knowledge_query=speaker,
                    ))

        # 전투가 끝났는지 (마지막 처치 후 조용해졌는지)
        if self.fight and now - self.fight.last_time >= FIGHT_QUIET_SECONDS:
            fight, self.fight = self.fight, None
            legendary_in = any("전설" in k.get("target", "") or "legendary" in k.get("target", "").lower() for k in fight.kills)
            if len(fight.kills) >= FIGHT_MIN_KILLS or legendary_in:
                targets = Counter(k.get("target", "") for k in fight.kills)
                weapons = Counter(k.get("weapon", "") for k in fight.kills if k.get("weapon"))
                legendary = [k.get("target") for k in fight.kills if "전설" in k.get("target", "") or "legendary" in k.get("target", "").lower()]
                desc = f"방금 {fight.location}에서 전투가 끝났다. 플레이어가 {len(fight.kills)}명을 처치했다."
                desc += " 상대: " + ", ".join(f"{n} {c}명" for n, c in targets.most_common(4)) + "."
                if weapons:
                    desc += f" 주로 쓴 무기: {weapons.most_common(1)[0][0]}."
                if legendary:
                    desc += f" 그중에 {legendary[0]}도 있었다."
                candidates.append(Situation("fight_over", desc, knowledge_query=" ".join(targets)))

        # 새 무기를 잠시 계속 들고 있는지
        if self.pending_weapon and now - self.pending_weapon[1] >= WEAPON_SETTLE_SECONDS:
            item, _ = self.pending_weapon
            self.pending_weapon = None
            is_rifle = any(w in item.lower() for w in RIFLE_WORDS)
            desc = f"플레이어가 처음 보는 무기 '{item}'을(를) 꺼내 들었다."
            if is_rifle:
                desc += " 소총이다. 플레이어는 괜찮은 소총을 찾고 있었다."
            candidates.append(Situation("new_weapon", desc, knowledge_query=item))

        for c in candidates:
            c.created = c.created or now

        if talk_factor is None:
            self.deferred = []
            return None

        # 아까 못 한 말도 다시 후보로 (너무 오래된 건 버린다)
        candidates = [d for d in self.deferred if now - d.created <= DEFER_SECONDS] + candidates
        if not candidates:
            self.deferred = []
            return None

        # 여러 개면 중요한 순서대로 하나만, 나머지는 미뤄 둔다
        priority = ["fight_over", "met_someone", "new_weapon", "power_armor", "new_place"]
        candidates.sort(key=lambda s: (priority.index(s.kind), s.created))
        chosen = next((c for c in candidates if self._can_speak(c.kind, talk_factor, now)), None)
        self.deferred = [c for c in candidates if c is not chosen]
        # 같은 종류가 여러 개 쌓이면 가장 최근 것만 남긴다 (예: 장소를 연달아 옮긴 경우)
        latest: dict[str, Situation] = {}
        for c in self.deferred:
            if c.kind not in latest or c.created >= latest[c.kind].created:
                latest[c.kind] = c
        self.deferred = list(latest.values())
        return chosen


def run_forever(watcher: EventWatcher, get_factor: Callable[[], float | None],
                on_situation: Callable[[Situation], None], is_busy: Callable[[], bool]) -> None:
    """1초마다 확인한다. 플레이어와 대화 중(is_busy)일 때는 말을 끊지 않는다."""
    while True:
        try:
            situation = watcher.poll(get_factor())
            if situation and not is_busy():
                watcher.mark_spoken(situation.kind)
                on_situation(situation)
        except Exception as e:  # 감시가 멈추지 않게
            print(f"[먼저 말 걸기] 오류: {e}")
        time.sleep(1.0)
