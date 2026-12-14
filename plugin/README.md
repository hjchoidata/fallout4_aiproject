# FalloutAICompanion F4SE 플러그인

Fallout 4 1.11.240 + F4SE 0.7.9용 플러그인입니다. 지금은 1-2단계(게임 사건 기록기) 상태입니다.

## 하는 일

- 게임이 켜지면 로그 파일에 런타임·F4SE 버전을 기록
- 새 게임을 시작하거나 세이브를 불러오면 화면 왼쪽 위에 `AI 동료: 기록 시작` 알림 표시
- 플레이 중 일어난 일을 `문서\My Games\Fallout4\F4SE\FalloutAICompanion_events.jsonl`에 한 줄씩 기록

## 동료의 말 띄우기 (2단계)

- 플러그인이 `문서\My Games\Fallout4\F4SE\FalloutAICompanion_say.txt`를 0.3초마다 확인합니다.
- 파일이 생기면 한 줄씩 게임 화면 왼쪽 위 알림으로 띄우고, 파일을 지웁니다. (줄 사이에 읽을 시간을 둠)
- 띄운 말은 기록 파일에 `companion_said`로 남습니다.
- 이 파일은 `companion/chat.py`가 씁니다.

## 기록하는 사건 (1-2단계)

| type | 언제 | 남기는 내용 |
| --- | --- | --- |
| `session_start` | 새 게임 / 세이브 로드 | `kind` (new_game / load_game) |
| `kill` | 플레이어가 누군가를 처치 | `target`, `weapon`(마지막으로 든 무기), `location` |
| `player_death` | 플레이어가 죽음 | `killer`, `location` |
| `equip` / `unequip` | 플레이어가 무기·방어구 착용/해제 | `slot` (weapon / armor), `item` |
| `power_armor_enter` / `power_armor_exit` | 파워아머 탑승 / 하차 (직후 3초간 방어구 기록은 생략) | `location` |
| `conversation` | 플레이어가 NPC와 대화 중 (대화 메뉴가 열린 상태, 같은 상대는 60초에 한 번) | `speaker`, `location` |

예시:

```json
{"time":"2026-12-14 22:40:12","type":"equip","slot":"armor","item":"만달로리안 투구"}
{"time":"2026-12-14 22:41:03","type":"kill","target":"레이더","weapon":"전투 소총","location":"렉싱턴"}
```

- `weapon`은 세이브를 불러온 뒤 무기를 한 번이라도 바꿔 들어야 채워집니다.
- 라디오 방송, 전투 중 외침, 동물 소리는 기록하지 않습니다.

## 처음 받을 때

CommonLibF4가 서브모듈로 들어 있어서, 반드시 `--recurse-submodules`로 받아야 합니다.

```powershell
git clone --recurse-submodules https://github.com/hjchoidata/fallout4_aiproject
```

이미 받았다면:

```powershell
git submodule update --init --recursive
```

## 빌드

```powershell
cd fallout4_aiproject\plugin
xmake build
```

- 처음 빌드할 때는 XMake가 필요한 라이브러리(spdlog 등)를 받느라 시간이 걸립니다. 설치 여부를 물으면 `y`를 누릅니다.
- 빌드 결과 `FalloutAICompanion.dll`은 `plugin\build\windows\x64\release\` 안에 생깁니다.

## 게임에 넣기

1. `FalloutAICompanion.dll`을 `Fallout 4\Data\F4SE\Plugins\`에 복사합니다.
2. `f4se_loader.exe`로 게임을 켭니다.
3. 세이브를 불러오면 화면에 `AI Companion: ready`가 떠야 합니다.

## 로그 확인

`문서\My Games\Fallout4\F4SE\` 폴더에 플러그인 로그가 생깁니다. 안 뜨면 `f4se.log`도 함께 확인합니다.

## 자동 설치 (선택)

환경 변수 `XSE_FO4_GAME_PATH`를 게임 폴더로 설정하면 `xmake install`로 DLL이 바로 `Data\F4SE\Plugins`에 복사됩니다.

```powershell
setx XSE_FO4_GAME_PATH "C:\Program Files (x86)\Steam\steamapps\common\Fallout 4"
```

설정 후 PowerShell을 새로 열고 `xmake build` 다음에 `xmake install`을 실행합니다.
