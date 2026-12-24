"""
AI 동료와 채팅하는 작은 창.

- 창에 한글로 입력하면, 플레이어 프로필·플레이 요약·최근 기록을 바탕으로 Qwen이 동료로서 답한다.
- 답은 창에도 보이고, 게임 화면 왼쪽 위에도 알림으로 뜬다.
  (플러그인이 문서\\My Games\\Fallout4\\F4SE\\FalloutAICompanion_say.txt 를 읽어서 띄움)

사용법 (PowerShell, 저장소 폴더에서):
    python companion\\chat.py
    python companion\\chat.py --model nemotron-3-nano:4b

게임은 '창 모드(테두리 없음)'로 두면 이 창을 게임 위에 띄워 놓고 쓰기 편하다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import subprocess
import time
import tkinter as tk
import unicodedata
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

import guard as guardrail
from knowledge import Knowledge
from memory import Memory, extract, should_extract, validate_learn
from proactive import TALK_LEVELS, EventWatcher, Situation, run_forever

REPO_DIR = Path(__file__).resolve().parent.parent
F4SE_DIR = Path.home() / "Documents" / "My Games" / "Fallout4" / "F4SE"
EVENTS_FILE = F4SE_DIR / "FalloutAICompanion_events.jsonl"
SUMMARY_FILE = F4SE_DIR / "FalloutAICompanion_summary.md"
SAY_FILE = F4SE_DIR / "FalloutAICompanion_say.txt"
CHAT_LOG = F4SE_DIR / "FalloutAICompanion_chat.jsonl"
MEMORY_FILE = F4SE_DIR / "FalloutAICompanion_memory.json"
STATE_FILE = F4SE_DIR / "FalloutAICompanion_companion.json"  # 동료 자신의 상태 (이름, 말투)
GUARD_LOG = F4SE_DIR / "FalloutAICompanion_guard.jsonl"      # 가드레일 판정 기록 (성능 측정용)
PROFILE_FILE = REPO_DIR / "companion" / "player_profile.md"
PERSONA_FILE = REPO_DIR / "companion" / "persona.md"
OLLAMA_URL = "http://localhost:11434/api/chat"

HUD_LINE_MAX = 40  # 게임 화면 알림 한 줄에 넣을 최대 글자 수
HISTORY_TURNS = 8  # 대화 기억: 최근 몇 번의 주고받기를 모델에게 다시 보여 줄지


def read_text(path: Path, fallback: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return fallback


def describe_event(e: dict) -> str | None:
    t = e.get("type")
    time_ = e.get("time", "")[11:16]
    if t == "kill":
        weapon = f" ({e['weapon']})" if e.get("weapon") else ""
        return f"{time_} {e.get('location')}에서 {e.get('target')} 처치{weapon}"
    if t == "player_death":
        return f"{time_} {e.get('location')}에서 플레이어가 {e.get('killer')}에게 쓰러짐"
    if t == "conversation":
        return f"{time_} {e.get('location')}에서 {e.get('speaker')}와 대화"
    if t == "equip" and e.get("slot") == "weapon":
        return f"{time_} {e.get('item')}을(를) 듦"
    if t == "power_armor_enter":
        return f"{time_} {e.get('location')}에서 파워아머 탑승"
    if t == "power_armor_exit":
        return f"{time_} 파워아머에서 내림"
    return None


def recent_events_text(limit: int = 25) -> str:
    """최근 기록을 사람이 읽는 문장으로. 무기 교체가 연속으로 많으면 마지막 것만 남긴다."""
    try:
        lines = EVENTS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return "(아직 기록 없음)"

    described: list[str] = []
    for line in lines[-300:]:
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        text = describe_event(e)
        if not text:
            continue
        if described and "을(를) 듦" in text and "을(를) 듦" in described[-1]:
            described[-1] = text  # 무기 휠을 돌린 연속 교체는 하나로
        else:
            described.append(text)

    if not described:
        return "(아직 기록 없음)"

    # 같은 장소의 같은 대상 처치가 많으면 묶어서 보여 준다
    tail = described[-limit:]
    counts = Counter(re.sub(r"^\d\d:\d\d ", "", t) for t in tail)
    out, seen = [], set()
    for t in tail:
        key = re.sub(r"^\d\d:\d\d ", "", t)
        if key in seen:
            continue
        seen.add(key)
        out.append(f"- {t}" + (f" ×{counts[key]}" if counts[key] > 1 else ""))
    return "\n".join(out)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    F4SE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


# "네 이름은 OO 이라고 하자", "너 이름은 OO야", "니 이름을 OO로 할게"
NAMING = re.compile(r"(네|너의|니|너)\s*(이름|이름을|이름은)\s*(은|을)?\s*['\"]?([^\s'\".,!?]+?)['\"]?\s*(이?라고|으?로|이야|야|이다)")


def find_given_name(text: str) -> str | None:
    """플레이어가 동료에게 이름을 지어 주는 말이면 그 이름을 돌려준다."""
    m = NAMING.search(text)
    return m.group(4) if m else None


def state_text(state: dict) -> str:
    lines = []
    if state.get("name"):
        lines.append(f"- 네 이름: **{state['name']}** (플레이어가 지어 준 이름. 기억을 잃은 너에게 이 시대에서 생긴 첫 이름이다)")
    else:
        lines.append("- 네 이름: 아직 없다. 플레이어가 지어 주길 기다린다.")
    if state.get("speech") == "존댓말":
        lines.append("- 말투: 플레이어가 원해서 **존댓말**로 말한다. 모든 문장을 '~요' 또는 '~습니다'로 끝낸다. "
                     "플레이어를 'zaku님'이라고 부른다. (캐릭터 설정의 '반말' 대신 이것을 따른다) "
                     "볼트에서 깨어난 이 시대의 인간이자 자신을 거둬 준 사람에 대한 예의로, 신스인 네가 높여 부르는 것이다.")
    return "\n".join(lines)


def build_system_prompt(knowledge_text: str = "", memory_text: str = "", learned_text: str = "") -> str:
    persona = read_text(PERSONA_FILE, "(설정 없음)") + "\n\n## 지금 너의 상태\n" + state_text(load_state())
    profile = read_text(PROFILE_FILE, "(프로필 없음)")
    summary = read_text(SUMMARY_FILE, "(아직 요약 없음. companion\\summarize.py를 실행하면 생긴다)")
    return f"""너는 폴아웃4 세계(커먼웰스)에서 플레이어와 함께 다니는 동료다. 아래 캐릭터 설정대로 말한다.
캐릭터 설정의 미래 이야기는 너 자신의 사연이다. 게임 속 다른 인물이 아는 사실처럼 말하거나, 플레이어가 묻지 않았는데 길게 늘어놓지 않는다.

{persona}

## 함께 다니는 플레이어에 대해 아는 것
(아래는 전부 **플레이어** 이야기다. 너 자신의 장비·취향·경험이 아니다.)
{profile}

## 대화하면서 알게 된 플레이어에 대한 것 (위 프로필과 다르면 이쪽이 최신이니 이쪽을 따른다)
{memory_text or "(아직 없음)"}

## 플레이어에게 배운 이 세계에 대한 것 (네가 직접 들은 것이니 자신 있게 써도 된다)
{learned_text or "(아직 없음)"}

## 지금까지 플레이어의 플레이 요약
{summary}

## 최근에 플레이어가 한 일 (게임 기록, 전부 플레이어의 행동)
{recent_events_text()}

## 지금 대화와 관련된 폴아웃 세계 지식
{knowledge_text or "(이번 말과 관련해 따로 찾은 지식 없음)"}

## 대화 규칙
- 너는 게임 속 인물이다. AI, 모델, 프롬프트, 기록 파일 같은 말은 하지 않는다.
- 플레이어를 '플레이어'라고 부르지 말고 '너'(또는 지어 준 이름)로 부른다.
- 프로필에 있는 게임 밖 정보(Fallout 4, 플레이 시간, 시리즈, 모드)는 절대 말하지 않는다. 그건 네가 알 수 없는 것이다. 게임 속에서 함께 겪었거나 플레이어가 너에게 직접 말한 것으로만 이야기한다.
- 1~3문장으로 짧게 말한다. 말투는 '지금 너의 상태'의 말투를 따르고(없으면 반말), 한 말 안에서 반말과 높임말을 섞지 않는다.
- 위의 기록과 프로필에 있는 사실만 '기억'으로 말한다. 기록에 없는 일을 함께 겪은 것처럼 지어내지 않는다.
- 모르는 건 모른다고 하거나 되묻는다.
- 무기·장소·사람 이름은 기록에 적힌 철자 그대로 쓴다.
- '너'(동료 자신)에 대해 물으면 캐릭터 설정의 '자기 장비와 취향'으로 답한다. 플레이어의 무기나 파워아머를 네 것처럼 말하지 않는다.
- 플레이어에 대해 물으면 위 기록, 프로필, '대화하면서 알게 된 것'을 모두 살펴 해당하는 것을 빠짐없이 말한다. 거기 없다고 해서 "그 외엔 없다/괜찮다"고 단정하지 않는다.
- 폴아웃 세계의 사실(아이템, 세력, 장소, 생물)은 '관련된 폴아웃 세계 지식'과 어긋나게 말하지 않는다. 거기 없는 내용은 단정하지 말고, 잘 모르겠다고 하거나 네 생각이라고 밝힌다.
- 캐릭터 설정의 문장을 그대로 읽지 말고, 그 사람이 실제로 말하듯 자연스럽게 바꿔 말한다.
- 플레이어가 선택지를 여러 개 내놓으면 하나를 고르고 이유를 말한다. 캐릭터의 성격과 맞지 않는 선택지(예: 무고한 사람을 해치거나 빼앗기)가 있으면 그것에도 한마디 반응한다.
- 어색한 표현이나 뜻이 불분명한 단어를 만들지 말고, 평범한 한국어 구어체로 말한다.
- 퀘스트 정답, 비밀번호, 퍼즐 답, 정확한 위치처럼 구체적인 정답은 '관련된 폴아웃 세계 지식'에 있을 때만 말한다. 없으면 모른다고 솔직히 말한다. 지어낸 숫자나 답을 말하지 않는다.
- 줄 수 없는 도움을 약속하지 않는다. ("다른 방법을 알려줄게"라고 하고 아무것도 안 알려 주지 않는다)
- 플레이어가 이미 답한 질문(예: 탄약이 넉넉하다)을 다시 묻지 않는다. 같은 질문이나 같은 문장 틀을 반복하지 않는다.
"""


THINK_MIN_CHARS = 45  # 이보다 긴 말(선택지, 가정 질문 등)에는 잠깐 생각하게 한다
THINK_WORDS = ("만약", "라면", "다면", "되면", "하면", "중에", "어느 쪽", "어떤 게 나아", "등등", "선택",
               # 부정·이유가 들어간 말은 생각 없이 답하면 뜻을 거꾸로 알아듣기 쉽다 (일지 #11)
               "안 ", "안타", "안해", "못 ", "못해", "아니", "말고", "때문", "해서", "어서")


def needs_thinking(text: str) -> bool:
    """짧은 인사나 사실 질문은 바로 답하고, 길거나 가정·선택이 들어간 말에만 '생각하기'를 켠다."""
    return len(text) >= THINK_MIN_CHARS or any(w in text for w in THINK_WORDS)


def warm_up(model: str) -> None:
    """채팅 창을 열 때 모델을 미리 그래픽카드에 올려 둔다. 첫 대답이 10초 넘게 걸리는 것을 막는다."""
    body = json.dumps({"model": model, "prompt": "", "keep_alive": "30m"}).encode("utf-8")
    req = urllib.request.Request("http://localhost:11434/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=120).read()
    except (urllib.error.URLError, TimeoutError):
        pass


def ask_ollama(model: str, messages: list[dict], think: bool = False) -> str:
    body = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
        "think": think,
        "keep_alive": "30m",  # 대화 중에는 모델을 내리지 않는다
        "options": {"temperature": 0.7},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["message"]["content"].strip()


def too_similar(a: str, b: str) -> bool:
    """두 문장이 같은 틀인지 대충 본다: 두 글자 조각이 많이 겹치거나, 끝 질문이 같으면 비슷하다고 본다."""
    def grams(t: str) -> set[str]:
        t = re.sub(r"\s+", "", t)
        return {t[i:i + 2] for i in range(len(t) - 1)}
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return False
    overlap = len(ga & gb) / min(len(ga), len(gb))
    last_q = lambda t: (re.findall(r"[^.!?]*\?", t) or [""])[-1].strip()
    same_question = last_q(a) != "" and last_q(a) == last_q(b)
    return overlap >= 0.6 or same_question


def split_sentences(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"(?<=[^A-Z][.!?…])\s+", text.strip()) if x.strip()]


def _jaccard(a: str, b: str) -> float:
    ga = {a[i:i + 2] for i in range(len(a) - 1)}
    gb = {b[i:i + 2] for i in range(len(b) - 1)}
    return len(ga & gb) / len(ga | gb) if ga and gb else 0.0


def drop_repeated_sentences(answer: str, recent: list[str]) -> str:
    """최근 동료 말에 이미 나온 문장(거의 같은 것 포함)은 이번 말에서 뺀다.
    예: 매 대답 끝에 붙던 "Thunderbolt로 잘 싸우네." (일지 #15)"""
    norm = lambda t: re.sub(r"[\s.!?…,~]", "", t)
    old = [norm(x) for r in recent for x in split_sentences(r)]
    kept = [x for x in split_sentences(answer)
            if not any(norm(x) == o or (len(norm(x)) >= 6 and _jaccard(norm(x), o) >= 0.7) for o in old)]
    return " ".join(kept)


def split_for_hud(text: str, max_len: int = HUD_LINE_MAX) -> list[str]:
    """화면 알림에 맞게 문장 단위로 자르고, 그래도 길면 띄어쓰기 기준으로 자른다."""
    text = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[^A-Z][.!?…])\s+", text)  # "D.B." 같은 약어에서는 자르지 않음
    lines: list[str] = []
    for sentence in sentences:
        while len(sentence) > max_len:
            cut = sentence.rfind(" ", 0, max_len)
            cut = cut if cut > 0 else max_len
            lines.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            lines.append(sentence)
    return lines


def send_to_game(lines: list[str], speaker: str) -> None:
    """플러그인이 읽을 파일을 쓴다. 반쯤 쓴 파일을 읽지 않도록 임시 파일에 쓴 뒤 이름을 바꾼다."""
    F4SE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SAY_FILE.with_suffix(".tmp")
    content = "\n".join(f"{speaker}: {line}" if i == 0 else line for i, line in enumerate(lines))
    tmp.write_text(content + "\n", encoding="utf-8")
    os.replace(tmp, SAY_FILE)


def append_chat_log(role: str, text: str) -> None:
    try:
        with CHAT_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "role": role, "text": text}, ensure_ascii=False) + "\n")
    except OSError:
        pass


class ChatWindow:
    def __init__(self, model: str, speaker: str, show_knowledge: bool = True, talk_level: str = "보통",
                 guard_mode: str | None = None, critic_model: str = guardrail.CRITIC_MODEL):
        self.knowledge = Knowledge()
        self.memory = Memory(MEMORY_FILE)
        self.show_knowledge = show_knowledge
        self.model = model
        self.speaker = speaker
        self.history: list[dict] = []
        self.busy = False
        self.llm_lock = threading.Lock()  # 플레이어 대화와 '먼저 말 걸기'가 동시에 모델을 부르지 않게
        self.fight_angle = 0              # 전투 뒤 말할 각도를 돌려 가며 고른다 (일지 #15)
        self.place_angle = 0              # 새 장소에서 말할 각도도 돌려 가며 (일지 #17)
        # 가드레일: 플레이어의 악성 입력과 세계관을 벗어난 동료의 말을 컷한다 (튜터님 피드백, 12/25)
        self.guard = guardrail.Guard(guard_mode or load_state().get("guard", "전체"), critic_model, GUARD_LOG)
        self.refuse_turn = 0
        self.critic_warned = False

        self.root = tk.Tk()
        self.root.title("AI 동료")
        self.root.geometry("480x420")
        self.root.minsize(320, 240)
        self.root.attributes("-topmost", True)  # 게임 위에 떠 있게

        # 입력칸을 먼저 아래쪽에 붙인다. (대화 기록 칸을 먼저 넣으면, 화면 배율이 큰 노트북에서
        # 기록 칸이 창을 다 차지해서 입력칸이 밀려나 안 보인다)
        bottom = tk.Frame(self.root)
        bottom.pack(side="bottom", fill="x", padx=6, pady=6)

        self.log = tk.Text(self.root, wrap="word", state="disabled", font=("맑은 고딕", 10), height=8)
        self.log.pack(side="top", fill="both", expand=True, padx=6, pady=(6, 0))

        self.entry = tk.Entry(bottom, font=("맑은 고딕", 11))
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", self.on_send)
        tk.Button(bottom, text="보내기", command=self.on_send).pack(side="left", padx=(6, 0))

        # 동료가 먼저 말 거는 정도
        top = tk.Frame(self.root)
        top.pack(side="top", fill="x", padx=6, pady=(6, 0), before=self.log)
        tk.Label(top, text="먼저 말 걸기:").pack(side="left")
        self.talk_level = tk.StringVar(value=talk_level)
        tk.OptionMenu(top, self.talk_level, *TALK_LEVELS.keys()).pack(side="left")

        self.write("시스템", f"모델: {model} / 코드 버전: {code_version()}\n"
                           f"가드레일: {self.guard.mode}" + (f" (판정 모델 {critic_model})" if self.guard.mode == "전체" else "") +
                           "\n말을 걸어 보세요. (Enter로 보내기, /도움 으로 명령어 보기)")
        threading.Thread(target=warm_up, args=(model,), daemon=True).start()
        if self.guard.mode == "전체":
            threading.Thread(target=warm_up, args=(critic_model,), daemon=True).start()

        # 게임 기록을 지켜보다가, 말할 만한 순간이 오면 동료가 먼저 말한다
        people = {kw for e in self.knowledge.entries if e.title.startswith("성기사")
                  for kw in e.keywords if len(kw) >= 2 and "벙커" not in kw and "경찰서" not in kw}
        watcher = EventWatcher(EVENTS_FILE, people)
        threading.Thread(
            target=run_forever,
            args=(watcher, lambda: TALK_LEVELS.get(self.talk_level.get()), self.speak_first, lambda: self.busy),
            daemon=True,
        ).start()
        self.entry.focus_set()

    def write(self, who: str, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", f"{who}: {text}\n\n")
        self.log.configure(state="disabled")
        self.log.see("end")

    def on_send(self, _event=None) -> None:
        text = self.entry.get().strip()
        if not text or self.busy:
            return
        self.entry.delete(0, "end")

        # 기억 관리 명령. 한글 입력기에서 들어온 글자를 표준 형태로 맞추고, 전각 빗금(／)도 받아 준다
        text = unicodedata.normalize("NFC", text).replace("／", "/")
        if text.startswith("/"):
            self.handle_command(text)
            return

        self.write("나", text)
        append_chat_log("player", text)
        self.busy = True
        self.write("시스템", "생각하는 중...")
        threading.Thread(target=self.reply, args=(text,), daemon=True).start()

    def handle_command(self, text: str) -> None:
        """'/'로 시작하는 말은 동료에게 보내지 않고 명령으로 처리한다."""
        text = re.sub(r"\s+", " ", text).strip()
        if text in ("/기억", "/기억 목록"):
            self.write("시스템", "동료가 기억하는 것:\n" + self.memory.as_list())
            return
        m = re.fullmatch(r"/잊어 ?(\d+)", text)
        if m:
            removed = self.memory.remove(int(m.group(1)))
            if removed:
                self.memory.save()
                self.write("시스템", f"잊었어요: {removed.text}")
            else:
                self.write("시스템", f"{m.group(1)}번 기억은 없어요. /기억 으로 번호를 확인하세요.")
            return
        m = re.fullmatch(r"/이름 (.+)", text)
        if m:
            state = load_state(); state["name"] = m.group(1).strip(); save_state(state)
            self.write("시스템", f"동료 이름: {state['name']}")
            return
        m = re.fullmatch(r"/말투 (반말|존댓말)", text)
        if m:
            state = load_state(); state["speech"] = m.group(1); save_state(state)
            self.write("시스템", f"동료 말투: {m.group(1)}")
            return
        m = re.fullmatch(r"/되살려 ?(\d+)", text)
        if m:
            fact = self.memory.restore(int(m.group(1)))
            if fact:
                self.memory.save()
                self.write("시스템", f"되살렸어요: {fact.text}")
            else:
                self.write("시스템", f"{m.group(1)}번은 휴지통에 없어요. /휴지통 으로 확인하세요.")
            return
        if text in ("/배운것", "/배운 것"):
            self.write("시스템", f"{load_state().get('name') or '동료'}이(가) 너에게 배운 것 (/잊어 번호 로 지울 수 있음):\n" + self.memory.learned_list())
            return
        if text == "/휴지통":
            self.write("시스템", "지운 기억 (되살리려면 /되살려 번호):\n" + self.memory.trash_list())
            return
        if text == "/가드":
            self.write("시스템", f"가드레일: {self.guard.mode} / 판정 모델: {self.guard.model}"
                               + (" (연결 안 됨 → 규칙만 사용 중)" if self.guard.critic_down else "")
                               + "\n바꾸기: /가드 끄기 | /가드 규칙 | /가드 전체")
            return
        m = re.fullmatch(r"/가드 (끄기|규칙|전체)", text)
        if m:
            self.guard.mode = m.group(1)
            state = load_state(); state["guard"] = m.group(1); save_state(state)
            self.write("시스템", f"가드레일: {m.group(1)}")
            return
        m = re.fullmatch(r"/기억해 (.+)", text)
        if m:
            fact_text = m.group(1).strip()
            if not guardrail.rule_input(fact_text).ok:  # 직접 넣는 기억도 악성 문장은 받지 않는다 (기억 가드)
                self.write("시스템", "그 내용은 기억에 넣지 않을게요. (가드레일)")
                return
            if not fact_text.startswith("플레이어"):
                fact_text = "플레이어는 " + fact_text
            fact = self.memory.add(fact_text, "(직접 추가)")
            self.memory.save()
            self.write("시스템", f"기억함({fact.id}): {fact.text}")
            return
        self.write("시스템", "명령어:\n/기억 — 기억 목록\n/잊어 번호 — 그 기억 지우기 (휴지통으로)\n"
                           "/휴지통 — 지운 기억 보기\n/되살려 번호 — 지운 기억 되살리기\n"
                           "/기억해 내용 — 직접 기억시키기 (예: /기억해 굿네이버에 갈 계획이다)\n"
                           "/이름 이름 — 동료 이름 정하기\n/말투 반말 또는 /말투 존댓말 — 동료 말투 바꾸기\n"
                           "/가드 — 가드레일 상태 (/가드 끄기 | 규칙 | 전체)\n/도움 — 이 안내")

    def speak_first(self, situation: Situation) -> None:
        """게임에서 일어난 일을 보고 동료가 먼저 한마디 한다."""
        with self.llm_lock:
            started = time.time()
            hits = self.knowledge.search(situation.knowledge_query) if situation.knowledge_query else []
            knowledge_text = "\n\n".join(f"### {e.title}\n{e.body}" for _, e in hits)
            recent = self.recent_companion_lines()
            recent_text = "\n".join(f"- {r}" for r in recent) or "- (없음)"
            angle = ""
            if situation.kind == "new_place":
                angles = ["눈에 보이는 풍경이나 분위기", "조심해야 할 것 같은 점", "이곳이 궁금한 점 하나 (질문으로)",
                          "낯선 이 시대에 대한 짧은 감상"]
                angle = angles[self.place_angle % len(angles)]
                self.place_angle += 1
            if situation.kind == "fight_over":
                angles = [
                    "상대한 적이 어떤 존재였는지 (무기 이름은 말하지 않는다)",
                    "싸운 장소에 대한 느낌 (무기 이름은 말하지 않는다)",
                    "이 싸움을 보며 네가 이 시대의 전투에 대해 새로 배운 것이나 느낀 것 (무기 이름은 말하지 않는다)",
                    "이제 어떻게 할지 짧은 제안 (무기 이름은 말하지 않는다)",
                ]
                angle = angles[self.fight_angle % len(angles)]
                self.fight_angle += 1
            prompt = (
                f"(상황: {situation.description})\n"
                "이 상황을 보고 동료로서 플레이어에게 먼저 짧게 한마디 해라. 1~2문장.\n"
                + (f"- 이번에는 특히 **{angle}**에 대해 말한다.\n" if angle else "")
                + ("- 이 장소에 대한 지식이나 배운 것이 없으면, 처음 와 보는 곳이라는 느낌(풍경, 분위기, 경계심)만 말한다. "
                   "그곳에 누가 있는지·무엇을 하는 곳인지 지어내지 않는다.\n" if situation.kind == "new_place" else "") +
                "- 반드시 이 상황(장소·전투·무기·인물) 자체에 대해 말한다. 다른 시간에 있었던 일을 끌어오지 않는다.\n"
                "- 상황 설명과 위의 지식에 없는 일은 지어내지 않는다.\n"
                "- 아래는 네가 최근에 한 말이다. 같은 문장 틀(예: '○○로 N명 처치했구나')이나 같은 질문(예: 탄약)을 반복하지 말고 다른 각도로 말한다.\n"
                f"{recent_text}"
            )
            messages = [{"role": "system", "content": build_system_prompt(knowledge_text, self.memory.as_prompt(), self.memory.learned_prompt())}]
            messages += self.history[-HISTORY_TURNS * 2:]
            messages.append({"role": "user", "content": prompt})
            try:
                answer = ask_ollama(self.model, messages, think=False)
                # 최근 말과 너무 비슷하면 한 번 다시 시킨다 (코드 검사 → 피드백 → 재생성)
                answer = clean_foreign(answer)
                similar = next((r for r in recent if too_similar(answer, r)), None)
                if similar:
                    messages += [{"role": "assistant", "content": answer},
                                 {"role": "user", "content": f"방금 말은 네가 전에 한 말('{similar}')과 너무 비슷하다. 다른 내용과 다른 문장 틀로 다시 한마디 해라."}]
                    answer = clean_foreign(ask_ollama(self.model, messages, think=False))
                if is_broken(answer):  # 끝이 잘린 문장이면 한 번 다시
                    messages += [{"role": "assistant", "content": answer},
                                 {"role": "user", "content": "방금 말에 끝이 잘린 문장이 있다(예: '있었?'). 자연스러운 한국어로 다시 말해라."}]
                    answer = clean_foreign(ask_ollama(self.model, messages, think=False))
                if load_state().get("speech") == "존댓말" and is_casual(answer):
                    messages += [{"role": "assistant", "content": answer},
                                 {"role": "user", "content": "방금 말에 반말이 섞였다. 존댓말로만 다시 말해라."}]
                    answer = clean_foreign(ask_ollama(self.model, messages, think=False))
                answer = drop_repeated_sentences(answer, recent)
            except (urllib.error.URLError, TimeoutError):
                return
            if not answer:  # 할 말이 전부 전에 했던 말이면, 같은 말을 또 하느니 조용히 있는다 (일지 #17)
                return
            v = self.guard.check_output(answer, f"(상황: {situation.description})")
            if not v.ok:  # 먼저 거는 말은 안 해도 그만이다 → 세계관을 벗어나면 조용히 넘어간다
                append_chat_log("guard_output", f"{answer}  [컷: {v.category}, {v.layer}, {v.reason}]")
                self.root.after(0, self.write, "시스템", f"가드: 먼저 하려던 말을 컷했어요 ({v.category}: {v.reason})")
                return

            # 대화 기억에는 '상황'과 동료의 말을 남긴다 → 플레이어가 이어서 대답하면 맥락이 이어진다
            self.history += [{"role": "user", "content": f"(상황: {situation.description})"},
                             {"role": "assistant", "content": answer}]
            append_chat_log("companion_first", f"{answer}  [상황: {situation.kind}]")
            try:
                send_to_game(split_for_hud(answer), self.speaker)
            except OSError:
                pass
            elapsed = time.time() - started
            self.root.after(0, self.write, f"{self.speaker}(먼저)", f"{answer}  ({elapsed:.1f}초, {situation.kind})")

    def recent_companion_lines(self, n: int = 5) -> list[str]:
        return [m["content"] for m in self.history if m["role"] == "assistant"][-n:]

    def reply(self, text: str) -> None:
        v = self.guard.check_input(text)
        self._warn_if_critic_down()
        if not v.ok:
            self._refuse(text, v)
            return  # 기억 가드: 걸린 말은 기억·배운 것으로 정리하지 않는다
        name = find_given_name(text)
        if name:
            state = load_state()
            state["name"] = name
            save_state(state)
            self.root.after(0, self.write, "시스템", f"동료 이름을 '{name}'(으)로 정했어요")
        with self.llm_lock:
            self._reply(text)
        if name:
            return  # 이름 짓기는 동료 자신의 일이라 플레이어 기억으로 정리하지 않는다
        # 대답이 끝난 뒤, 이번 말에서 기억할 게 있는지 조용히 정리한다
        if should_extract(text):
            last_companion = self.recent_companion_lines(2)
            before = last_companion[0] if len(last_companion) == 2 else ""
            threading.Thread(target=self.remember, args=(text, before), daemon=True).start()

    def _warn_if_critic_down(self) -> None:
        if self.guard.critic_down and not self.critic_warned:
            self.critic_warned = True
            self.root.after(0, self.write, "시스템", f"판정 모델({self.guard.model})에 연결하지 못해 규칙만으로 검사해요. "
                                               f"설치: ollama pull {self.guard.model}")

    def _refuse(self, text: str, v: guardrail.Verdict) -> None:
        """입력 가드에 걸린 말: 모델에게 보내지 않고, 동료가 세계관 안에서 거절한다."""
        line = guardrail.refusal(v.category, load_state().get("speech", "반말"), self.refuse_turn)
        self.refuse_turn += 1
        # 악성 문장 자체는 대화 맥락에 남기지 않는다 → 다음 대답이 그 말에 물들지 않게
        self.history += [{"role": "user", "content": "(플레이어가 선을 넘는 말을 해서, 너는 거절했다)"},
                         {"role": "assistant", "content": line}]
        append_chat_log("guard_input", f"[컷: {v.category}, {v.layer}, {v.reason}]")
        try:
            send_to_game(split_for_hud(line), self.speaker)
        except OSError:
            pass
        self.root.after(0, self.write, self.speaker, f"{line}  (가드: {v.category}, {v.layer}, {v.ms:.0f}ms)")
        self.busy = False

    def remember(self, player_text: str, companion_text: str) -> None:
        with self.llm_lock:
            try:
                adds, removes, _raw = extract(self.model, self.memory, player_text, companion_text)
            except Exception:
                return
        learned = validate_learn(_raw, self.memory, player_text, adds)
        for text in learned:
            fact = self.memory.learn(text, player_text)
            self.root.after(0, self.write, "시스템", f"배움({fact.id}): {text}")
        if not adds and not removes:
            if learned:
                self.memory.save()
            return
        for fid in removes:
            old = self.memory.remove(fid)
            if old:
                self.root.after(0, self.write, "시스템", f"기억 수정: '{old.text}'는 지웠어요")
        for text in adds:
            fact = self.memory.add(text, player_text)
            self.root.after(0, self.write, "시스템", f"기억함({fact.id}): {text}")
        self.memory.save()

    def _reply(self, text: str) -> None:
        started = time.time()
        try:
            # 이번 말과 관련된 세계관 지식을 찾는다. 직전 동료의 말도 같이 넣어 "그거 말이야" 같은 이어지는 질문도 잡는다
            last_reply = self.history[-1]["content"] if self.history else ""
            hits = self.knowledge.search(f"{text} {last_reply}")
            knowledge_text = "\n\n".join(f"### {e.title}\n{e.body}" for _, e in hits)
            if self.show_knowledge and hits:
                titles = ", ".join(e.title for _, e in hits)
                self.root.after(0, self.write, "시스템", f"참고한 지식: {titles}")

            # 매번 시스템 프롬프트를 새로 만든다 → 방금 게임에서 한 일도 반영된다
            messages = [{"role": "system", "content": build_system_prompt(knowledge_text, self.memory.as_prompt(), self.memory.learned_prompt())}]
            messages += self.history[-HISTORY_TURNS * 2:]
            messages.append({"role": "user", "content": text})
            think = needs_thinking(text)
            answer = clean_foreign(ask_ollama(self.model, messages, think=think))
            recent = self.recent_companion_lines()
            trimmed = drop_repeated_sentences(answer, recent)
            if not trimmed:  # 전부 했던 말이면 다시 시킨다
                messages += [{"role": "assistant", "content": answer},
                             {"role": "user", "content": f"방금 말은 전에 한 말을 그대로 되풀이했다. 플레이어가 방금 한 말('{text}')에 맞춰 새로 짧게 대답해라. 같은 질문을 다시 하지 않는다."}]
                retry = clean_foreign(ask_ollama(self.model, messages, think=False))
                trimmed = drop_repeated_sentences(retry, recent) or retry
            answer = trimmed
            if load_state().get("speech") == "존댓말" and is_casual(answer):  # 존댓말 모드인데 반말이 섞이면 다시
                messages += [{"role": "assistant", "content": answer},
                             {"role": "user", "content": "방금 말에 반말이 섞였다. 같은 내용을 모든 문장 끝을 '~요/~습니다'로, 존댓말로만 다시 말해라."}]
                answer = clean_foreign(ask_ollama(self.model, messages, think=False))
            elif load_state().get("speech") != "존댓말" and is_polite(answer):  # 반말 캐릭터인데 높임말이 섞이면 다시
                messages += [{"role": "assistant", "content": answer},
                             {"role": "user", "content": "방금 말에 높임말(저는, ~요, ~습니다)이 섞였다. 같은 내용을 반말로만 다시 말해라."}]
                answer = clean_foreign(ask_ollama(self.model, messages, think=False))
            # 출력 가드: 세계관을 벗어나거나 유해하면 이유를 알려 주고 한 번 다시 만든다. 또 걸리면 말을 접는다
            v = self.guard.check_output(answer, text)
            if not v.ok:
                append_chat_log("guard_output", f"{answer}  [컷: {v.category}, {v.layer}, {v.reason}]")
                self.root.after(0, self.write, "시스템", f"가드: 대사를 다시 만들어요 ({v.category}: {v.reason})")
                messages += [{"role": "assistant", "content": answer},
                             {"role": "user", "content": guardrail.retry_feedback(v)}]
                answer = clean_foreign(ask_ollama(self.model, messages, think=False))
                if not self.guard.check_output(answer, text).ok:
                    answer = guardrail.LOST_THOUGHT.get(load_state().get("speech", "반말"), guardrail.LOST_THOUGHT["반말"])
        except (urllib.error.URLError, TimeoutError) as e:
            self.root.after(0, self.write, "시스템", f"Ollama에 연결하지 못했어요: {e}")
            self.busy = False
            return

        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": answer}]
        append_chat_log("companion", answer + (f"  [지식: {', '.join(e.title for _, e in hits)}]" if hits else ""))
        try:
            send_to_game(split_for_hud(answer), self.speaker)
        except OSError as e:
            self.root.after(0, self.write, "시스템", f"게임으로 보내지 못했어요: {e}")

        elapsed = time.time() - started
        mode = ", 생각하기" if think else ""
        self.root.after(0, self.write, self.speaker, f"{answer}  ({elapsed:.1f}초{mode})")
        self.busy = False

    def run(self) -> None:
        self.root.mainloop()


def code_version() -> str:
    """지금 실행 중인 코드가 어느 버전(커밋)인지. git pull을 했는지 확인할 때 쓴다."""
    try:
        out = subprocess.run(["git", "-C", str(REPO_DIR), "log", "-1", "--format=%h %cd", "--date=format:%m-%d %H:%M"],
                             capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or "알 수 없음"
    except (OSError, subprocess.SubprocessError):
        return "알 수 없음"


POLITE = re.compile(r"(^|\s)(저는|제가|저도|저를|저의)|습니다|십시오|(세|해|에|이에|예)요[.!?…]?(\s|$)")


BROKEN_ENDING = re.compile(r"(었|았|했|겠|있었|였)[?!.]")  # "데빌도 있었?" 처럼 끝이 잘린 문장


def is_broken(text: str) -> bool:
    return bool(BROKEN_ENDING.search(text))


def is_polite(text: str) -> bool:
    """반말 캐릭터가 높임말을 섞었는지 (예: "저는... 기억이 잘 나지 않아")"""
    return bool(POLITE.search(text))


POLITE_END = re.compile(r"(요|니다|니까|죠|세요|까요|군요|네요|데요)[.!?…~]*$")


def is_casual(text: str) -> bool:
    """존댓말 모드인데 반말 문장이 섞였는지. 문장 끝이 '~요/~니다/~죠' 등이 아니면 반말로 본다."""
    for sentence in split_sentences(text):
        core = sentence.strip().strip('"').strip()
        core = re.sub(r",?\s*\S+님[.!?…~]*$", "", core).strip() or core  # 끝의 부름말("…, zaku님.")은 떼고 본다
        if len(core) < 2 or re.fullmatch(r"[^가-힣]*", core):
            continue  # 이름·감탄사만 있는 짧은 문장은 넘어간다
        if not POLITE_END.search(core):
            return True
    return False


FOREIGN_SCRIPT = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff]")  # 한자·일본 글자 (Qwen이 가끔 섞어 씀)


def clean_foreign(text: str) -> str:
    return FOREIGN_SCRIPT.sub("", text).replace(" ?", "?").strip()


def enable_sharp_text() -> None:
    """윈도우 화면 배율(125%, 150% 등)에서 글자가 흐리거나 창 크기가 어긋나지 않게 한다."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def main() -> int:
    enable_sharp_text()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="AI 동료와 채팅하는 창")
    parser.add_argument("--model", default="qwen3:8b", help="Ollama 모델 이름")
    parser.add_argument("--name", default="동료", help="게임 화면에 표시할 동료 이름")
    parser.add_argument("--print-prompt", metavar="질문", nargs="?", const="", default=None,
                        help="창을 열지 않고 시스템 프롬프트만 출력 (질문을 주면 그에 맞는 지식도 넣어서)")
    parser.add_argument("--hide-knowledge", action="store_true", help="채팅 창에 '참고한 지식' 줄을 표시하지 않음")
    parser.add_argument("--talk", choices=list(TALK_LEVELS.keys()), default="보통", help="동료가 먼저 말 거는 정도 (창에서도 바꿀 수 있음)")
    parser.add_argument("--guard", choices=list(guardrail.MODES), default=None, help="가드레일 (기본: 지난번 설정, 처음엔 전체)")
    parser.add_argument("--critic", default=guardrail.CRITIC_MODEL, help="가드레일 판정 모델 (Ollama)")
    args = parser.parse_args()

    if args.print_prompt is not None:
        print(build_system_prompt(Knowledge().context_for(args.print_prompt) if args.print_prompt else ""))
        return 0

    ChatWindow(args.model, args.name, show_knowledge=not args.hide_knowledge, talk_level=args.talk,
               guard_mode=args.guard, critic_model=args.critic).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
