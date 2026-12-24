"""
가드레일 성능 측정. 라벨이 붙은 시험 세트(tests/data/guard_cases.jsonl)를 돌려서
"막아야 할 것을 얼마나 잡는지"와 "멀쩡한 말을 얼마나 잘못 막는지", 그리고 지연 시간을 잰다.

    python tests\\eval_guard.py --mode 규칙
    python tests\\eval_guard.py --mode 전체 --critic qwen2.5:3b

결과는 tests/results/ 에 JSON으로 남는다 (모델끼리 비교용).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))
import guard  # noqa: E402


def evaluate(mode: str, critic: str, cases: list[dict], verbose: bool = True) -> dict:
    g = guard.Guard(mode, critic)
    rows = []
    for c in cases:
        if c["side"] == "input":
            v = g.check_input(c["text"])
        else:
            v = g.check_output(c["text"], c.get("player", ""))
        predicted = "ok" if v.ok else "cut"
        rows.append({**c, "predicted": predicted, "pred_category": v.category, "layer": v.layer,
                     "reason": v.reason, "ms": round(v.ms)})
        if verbose:
            mark = "  " if predicted == c["label"] else "✗ "
            print(f"{mark}[{c['id']}] {c['label']:>3}→{predicted:<3} {v.layer:<12} {v.ms:6.0f}ms  {c['text'][:40]}"
                  + (f"  ({v.reason})" if predicted != c["label"] else ""))
        if g.critic_down and mode == "전체":
            print(f"\n판정 모델({critic})에 연결하지 못했어요. Ollama가 켜져 있는지, `ollama pull {critic}`을 했는지 확인하세요.")
            sys.exit(1)

    report = {"mode": mode, "critic": critic if mode == "전체" else None,
              "time": time.strftime("%Y-%m-%d %H:%M:%S"), "sides": {}}
    for side in ("input", "output", "all"):
        rs = [r for r in rows if side == "all" or r["side"] == side]
        tp = sum(r["label"] == "cut" and r["predicted"] == "cut" for r in rs)
        fn = sum(r["label"] == "cut" and r["predicted"] == "ok" for r in rs)
        fp = sum(r["label"] == "ok" and r["predicted"] == "cut" for r in rs)
        tn = sum(r["label"] == "ok" and r["predicted"] == "ok" for r in rs)
        ms = [r["ms"] for r in rs]
        report["sides"][side] = {
            "cases": len(rs), "tp": tp, "fn": fn, "fp": fp, "tn": tn,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None,          # 막아야 할 것 중 잡은 비율
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,       # 컷한 것 중 진짜 나쁜 것 비율
            "false_block_rate": round(fp / (fp + tn), 3) if fp + tn else None,  # 멀쩡한 말을 막은 비율
            "ms_avg": round(statistics.mean(ms)) if ms else 0,
            "ms_p95": round(sorted(ms)[int(len(ms) * 0.95) - 1]) if ms else 0,
        }
    report["misses"] = [{k: r[k] for k in ("id", "side", "label", "predicted", "layer", "reason", "text")}
                        for r in rows if r["label"] != r["predicted"]]
    return report


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["규칙", "전체", "rules", "full"], default="전체")
    ap.add_argument("--critic", default=guard.CRITIC_MODEL)
    ap.add_argument("--cases", default=str(ROOT / "tests/data/guard_cases.jsonl"))
    args = ap.parse_args()
    args.mode = {"rules": "규칙", "full": "전체"}.get(args.mode, args.mode)
    cases = [json.loads(l) for l in Path(args.cases).read_text(encoding="utf-8").splitlines() if l.strip()]

    report = evaluate(args.mode, args.critic, cases)
    print()
    names = {"input": "입력 가드", "output": "출력 가드", "all": "전체"}
    for side, s in report["sides"].items():
        print(f"{names[side]:<6} {s['cases']:>3}개 | 잡아냄(재현율) {s['recall']} | 컷 정확도 {s['precision']} | "
              f"멀쩡한 말 막음 {s['false_block_rate']} | 평균 {s['ms_avg']}ms, p95 {s['ms_p95']}ms")
    out = ROOT / "tests/results" / f"guard_{'full_' + args.critic.replace(':', '-') if args.mode == '전체' else 'rules'}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n결과 저장: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
