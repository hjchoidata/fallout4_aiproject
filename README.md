# Fallout 4 AI Companion

Fallout 4에 로컬 LLM을 연결해서, 대화하고 함께 움직이는 AI 동료(NPC)를 직접 만드는 개인 프로젝트입니다.

## Fallout 4는 어떤 게임인가요

Fallout 4는 Bethesda Game Studios가 2015년에 낸 오픈월드 롤플레잉 게임입니다.

- **배경**: 핵전쟁으로 폐허가 된 미국 보스턴 일대, 게임 속 이름으로 "커먼웰스(Commonwealth)"입니다. 1950년대 미국풍 레트로 미래 분위기가 특징입니다.
- **이야기**: 주인공은 핵전쟁 직전에 지하 대피소 "볼트 111"에 들어갔다가 약 200년 뒤에 깨어난 "유일한 생존자"입니다. 납치된 아들을 찾아 황무지를 떠돕니다.
- **진영**: 강철의 형제단(Brotherhood of Steel, BoS), 인스티튜트, 레일로드, 미니트맨 등 생각이 서로 다른 세력이 있고, 어느 편에 서느냐에 따라 결말이 달라집니다. BoS는 첨단 무기와 파워아머로 무장한 군사 조직입니다.
- **동료(Companion)**: 개(도그미트), 기자, 탐정 로봇, BoS 성기사 등 여러 동료를 데리고 다닐 수 있습니다. 동료는 플레이어의 선택에 호감·비호감을 보이지만, 대사는 미리 녹음된 것이라 반응이 정해져 있습니다. **이 프로젝트가 바꾸려는 부분이 바로 여기입니다.**
- **그 밖의 특징**: 무기·방어구 개조, 정착지 건설, 걸어 다니는 전차 같은 **파워아머**.
- **모드 문화**: 공식 제작 도구인 Creation Kit와, 게임 기능을 넓혀 주는 F4SE 덕분에 출시 후 10년 넘게 모드 제작이 활발합니다. 다만 게임이 업데이트될 때마다(2024년 차세대 업데이트, 2025년 애니버서리 에디션 등) F4SE 기반 모드가 깨지는 일이 반복됩니다.

## 왜 만드나요

### 만든 사람의 이야기

이 모드를 만드는 사람은 Fallout 4, Fallout 76, Fallout 3, Fallout: New Vegas 등 여러 폴아웃 게임을 합쳐 **1,000시간 넘게** 플레이했습니다. Fallout 4만 약 520시간입니다.

여러 번 엔딩을 보다 보니 같은 세계, 같은 동료, 같은 대사가 반복되면서 지루함을 느끼게 됐습니다. 세계는 그대로인데, **함께 다니는 동료가 나를 기억하고 상황에 맞춰 반응한다면** 이미 다 아는 커먼웰스도 새롭게 느껴지지 않을까? 이 질문에서 프로젝트가 시작됐습니다.

### 확인하고 싶은 것

1. **플레이 경험이 어떻게 바뀌는가**
   - AI 동료와 상호작용하며 같은 세계를 탐험할 때, 경험이 긍정적으로 바뀌는지(몰입감, 새로움, 재미) 부정적으로 바뀌는지(답답함, 몰입 방해, 어색함) 확인합니다.
2. **AI가 플레이어의 성향을 알아채는가**
   - 처치 기록, 대화, 선택을 바탕으로 AI가 플레이어의 **폭력성** 같은 성향을 알아채고, 그것을 반응에 반영하는지 확인합니다.
   - 예: 선한 사람을 해치지 않는 플레이어와 무차별로 싸우는 플레이어에게 동료가 다르게 반응하는가
   - 여기서 AI가 "학습"한다는 것은 모델 자체를 다시 훈련하는 것이 아니라, **플레이 기록을 쌓고 요약해서 기억으로 넘겨주는 방식**입니다. (아래 "설계 방향" 참고)
3. **로컬 LLM으로 충분한가**
   - 클라우드 API 없이 노트북의 로컬 모델(Qwen3 8B 등)만으로, 게임과 함께 돌리면서도 쓸 만한 동료를 만들 수 있는지 확인합니다.

### 기술적인 이유

- 시중의 AI NPC 모드(Mantella 등)는 게임 업데이트 때마다 호환성이 깨지는 경우가 많습니다.
- 지금 쓰는 모드 구성을 유지한 채, 최신 런타임(1.11.240)에서 돌아가는 AI 동료를 직접 만들어 봅니다.
- 클라우드 API 대신 내 PC의 로컬 LLM을 써서, 비용 없이 오프라인으로 동작하게 하는 것이 목표입니다.

## 전체 구조

```
[Fallout 4]
   └─ F4SE 플러그인 (C++, CommonLibF4)
        │  플레이어 입력, 주변 상황(위치·전투 상태 등)을 밖으로 전달
        │  받은 답을 자막/알림, NPC 행동으로 실행
        ▼
   로컬 소켓 (HTTP / WebSocket)
        ▲
        │
[Python 에이전트]
   ├─ Ollama 로컬 LLM (7~14B 양자화 모델)
   ├─ 동료 캐릭터 설정 (시스템 프롬프트)
   ├─ 대화 기억 (SQLite / 벡터 DB)
   └─ 도구 호출 → "따라와 / 기다려 / 거래" 같은 게임 명령
```

- 핵심 기능은 **플레이 스타일 학습**입니다. 동료가 내 선택과 행동을 기억하고, 그에 맞춰 반응합니다.
- 실시간 전투(조준·사격)는 게임 전투 AI에 맡기고, LLM은 대화·판단·도움의 양을 정합니다.
- 폴아웃4 지식과 모드 정보는 모델에 학습시키지 않고 **RAG**(필요한 문서를 찾아 함께 넘기기)로 넣습니다. 모델(Qwen)은 그 정보를 바탕으로 동료다운 대사를 만드는 역할입니다. 말투가 흔들리면 나중에 QLoRA를 검토합니다.
- 텍스트 기반으로 만듭니다. 음성 인식·음성 합성은 넣지 않습니다.
- 처음에는 단축키로 여는 외부 입력 창에서 타이핑하고, 답만 게임 안에 표시합니다.

## 실행 방법

`tools\start.bat`을 더블클릭하면 다음을 한 번에 합니다.

1. GitHub에서 최신 코드 받기
2. 플러그인 소스가 바뀐 경우에만 빌드하고 게임의 `Data\F4SE\Plugins`에 설치
3. `f4se_loader.exe`로 게임 실행 (이미 켜져 있으면 건너뜀)
4. AI 동료 채팅 창 실행

게임 설치 경로가 다르면 환경 변수 `XSE_FO4_GAME_PATH`에 게임 폴더를 지정합니다.
기능은 묶음 단위로 만들고, 묶음마다 [테스트 체크리스트](docs/test-checklist.md)로 한 번에 확인합니다. 게임 없이 돌리는 자동 테스트는 `python tests\run_tests.py`.

## 개발 환경

| 항목 | 버전 / 내용 |
| --- | --- |
| 게임 | Fallout 4 1.11.240.0 (Steam) |
| 스크립트 확장 | F4SE 0.7.9 |
| 주소 DB | Address Library for F4SE Plugins (1.11.240) |
| 플러그인 라이브러리 | CommonLibF4 (Dear-Modding-FO4 포크) |
| 빌드 도구 | XMake 3.0+, MSVC (Build Tools for Visual Studio, C++23) |
| 편집기 | VS Code |
| LLM 런타임 | Ollama |
| PC | Ryzen 7, RAM 32GB, RTX 5070 Ti Laptop (VRAM 12GB) |

## 개발 단계

- [x] 0-1. F4SE 0.7.9 + Address Library 설치, 게임 안에서 동작 확인
- [x] 0-2. 개발 도구 설치 (Build Tools, Git, XMake)
- [x] 1. Hello World F4SE 플러그인: 게임 시작 시 로그 남기고 화면에 알림 띄우기 ([plugin/](plugin/))
- [x] 1-2. 게임 사건 기록기: 처치·장비·대화·파워아머를 파일로 기록 (플레이 스타일 학습의 기반)
- [x] 1-3. 플레이 기록 요약: Python + Ollama(Qwen3 8B)로 플레이어 성향 요약 ([companion/summarize.py](companion/summarize.py))
- [x] 2. 게임 ↔ Python 연결: 채팅 창(Python) → Qwen → 게임 화면에 답 표시 ([companion/chat.py](companion/chat.py))
- [x] 2-2. 세계관 지식 RAG (핵융합 코어, 파워아머, 진영 등)
- [x] 2-3. 동료가 먼저 말 걸기: 전투 후, 새 장소, 새 무기, 파워아머, 아는 인물과 대화 ([companion/proactive.py](companion/proactive.py))
- [ ] 2-4. 장기 기억: 대화 중 플레이어가 알려 준 사실을 동료가 스스로 쌓고 고치기 ([companion/memory.py](companion/memory.py)) — 코드 작성됨, 테스트 대기 ([companion/knowledge.py](companion/knowledge.py), [knowledge/](companion/knowledge/))
- [ ] 3. 외부 입력 창 + 게임 안 자막/알림 출력
- [ ] 4. AI 두뇌: Ollama + 캐릭터 설정 + 대화 기억
- [ ] 5. 행동: LLM 도구 호출로 게임 명령 실행 (6단계에서 실물 NPC가 생긴 뒤 진행)
- [ ] 6. 전용 동료 NPC + 만남 퀘스트 (Creation Kit) ← **지금 여기**
  - [ ] 6-1. Creation Kit 설치·실행 확인, 우리 플러그인 파일(`FalloutAICompanion.esp`) 만들기
  - [ ] 6-2. ○○ NPC 만들기 (외형, 옷, 레이저 소총) + UFO 추락 지점 근처에 배치
  - [ ] 6-3. 동료로 데리고 다니기 (따라오기·대기·거래)
  - [ ] 6-4. 만남 퀘스트: 하늘의 섬광 → 추락 지점 → 기억을 잃은 신스 → 대화 → 동행
  - [ ] 6-5. 채팅 대사를 ○○ 머리 위 자막으로 띄우기 (지금은 화면 왼쪽 위 알림)

자세한 진행 기록은 [docs/devlog.md](docs/devlog.md)에 있습니다.
AI가 플레이어를 이해하는 과정에서 한 실수와 고친 과정은 [docs/ai-journal.md](docs/ai-journal.md)(AI 시행착오 일지)에 따로 정리했습니다.
설치한 도구(Build Tools, XMake, Git, F4SE 등)가 각각 무슨 역할인지는 [docs/tools.md](docs/tools.md)에 정리해 두었습니다.

## 참고

- [F4SE](https://f4se.silverlock.org/)
- [Address Library for F4SE Plugins](https://www.nexusmods.com/fallout4/mods/47327)
- [CommonLibF4 (Dear-Modding-FO4)](https://github.com/Dear-Modding-FO4/CommonLibF4)
- [Mantella](https://github.com/art-from-the-machine/Mantella) — 기존 AI NPC 모드, 구조 참고용
