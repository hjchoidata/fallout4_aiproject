# FalloutAICompanion F4SE 플러그인

Fallout 4 1.11.240 + F4SE 0.7.9용 플러그인입니다. 지금은 1단계(Hello World) 상태입니다.

## 하는 일 (1단계)

- 게임이 켜지면 로그 파일에 런타임·F4SE 버전을 기록
- 새 게임을 시작하거나 세이브를 불러오면 화면 왼쪽 위에 `AI Companion: ready` 알림 표시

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
- 빌드 결과 `FalloutAICompanion.dll`은 `plugin\build\windows\x64\releasedbg\` 안에 생깁니다.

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
