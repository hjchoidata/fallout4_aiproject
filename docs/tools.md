# 설치한 도구와 각자의 역할

나중에 "이건 왜 깔았지?" 싶을 때 보는 문서입니다.

## 한 줄 요약

> 내가 쓴 C++ 코드(`main.cpp`)를 **XMake**가 정리해서 **Build Tools(MSVC)**에게 넘기면, 게임이 읽을 수 있는 `.dll` 파일이 나온다. 그 `.dll`은 **F4SE**가 게임에 끼워 넣고, **Address Library**가 게임 안의 위치를 찾아 준다.

```
main.cpp ─▶ XMake ─▶ Build Tools(MSVC) ─▶ FalloutAICompanion.dll
                                                │
                     Fallout4.exe ◀─ F4SE ◀─────┘
                          ▲
                   Address Library (게임 안 함수 위치표)
```

## 개발 도구 (내 PC에 설치)

### Build Tools for Visual Studio (MSVC)

- **역할**: C++ 코드를 Windows용 프로그램(`.dll`)으로 바꿔 주는 **컴파일러**입니다.
- 사람이 읽는 코드 → 컴퓨터가 실행하는 기계어로 번역하는 번역기라고 생각하면 됩니다.
- Visual Studio 전체(무거운 IDE)는 깔지 않고, 컴파일러만 들어 있는 Build Tools만 설치했습니다. 코드는 VS Code에서 씁니다.
- 설치할 때 **"C++를 사용한 데스크톱 개발"** 워크로드를 골라야 컴파일러가 들어갑니다.
- 직접 실행할 일은 거의 없습니다. XMake가 알아서 불러 씁니다.

### XMake

- **역할**: 빌드를 지휘하는 **빌드 도구**입니다.
- `plugin/xmake.lua` 파일을 읽고 다음을 자동으로 해 줍니다.
  - 필요한 외부 라이브러리(spdlog 등)를 내려받기
  - 어떤 파일을 어떤 옵션으로 컴파일할지 정해서 MSVC에게 넘기기
  - 결과물(`.dll`)을 `build/` 폴더에 모으기
- 쓰는 명령:
  - `xmake build` — 빌드
  - `xmake install` — 빌드한 DLL을 게임 폴더에 복사 (환경 변수 `XSE_FO4_GAME_PATH` 설정 시)
- 비슷한 도구로 CMake, make가 있습니다. 우리가 쓰는 CommonLibF4 포크가 XMake로 만들어져 있어서 XMake를 씁니다.

### Git

- **역할**: 코드의 **버전 관리** 도구입니다. 언제 무엇을 바꿨는지 기록하고 GitHub와 주고받습니다.
- 이 프로젝트에서는 **서브모듈** 기능도 씁니다. CommonLibF4를 내 저장소 안에 "링크"처럼 넣어 둔 것이라, 받을 때 꼭 `--recurse-submodules`를 붙여야 합니다.
  - 빠뜨렸다면: `git submodule update --init --recursive`
- 쓰는 명령:
  - `git clone --recurse-submodules <주소>` — 처음 받기
  - `git pull` — GitHub의 최신 내용 받기

## 게임 쪽 구성요소 (게임 폴더에 설치)

### F4SE (Fallout 4 Script Extender) 0.7.9

- **역할**: 내가 만든 `.dll` 플러그인을 게임에 **끼워 넣어 주는** 프로그램입니다.
- 게임은 원래 외부 `.dll`을 읽지 않습니다. `f4se_loader.exe`로 게임을 켜야 F4SE가 `Data\F4SE\Plugins\` 안의 플러그인을 불러옵니다.
- 게임 실행 파일 버전(1.11.240)에 딱 맞는 F4SE만 동작합니다. 그래서 게임이 업데이트되면 F4SE도 새 버전을 받아야 합니다.
- 확인: 게임 콘솔(`~`)에서 `getf4seversion`

### Address Library for F4SE Plugins (1.11.240)

- **역할**: 게임 안 함수·데이터가 **메모리 어디에 있는지** 적힌 위치표입니다.
- 게임이 업데이트되면 내부 위치가 바뀌는데, 이 위치표만 새 버전으로 바꾸면 플러그인을 다시 만들지 않아도 되는 경우가 많습니다.
- 위치: `Data\F4SE\Plugins\version-1-11-240-0.bin`

### CommonLibF4 (Dear-Modding-FO4 포크)

- **역할**: 게임 내부 구조를 C++로 다룰 수 있게 정리해 둔 **라이브러리**입니다.
- 예: `RE::SendHUDMessage::ShowHUDMessage(...)` 한 줄로 화면에 알림을 띄울 수 있는 것도 이 라이브러리 덕분입니다.
- 게임 폴더에 설치하는 게 아니라, 빌드할 때 내 플러그인 안에 같이 들어갑니다. 저장소의 `plugin/lib/commonlibf4`에 서브모듈로 있습니다.

## 업데이트 때 주의할 점

- Steam 업데이트 설정은 **"게임을 실행할 때만 업데이트"**로 둡니다. 갑자기 게임이 업데이트되면 F4SE와 플러그인이 동작하지 않습니다.
- 게임이 업데이트됐다면 순서대로: F4SE 새 버전 → Address Library 새 버전 → (필요하면) CommonLibF4 업데이트 후 다시 빌드
