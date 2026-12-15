"""
세계관 지식 찾기 (RAG의 '찾기' 부분).

companion/knowledge/*.md 안의 `## 제목` 항목들 중, 질문과 관련 있는 것을 골라 준다.
외부 패키지나 임베딩 모델 없이 동작하도록, 키워드 일치 + 한글 두 글자 조각(바이그램) 점수로 찾는다.

테스트:
    python companion\\knowledge.py "파워아머 배터리 다 되면 어떡해?"
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

# 질문에 흔히 붙는 말. 점수 계산에서 뺀다.
STOPWORDS = {
    "그", "이", "저", "것", "거", "뭐", "왜", "어떻게", "어때", "있어", "없어", "하고", "싶어",
    "너는", "너", "나", "내", "우리", "좀", "진짜", "그냥", "다", "되면", "하면", "해", "했어",
}


@dataclass
class Entry:
    title: str
    keywords: list[str]
    body: str
    source: str
    grams: Counter = field(default_factory=Counter)


def tokens(text: str) -> list[str]:
    """한글은 두 글자 조각으로, 영어·숫자는 단어 단위로 자른다."""
    text = text.lower()
    out: list[str] = []
    for word in re.findall(r"[가-힣]+|[a-z0-9\-]+", text):
        if word in STOPWORDS:
            continue
        if re.fullmatch(r"[가-힣]+", word):
            if len(word) == 1:
                continue
            out += [word[i:i + 2] for i in range(len(word) - 1)]
        else:
            out.append(word)
    return out


def load_entries(directory: Path = KNOWLEDGE_DIR) -> list[Entry]:
    entries: list[Entry] = []
    for path in sorted(directory.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for block in re.split(r"^## ", text, flags=re.M)[1:]:
            lines = block.strip().splitlines()
            title = lines[0].strip()
            keywords: list[str] = []
            body_lines = []
            for line in lines[1:]:
                if line.startswith("키워드:"):
                    keywords = [k.strip() for k in line.removeprefix("키워드:").split(",") if k.strip()]
                else:
                    body_lines.append(line)
            entry = Entry(title, keywords, "\n".join(body_lines).strip(), path.name)
            # 제목과 키워드는 3배로 쳐서, 본문보다 더 중요하게 본다
            entry.grams = Counter(tokens(entry.body)) + Counter(tokens(" ".join([title] * 3 + keywords * 3)))
            entries.append(entry)
    return entries


class Knowledge:
    def __init__(self, directory: Path = KNOWLEDGE_DIR):
        self.entries = load_entries(directory)
        # 여러 항목에 흔히 나오는 조각은 덜 중요하게 (IDF)
        df = Counter()
        for e in self.entries:
            df.update(set(e.grams))
        n = max(len(self.entries), 1)
        self.idf = {g: math.log(1 + n / c) for g, c in df.items()}

    def search(self, query: str, k: int = 3, min_score: float = 4.0) -> list[tuple[float, Entry]]:
        q = Counter(tokens(query))
        q_lower = query.lower()
        results = []
        for e in self.entries:
            score = sum(min(cnt, 3) * self.idf.get(g, 0) * math.log(1 + e.grams[g]) for g, cnt in q.items() if g in e.grams)
            # 키워드가 질문에 통째로 들어 있으면 크게 가산
            score += sum(4.0 for kw in e.keywords if len(kw) >= 2 and kw.lower() in q_lower)
            if score >= min_score:
                results.append((score, e))
        results.sort(key=lambda x: x[0], reverse=True)
        # 1등보다 한참 낮은 항목은 우연히 겹친 것일 가능성이 커서 뺀다
        if results:
            top = results[0][0]
            results = [r for r in results if r[0] >= top * 0.3]
        return results[:k]

    def context_for(self, query: str, k: int = 3) -> str:
        hits = self.search(query, k)
        if not hits:
            return ""
        return "\n\n".join(f"### {e.title}\n{e.body}" for _, e in hits)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    query = " ".join(sys.argv[1:]) or "파워아머 배터리 다 되면 어떡해?"
    kb = Knowledge()
    print(f"질문: {query}  (지식 항목 {len(kb.entries)}개)\n")
    hits = kb.search(query)
    if not hits:
        print("관련 지식 없음")
    for score, e in hits:
        print(f"[{score:.1f}] {e.title}  ({e.source})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
