"""
게임 사건 기록(JSONL)을 읽어 통계를 내고, 로컬 LLM(Ollama)으로
"이 플레이어는 어떤 사람인지" 요약한다. AI 동료의 기억 재료가 된다.

사용법 (PowerShell, 저장소 폴더에서):
    python companion\\summarize.py
    python companion\\summarize.py --dry-run          # LLM 없이 통계와 프롬프트만 보기
    python companion\\summarize.py --model nemotron-3-nano:4b

필요한 것: Ollama 실행 중 + 모델 설치 (기본 qwen3:8b). 외부 파이썬 패키지는 필요 없음.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_F4SE_DIR = Path.home() / "Documents" / "My Games" / "Fallout4" / "F4SE"
DEFAULT_EVENTS = DEFAULT_F4SE_DIR / "FalloutAICompanion_events.jsonl"
DEFAULT_PROFILE = REPO_DIR / "companion" / "player_profile.md"
DEFAULT_OUT = DEFAULT_F4SE_DIR / "FalloutAICompanion_summary.md"
OLLAMA_URL = "http://localhost:11434/api/chat"

# 기록은 많지만 무의미한 장비(요약에서 뺄 것)
IGNORED_ITEMS = {"핍-보이", "Pip-Boy", "Wedding Ring", "결혼 반지"}


def load_events(path: Path) -> list[dict]:
    events = []
    with path.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"[경고] {line_no}번째 줄을 읽지 못해 건너뜀", file=sys.stderr)
    return events


def is_power_armor_frame(item: str) -> bool:
    item = item.lower()
    return ("파워 아머 프레임" in item) or ("power armor frame" in item)


def count_power_armor(events: list[dict]) -> int:
    """파워아머 탑승 횟수. 예전 버전 기록(파워아머 이벤트가 없던 때)은 프레임 착용으로 센다."""
    n = sum(1 for e in events if e.get("type") == "power_armor_enter")
    n += sum(
        1 for e in events
        if e.get("type") == "equip" and e.get("slot") == "armor" and is_power_armor_frame(e.get("item", ""))
    )
    return n


def build_stats(events: list[dict]) -> dict:
    by_type = Counter(e.get("type", "") for e in events)
    kills = [e for e in events if e.get("type") == "kill"]
    convs = [e for e in events if e.get("type") == "conversation"]
    equips = [e for e in events if e.get("type") == "equip"]

    return {
        "기간": f"{events[0]['time']} ~ {events[-1]['time']}" if events else "",
        "세션 수": by_type.get("session_start", 0),
        "처치 수": len(kills),
        "처치에 쓴 무기": Counter(e.get("weapon") or "(알 수 없음)" for e in kills).most_common(5),
        "많이 처치한 대상": Counter(e.get("target", "") for e in kills).most_common(8),
        "처치가 많았던 장소": Counter(e.get("location", "") for e in kills).most_common(5),
        "대화한 사람": [f"{e.get('speaker')} ({e.get('location')})" for e in convs][-10:],
        "들어 본 무기": Counter(e.get("item", "") for e in equips if e.get("slot") == "weapon").most_common(8),
        "입어 본 방어구": [
            name for name, _ in Counter(
                e.get("item", "") for e in equips
                if e.get("slot") == "armor" and e.get("item") not in IGNORED_ITEMS
            ).most_common(8)
        ],
        "파워아머 탑승 횟수": count_power_armor(events),
        "플레이어 사망 횟수": by_type.get("player_death", 0),
    }


RIFLE_WORDS = ("rifle", "소총", "carbine", "카빈")


def build_notes(events: list[dict]) -> list[str]:
    """LLM이 놓치기 쉬운 '눈에 띄는 점'을 파이썬이 미리 계산해 둔다."""
    notes = []
    kills = [e for e in events if e.get("type") == "kill"]
    if kills:
        weapons = Counter(e.get("weapon") or "(알 수 없음)" for e in kills)
        top, top_n = weapons.most_common(1)[0]
        notes.append(f"처치 {len(kills)}번 중 {top_n}번({round(top_n * 100 / len(kills))}%)을 {top}(으)로 했다.")
        rifle_kills = sum(n for w, n in weapons.items() if any(r in w.lower() for r in RIFLE_WORDS))
        place, place_n = Counter(e.get("location", "") for e in kills).most_common(1)[0]
        notes.append(f"가장 많이 처치한 곳은 {place}다. ({place_n}명 처치. 전투 횟수가 아니라 처치한 적의 수)")
        notes.append(
            f"소총류 무기로 처치한 비율은 {round(rifle_kills * 100 / len(kills))}%다. "
            "(프로필에는 소총을 좋아한다고 적혀 있다)"
        )
    pa = count_power_armor(events)
    notes.append(f"파워아머를 {pa}번 탔다." if pa else "이번 기록에서는 파워아머를 타지 않았다.")
    for e in events:
        if e.get("type") == "conversation":
            notes.append(f"{e.get('location')}에서 {e.get('speaker')}와(과) 대화했다.")
    return notes


def format_stats(stats: dict) -> str:
    lines = []
    for key, value in stats.items():
        if isinstance(value, list):
            if not value:
                lines.append(f"- {key}: 없음")
            elif isinstance(value[0], tuple):
                lines.append(f"- {key}: " + ", ".join(f"{n} {c}회" for n, c in value))
            else:
                lines.append(f"- {key}: " + ", ".join(value))
        else:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines)


SYSTEM_PROMPT = """너는 폴아웃4에서 플레이어와 함께 다니는 AI 동료의 '기억'을 정리하는 조수다.
플레이어가 직접 쓴 프로필과, 게임이 자동으로 남긴 플레이 기록 통계를 받는다.
규칙:
- 기록과 프로필에 있는 사실만 쓴다. 없는 사건이나 숫자를 지어내지 않는다.
- 프로필(본인 생각)과 실제 기록이 다르면, 그 차이를 짚어 준다.
- 장소와 사람을 짝지을 때는 '기록에서 뽑은 사실'에 적힌 그대로 쓴다. 다른 장소로 옮기지 않는다.
- 무기·장소·사람 이름은 기록에 적힌 철자 그대로 쓴다. 영어 이름(예: Plasmid)을 한글로 옮기거나 섞어 쓰지 않는다.
- 외모·표정·분위기처럼 기록에 없는 묘사는 하지 않는다.
- 숫자는 기록에 적힌 의미 그대로 쓴다. '처치 18번'을 '전투 18번'으로, 특정 대상의 처치 수를 무기 사용 수로 바꾸지 않는다.
- 대화 내용은 기록되지 않는다. 누구와 대화했다는 사실만 쓰고, 무슨 얘기를 했는지(정보 수집 등)는 추측하지 않는다.
- 한두 번의 사건으로 성격이나 취향을 단정하지 않는다. (예: 한 번 대화했다고 "정보 수집에 관심이 많다"고 하지 않는다)
- 진영·성격 같은 취향은 프로필을 근거로 쓰고, 기록은 행동(무기, 장소, 처치, 대화 상대)에 대해서만 근거로 쓴다.
- 한국어로, 짧고 구체적으로 쓴다.
"""

USER_TEMPLATE = """## 플레이어 프로필 (본인이 직접 쓴 것)
{profile}

## 플레이 기록 통계 (게임이 자동으로 남긴 것)
{stats}

## 기록에서 뽑은 사실 (이 문장들만 근거로 쓸 것)
{notes}

아래 형식 그대로 마크다운으로 써 줘.

### 플레이 성향
(3~5줄. 전투 스타일, 좋아하는 진영·장비, 성격)

### 최근에 있었던 일
(기록에서 눈에 띄는 일 3가지, 장소 이름 포함)

### 동료가 꺼낼 만한 말
(동료가 플레이어에게 할 법한 짧은 대사 3개. 반드시 반말. 한 줄씩, 따옴표로 감싸기.
 각 대사는 위 '기록에서 뽑은 사실' 중 하나에 근거해야 하고, 기록에 없는 상황(탄약 부족 등)은 만들지 않는다.
 아래 예시는 말투만 참고하고, 내용과 문장은 절대 그대로 쓰지 않는다. 세 대사는 서로 다른 사실에 근거한다.
 말투 예시(기록과 무관한 가짜 상황): "다이아몬드 시티 시장, 아직도 그 모양이더라. 다음엔 내가 흥정할게.")
"""


def check_summary(summary: str, events: list[dict]) -> list[str]:
    """모델의 답을 코드로 검사해서, 규칙을 어긴 부분을 문장으로 돌려준다. 빈 목록이면 통과."""
    problems = []

    # 1) 한글 바로 뒤에 영어가 붙은 단어 (예: "플라zmid"). "Plasmid로"처럼 영어 뒤 조사는 정상.
    for word in sorted(set(re.findall(r"\S*[가-힣][A-Za-z]\S*", summary))):
        problems.append(f"'{word}'는 이름이 한글과 영어로 섞였다. 기록에 적힌 철자 그대로 다시 써라.")

    # 2) 대화 내용 추측
    for phrase in ("정보를 수집", "정보 수집", "정보를 얻"):
        if phrase in summary:
            problems.append(f"'{phrase}' — 대화 내용은 기록되지 않는다. 누구와 어디서 대화했는지만 써라.")

    # 3) 처치 수를 전투 수로 바꿔 쓴 경우
    if re.search(r"\d+\s*(번|회)의?\s*전투", summary):
        problems.append("숫자는 '처치한 적의 수'다. 'N번의 전투'라고 쓰지 말고 'N명 처치'로 써라.")

    # 4) 반말이 아닌 대사 (대사 줄만 검사)
    for line in summary.splitlines():
        line = line.strip()
        if line.startswith('"') and re.search(r"(요|니다|세요)[.?!]?\"?$", line):
            problems.append(f"대사 {line} 가 존댓말이다. 반말로 바꿔라.")

    return problems


def ask_ollama(model: str, system: str, user: str, think: bool, history: list[dict] | None = None) -> str:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if history:
        messages += history
    body = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
        # 요약은 게임 중 실시간이 아니라서 '생각하기'를 켜도 된다. 정확도가 올라간다.
        # (실시간 동료 대화에서는 끌 예정)
        "think": think,
        "options": {"temperature": 0.3},
    }).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["message"]["content"].strip()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="플레이 기록을 읽어 AI 동료용 플레이어 요약을 만든다.")
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS, help="사건 기록 파일(.jsonl)")
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE, help="플레이어 프로필(.md)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="요약을 저장할 파일(.md)")
    parser.add_argument("--model", default="qwen3:8b", help="Ollama 모델 이름")
    parser.add_argument("--dry-run", action="store_true", help="LLM을 부르지 않고 통계와 프롬프트만 출력")
    parser.add_argument("--no-think", action="store_true", help="생각하기 모드를 끄고 빠르게 답하게 함")
    args = parser.parse_args()

    if not args.events.exists():
        print(f"기록 파일이 없습니다: {args.events}")
        return 1

    events = load_events(args.events)
    if not events:
        print("기록이 비어 있습니다. 게임을 조금 플레이한 뒤 다시 실행하세요.")
        return 1

    profile = args.profile.read_text(encoding="utf-8") if args.profile.exists() else "(프로필 없음)"
    stats_text = format_stats(build_stats(events))

    print("=== 플레이 기록 통계 ===")
    print(stats_text)
    print()

    notes_text = "\n".join(f"- {n}" for n in build_notes(events)) or "- (없음)"
    user_prompt = USER_TEMPLATE.format(profile=profile, stats=stats_text, notes=notes_text)
    if args.dry_run:
        print("=== LLM에 보낼 프롬프트 ===")
        print(user_prompt)
        return 0

    mode = "빠른 모드" if args.no_think else "생각하기 모드, 1~2분 걸릴 수 있어요"
    print(f"{args.model}에게 요약을 부탁하는 중... ({mode})")
    try:
        summary = ask_ollama(args.model, SYSTEM_PROMPT, user_prompt, think=not args.no_think)

        # 코드로 검사하고, 어긴 규칙이 있으면 한 번만 고쳐 달라고 다시 부탁한다
        problems = check_summary(summary, events)
        if problems:
            print("=== 첫 답에서 발견한 문제 ===")
            for p in problems:
                print(f"- {p}")
            print("고쳐 달라고 다시 부탁하는 중...")
            feedback = "네 답에서 다음 문제가 발견됐다. 같은 형식으로 전체를 다시 써라.\n" + "\n".join(f"- {p}" for p in problems)
            summary = ask_ollama(
                args.model, SYSTEM_PROMPT, user_prompt, think=not args.no_think,
                history=[{"role": "assistant", "content": summary}, {"role": "user", "content": feedback}],
            )
            left = check_summary(summary, events)
            if left:
                print("=== 다시 써도 남은 문제 (참고) ===")
                for p in left:
                    print(f"- {p}")
    except urllib.error.URLError as e:
        print(f"Ollama에 연결하지 못했습니다: {e}")
        print("Ollama가 켜져 있는지, 'ollama list'에 모델이 있는지 확인하세요.")
        return 1

    print("=== AI 요약 ===")
    print(summary)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        f"# 플레이어 요약 (자동 생성)\n\n- 모델: {args.model}\n- 기록 기간: {events[0]['time']} ~ {events[-1]['time']}\n\n"
        f"## 통계\n\n{stats_text}\n\n{summary}\n",
        encoding="utf-8",
    )
    print(f"\n저장했습니다: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
