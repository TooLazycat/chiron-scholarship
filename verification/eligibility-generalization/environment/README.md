# 팀원 실험 환경과 연구 브랜치 회귀 검증

## 12월 5일 팀원 보고서의 실패 37건

팀원은 실험 스위치를 끈 상태에서 변경 전과 같은 테스트 37개가 실패했다고 기록했다. 두 보고서에는 실패한 테스트의 이름, 예외 메시지, 운영체제와 의존성 목록이 없다. 포크의 두 커밋을 지정해 조회한 GitHub Actions 실행과 Check Run은 각각 0건이었다. 당시 37건의 원인과 수정 여부는 미확인이다. 같은 수가 보고됐다는 사실만으로 당시 실패의 구성을 확인할 수 없다.

두 원본 Git 커밋을 별도로 체크아웃해 같은 Mac에서 검사했다. 부모 `e3f6f1c`는 `f9024f4`에서 개발 시뮬레이션 문서와 스크립트만 추가했다. 실험 커밋 `dff9ae9`는 부모의 `src/chiron/matching.py`만 바꿨다. 두 커밋의 `tests` Git 트리는 모두 `1c9c43fad559b589369cce8f287800a18fd834b0`이다. [팀원 실험 커밋](https://github.com/TooLazycat/chiron-scholarship/commit/dff9ae9f810b4a3cba9e3aeb4459e268e3fcc3df)

## 실행 조건

macOS 27.2.1 arm64, CPython 3.14.7, MCP SDK 1.30.0에서 저장소의 개발 회귀 명령 `python scripts/ci_compatibility.py --suite dev --output <receipt.json>`을 사용했다. 각 실행에 빈 임시 사용자 홈과 CHIRON 데이터 경로를 부여하고 소스 루트를 `PYTHONPATH`로 지정했다. 두 포크 실행 모두 `CHIRON_RELAX_INELIGIBLE=off`로 고정했다. Linux 확장 속성 1개와 Windows DACL 2개는 이 호스트의 전체 회귀에서 생략된다.

| 검사 대상 | 실행 | 통과 | 실패 | 운영체제 전용 생략 | 영수증 |
| --- | ---: | ---: | ---: | ---: | --- |
| 포크의 변경 전 `e3f6f1c` | 846 | 843 | 0 | 3 | [부모 커밋 회귀](teammate-parent-regression.json) |
| 포크의 변경 후 `dff9ae9`, 정책 끔 | 846 | 843 | 0 | 3 | [실험 커밋 회귀](teammate-off-regression.json) |

두 실행에서 통과 수, 생략한 테스트 이름과 이유, 실패 목록이 일치했다. 두 JSON 원본의 SHA-256은 모두 `33261678ae6cce8e72dd4b5633ab702dd8e5f8c72a1f277abd3b521f97c0e29e`다.

## 연구 제품의 회귀와 호환성

확정 제품 `de629d8eca242a101dae1ea00f1ab0749035f618`을 깨끗한 별도 체크아웃에서 실행했다. 전체 테스트 867개 중 864개가 통과했고 운영체제 전용 3개는 생략했다. 전체 실행 전후에 소스, 스크립트, 테스트의 SHA-256이 일치했다. Git 트리는 `d5080513fb8b912dec2dbc5c21b77c5581e33e98`, 회귀 결과 원본의 SHA-256은 `e1925d7c3a2bb026d452fe64bf4bfaa8144eb4812b742314dd53467653d2e555`다. [전체 영수증](research-suite.json), [검증 환경과 소스 지문](research-regression.json)

이 중 DB 이전, 업그레이드 실패 시 롤백, 설치본 복구, 클라이언트 권한 범위와 철회, 계정 격리, MCP stdio 및 HTTP에 해당하는 51개에서 50개가 통과했다. Windows 소유자 DACL 검사 1개는 생략했다. 해당 테스트 파일은 기준 main과 Git 객체가 일치한다. 이번 연구 커밋의 네이티브 실행 환경은 macOS 한 곳이다.

게시된 v0.4.0 wheel로 만든 DB를 연구 제품에서 스키마 7에서 9로 이전했다. 기존 비공개 테이블 17개와 파일 권한 5개를 모두 보존했고, 읽기 전용 클라이언트의 쓰기를 차단했다. 백업 복원 후 v0.4.0 wheel이 DB를 다시 열고 기록과 권한을 확인했다. [v0.4.0 이전 및 복구 실측](de629d8-migration.json)

수정 중인 작업트리에서는 선택 검사 51개와 전체 검사 870개를 각각 수행했다. 두 실행 모두 도중에 파일 지문이 달라져 특정 커밋의 회귀 증거로 쓸 수 없다. 이후 `ed086ba`를 고정해 866개 중 863개 통과와 운영체제 전용 3개 생략을 확인했다. 같은 연도의 미도래 학기 처리가 바뀌어 확정 제품에서 전체 회귀를 다시 실행했다. [작업트리 관측 범위](worktree-observations.json), [작업트리 전체 영수증](worktree-suite.json), [중간 커밋 영수증](ed086ba-suite.json), [중간 커밋 지문](ed086ba-regression.json)
