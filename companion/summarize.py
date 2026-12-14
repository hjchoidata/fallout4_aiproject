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
        "전투가 많았던 장소": Counter(e.get("location", "") for e in kills).most_common(5),
        "대화한 사람": [f"{e.get('speaker')} ({e.get('location')})" for e in convs][-10:],
        "들어 본 무기": Counter(e.get("item", "") for e in equips if e.get("slot") == "weapon").most_common(8),
        "입어 본 방어구": [
            name for name, _ in Counter(
                e.get("item", "") for e in equips
                if e.get("slot") == "armor" and e.get("item") not in IGNORED_ITEMS
            ).most_common(8)
        ],
        "파워아머 탑승 횟수": by_type.get("power_armor_enter", 0),
        "플레이어 사망 횟수": by_type.get("player_death", 0),
    }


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
- 한국어로, 짧고 구체적으로 쓴다.
"""

USER_TEMPLATE = """## 플레이어 프로필 (본인이 직접 쓴 것)
{profile}

## 플레이 기록 통계 (게임이 자동으로 남긴 것)
{stats}

아래 형식 그대로 마크다운으로 써 줘.

### 플레이 성향
(3~5줄. 전투 스타일, 좋아하는 진영·장비, 성격)

### 최근에 있었던 일
(기록에서 눈에 띄는 일 3가지, 장소 이름 포함)

### 동료가 꺼낼 만한 말
(동료가 플레이어에게 자연스럽게 할 법한 짧은 대사 3개. 반말, 한 줄씩, 따옴표로 감싸기)
"""


def ask_ollama(model: str, system: str, user: str) -> str:
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "think": False,  # Qwen3의 '생각하기' 모드를 꺼서 빠르게 답하게 한다
        "options": {"temperature": 0.7},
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

    user_prompt = USER_TEMPLATE.format(profile=profile, stats=stats_text)
    if args.dry_run:
        print("=== LLM에 보낼 프롬프트 ===")
        print(user_prompt)
        return 0

    print(f"{args.model}에게 요약을 부탁하는 중... (처음엔 모델을 불러오느라 30초 이상 걸릴 수 있어요)")
    try:
        summary = ask_ollama(args.model, SYSTEM_PROMPT, user_prompt)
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
