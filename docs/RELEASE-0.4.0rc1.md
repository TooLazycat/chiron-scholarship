# v0.4.0rc1 로컬 출시 후보

공통 포트폴리오에 확인해 둔 경험을 등록하면 승인된 로컬 AI 클라이언트에 기업 공고 URL이나 공고문을 주고 지원 서류를 요청할 수 있다. 소유자는 개인 stdio 연결에 서류 준비 권한을 먼저 부여한다. 결과에서 로컬 검토 화면을 열어 서류와 미확인 자격을 확인한다. 작업 ID로 같은 지원서를 이어갈 수 있다. 사용자가 마지막 제출을 맡는다. [지원 준비 안내](https://github.com/jhchoi0309/Project-CHIRON/blob/main/docs/APPLICATION-COPILOT.md)

이 패키지의 버전은 `0.4.0rc1`이다. 현재 일반 설치와 업데이트에 사용하는 공개 알파는 v0.3.3이다. 실제 채용 사이트의 자동 입력, 실제 지원자의 교정량과 시간 절감, 팀원 보관 독립 평가는 별도 검증 대상이다. [공개 설치본](https://github.com/jhchoi0309/Project-CHIRON/releases/tag/v0.3.3)

## 확인한 사용 범위

두 합성 기업에 대해 일반 이력서, 자기소개서, 경험 및 직무기술서와 포트폴리오를 PDF와 DOCX로 생성했다. 문서 16개를 다시 열고 자기소개서 네 문항의 분량을 대조했다. 기술서와 블라인드 자기소개서를 포함한 지면 시험에서는 두 형식의 출력 12쪽에서 회사명과 직무, 한글, 표와 쪽 넘김을 확인했다. 편집용 DOCX를 볼 때는 지정된 한글 글꼴이 필요할 수 있다. [합성 지원 과업](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/workflow-study), [실제 출력 지면](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/layout)

같은 실제 장학 공고 10건과 합성 프로필 7개에서 개발 기준과 일치한 판정은 39건에서 44건으로 늘었다. 65건은 여전히 정보나 근거가 부족해 확인이 필요하다. 적격으로 확정할 수 있는 사례가 없는 이 자료에서 적격 회수율은 측정할 수 없다. 문체를 다듬을 때는 원문, 수치와 기여 주체를 검증한다. 의미가 달라졌을 수 있는 구절은 사용자가 직접 검토한다. [공고별 판정 근거](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/real-eligibility/necessary-study), [지원 서류 윤문 비교](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/writing)

## 설치 파일과 업데이트

제품 커밋은 `94a33c3`이며 설치 ZIP의 SHA-256은 `922ed9cba600329840df42189d77b74ad4cc2eea5bc88b5d78d267197a0b69df`다. macOS에서 v0.3.3과 직전 개발판을 각각 설치한 뒤 RC1으로 업데이트해 기존 프로필, 지원서와 클라이언트 권한을 대조했다. 개발판에서 생성해 둔 지원 서류 8개의 지문은 업데이트 뒤에도 일치했다. [설치 패키지와 버전별 검증](https://github.com/jhchoi0309/Project-CHIRON/tree/main/verification/copilot-040/rc1-packaging)
