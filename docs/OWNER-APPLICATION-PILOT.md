# 내 포트폴리오와 기업 공고로 지원 준비하기

Python 3.12 이상과 한글 글꼴을 준비하고 v0.4.0 배포본의 `application-documents`와 `mcp` 옵션을 설치한다. 기존 사용자는 설치 때 선택한 데이터 폴더를 그대로 쓴다. macOS 기본값은 `~/Library/Application Support/CHIRON`, Windows는 `%LOCALAPPDATA%\CHIRON`이다. 실제 포트폴리오, 증빙과 평가 기록은 본인만 열 수 있는 폴더에 둔다. [공개판 설치 안내](RELEASE-0.4.0.md), [OS별 경로와 권한](LOCAL-MEMORY.md)

1. 로컬 소유자로 `copilot import`를 실행한다. 자료마다 원문과 버전을 확인하고, 사용할 사실을 `copilot review`로 승인한다. 여러 문서의 날짜나 성과가 다르면 원본부터 대조한다. [등록 및 사실 확인 예시](APPLICATION-COPILOT.md#1-자료를-등록하고-원문을-확인한다)
2. 사용할 AI 클라이언트에 개인 로컬 stdio 연결과 `prepare` 권한을 부여한다. 기업의 공식 상세 주소에 “지원 서류 준비해 줘”를 덧붙여 보낸다. CLI에서도 `chiron-core --data-dir "$data" copilot prepare --source-url "$job_url"`로 같은 작업을 시작할 수 있다. 포트폴리오 원본을 대화에 첨부할 필요는 없다. [연결 권한](LOCAL-MEMORY.md#지원-준비-권한)
3. 원문을 읽을 수 없으면 공고를 직접 확인해 로컬 UTF-8 텍스트로 보관한다. `copilot prepare --notice notice.txt --source-url "$job_url"`로 출처와 함께 시작한다. 원문이 서로 달라졌다면 별도 지원 ID를 쓰고 이전 서류를 보관한다. 자격 검토 화면에서 미확인 조건, 예외, 누락된 첨부를 확인한다.
4. `review_file`을 기기에서 열어 회사와 직무, 필수와 우대 조건, 제출할 파일과 마감을 원문과 대조한다. 생성한 네 종류의 PDF와 DOCX는 제출할 때 선택할 초안이다. 빈 문항이나 지원동기에 필요한 경험은 소유자가 보완한다. 다음에 열 때는 `copilot prepare 지원ID`로 변경을 확인한다.
5. 현재 모델에 확인된 구절을 공유하려는 경우에만 클라이언트에 `writing` 권한을 주고 문서와 문항을 지정한다. 수치, 시기, 개인과 팀 역할을 원문과 대조해 제안별로 선택한다. 파일에 반영할 때에는 소유자 승인이 필요하다. 개인정보 동의, 업로드와 최종 제출은 지원 사이트에서 본인이 수행한다. [윤문과 승인 절차](ADAPTIVE-WRITING.md)

## 실제 준비 시간과 수정량 비교하기

이 절차는 한 사람이 같은 공고와 같은 커리어 자료로 세 방식을 비교할 때 사용한다. A는 직접 작성, B는 일반 LLM, C는 CHIRON이다. B에 외부 공유를 허용하지 않는 자료가 있으면 공통으로 사용할 수 있는 자료만 먼저 정하거나 B를 미측정으로 둔다. 공고 사본, 자료 묶음, 문서 네 종류와 완료 기준을 시작 전에 고정한다. 참가자별 실행 순서를 바꾸고 앞선 방식의 초안을 다음 방식에 복사하지 않는다. 한 사람의 반복 경험이 결과에 영향을 줄 수 있다.

저장소에서 아래 명령을 실행한다. `$private`은 Git 바깥의 소유자 전용 폴더, `$pilot`은 아래 스크립트다. 각 방식의 첫 작성부터 최종 검토까지 기록한다. 도구 응답 대기는 시간에 포함하고 개인 휴식만 `pause`, `resume`으로 뺀다. 관찰자가 `entry experience`처럼 입력 종류를 기록한 뒤 `finish`로 종료한다. 반복 입력은 같은 종류의 두 번째 이후 입력 횟수다. 같은 실제 값을 두 번 입력했는지는 따로 관찰해야 한다.

```sh
pilot=verification/copilot-040/workflow-study/personal_pilot.py
python "$pilot" observe A --notice "$private/notice.txt" --portfolio "$private/career.pdf" --log "$private/A.jsonl"
```

방식마다 최초 DOCX와 사람이 수정한 최종 DOCX를 별도 폴더에 보관한다. 두 폴더 모두 `resume.docx`, `cover_letter.docx`, `experience.docx`, `portfolio.docx`를 사용한다. 사람이 직접 수정한 경우에만 두 옵션을 함께 지정한다. 수정량은 문서 본문에서 추가 및 삭제한 문자 수다. 서식 변경과 키 입력 횟수는 별도 지표다. 관찰 로그가 없으면 시간과 수정량은 미측정으로 남는다.

```sh
python "$pilot" score A --notice "$private/notice.txt" --portfolio "$private/career.pdf" --log "$private/A.jsonl" --human-edited-from "$private/A-first" --human-final "$private/A-final" > "$private/A.json"
python "$pilot" compare "$private/A.json" "$private/B.json" "$private/C.json"
```

B와 C도 같은 원본으로 실행한다. 관찰이 끝난 방식의 JSON만 비교 명령에 주면 나머지는 `null`로 표시한다. 도구는 공고와 개인 자료의 지문으로 동일 과업을 확인한다. 본문, 지문, 신청 기록과 개별 평가 JSON은 기기에 보관한다. 사실 오류, 근거 없는 주장과 지면 품질은 파일을 가린 상태에서 별도 검토자가 확인한다. [합성 과업의 독립 검토 기준](../verification/copilot-040/workflow-study/README.md), [측정 코드](../verification/copilot-040/workflow-study/personal_pilot.py)
