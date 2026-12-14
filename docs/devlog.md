# 개발 기록

## 2026-12-14 — 프로젝트 시작, 환경 준비

### 방향 정하기

- 목표: Fallout 4에 로컬 LLM 기반 AI 동료를 붙이기.
- 기존 AI NPC 모드인 Mantella를 먼저 검토했다.
  - 게임 업데이트로 F4SE 기반 모드들이 깨지는 문제가 있었다.
  - 다운그레이드도 고려했지만, 지금 쓰는 모드들이 최신 버전 기준이라 다운그레이드하면 적용이 안 된다.
- 결론: 최신 런타임 그대로 두고, AI 동료 플러그인을 직접 개발한다.

### 알게 된 것

- 모드가 "막힌" 게 아니라, F4SE가 게임 실행 파일(Fallout4.exe)의 특정 빌드에만 맞춰 동작하기 때문에 업데이트 때마다 다시 맞춰야 한다.
- 지금 쓰던 모드들은 F4SE 없이 돌아가는 모드였다. 그래서 최신 F4SE를 새로 깔아도 기존 모드에 영향이 없다.
- 게임 버전은 메인 메뉴 대신 `Fallout4.exe` → 속성 → 자세히 → 제품 버전에서 확인했다: **1.11.240.0**

### 한 일

1. 게임 버전 확인: 1.11.240.0
2. F4SE 0.7.9 설치 (1.11.240 지원 버전)
   - `f4se_loader.exe`, `.dll` 파일을 `Fallout4.exe`와 같은 폴더에
   - 압축 파일의 `Data` 내용을 게임 `Data` 폴더에 합침
3. Address Library (1.11.240) 설치
   - `Data\F4SE\Plugins\` 폴더가 없어서 직접 만들고 `version-1-11-240-0.bin`을 넣음
4. `f4se_loader.exe`로 게임 실행 → 콘솔(`~`)에서 `getf4seversion` → 정상 출력 확인
5. Steam 업데이트 설정을 "게임을 실행할 때만 업데이트"로 변경 (갑작스러운 업데이트로 플러그인이 깨지는 것 방지)

### 막혔던 것

- Nexus Mods 로그인 시 Google OTP 2FA 코드가 맞지 않음 → 새 계정을 만들어서 F4SE, Address Library를 받음.

### 개발 도구 결정

- CommonLibF4는 Dear-Modding-FO4 포크를 쓰기로 함. 1.11.240에서 테스트된 최근 모드들이 많이 쓰는 포크.
- 이 포크는 CMake/vcpkg가 아니라 **XMake(3.0+)**와 **C++23 컴파일러(MSVC)**로 빌드한다.
- Visual Studio 전체 대신 **Build Tools for Visual Studio**("C++를 사용한 데스크톱 개발" 워크로드)만 설치하고, 코드는 VS Code에서 작성하기로 함.

### 다음 할 일

- [ ] Build Tools, Git, XMake 설치 후 `git --version`, `xmake --version` 확인
- [ ] Hello World F4SE 플러그인 만들기
