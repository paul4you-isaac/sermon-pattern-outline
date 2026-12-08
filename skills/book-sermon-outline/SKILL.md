---
name: book-sermon-outline
description: 설교집 한 권(md·EPUB)을 받아 설교 패턴 유형(P1 구조·P2 수사·P3 예화·인용·P4 신학·복음 움직임)을 도출하고, 사용자 승인 후 각 설교를 패턴 슬롯에 맞춘 한국어 STE 개조식 아웃라인과 HTML 뷰어로 정리하는 스킬. 같은 설교자의 여러 책에서 공통 패턴도 종합한다. 트리거 - "/book-sermon-outline", "설교집 패턴 분석", "설교집 아웃라인", "설교 패턴 아웃라인", 설교집/책 파일 경로 + 패턴/아웃라인 키워드 조합. 예) 팀 켈러 『탕부 하나님』 패턴 분석해서 아웃라인 만들어줘. 유튜브 영상은 youtube-sermon-outline을 쓴다.
---

# 설교집 아웃라인

설교를 직접 분석하거나 아웃라인을 쓰지 않는다. 입력 변환·장 분할(STEP 1), 승인 게이트, 상태 관리, 최종 보고(STEP 5)만 직접 하고, STEP 2~4는 에이전트에 맡긴다.

- `PLUGIN` = 이 스킬이 들어 있는 플러그인 루트. `${CLAUDE_PLUGIN_ROOT}`가 있으면 그 값, 없으면 이 `SKILL.md`의 실제 위치에서 두 단계 위 폴더.
- 상태 저장소는 `<작업폴더>/00_진행상황.md` 하나. 모든 상태 변경은 `scripts/progress.py`로 함.
- **에이전트 호출**: `pattern-analyst`·`outline-writer`·`ste-reviewer`·`corpus-synthesizer`가 에이전트 목록에 있으면 그 이름으로 호출함. 없으면 general-purpose 에이전트에게 "`$PLUGIN/agents/<이름>.md`를 읽고 그대로 따르라"고 맡김. 아웃라인을 쓴 에이전트와 검수하는 에이전트는 서로 달라야 함.
- **모든 결과물과 사용자 보고는 한국어로 씀.**

## 재진입

작업 폴더에 `00_진행상황.md`가 있으면 처음부터 하지 않는다.

```bash
python3 "$PLUGIN/scripts/progress.py" next "<작업폴더>"
```

출력된 단계(STEP1 / STEP2 / GATE / STEP3 …)부터 이어간다. STEP 2가 끝났어도 승인이 없으면 `GATE`가 나온다.

## STEP 0 — 작업 폴더 준비

1. 입력 경로와 책 제목·설교자를 확인함. 작업 폴더 = 입력 파일과 같은 위치 또는 현재 폴더의 `<책제목>_패턴아웃라인/`.
2. `python3 "$PLUGIN/scripts/progress.py" init "<작업폴더>" --book "<제목>" --preacher "<설교자>" --input "<입력>"`

## STEP 1 — 입력·분할 (오케스트레이터 직접)

1. 입력 판별
   - `.md` 파일: 그대로 사용 → 3번에서 기본 방식(신호 감지)으로 분할
   - `.epub`: `python3 "$PLUGIN/scripts/epub_to_md.py" "<책.epub>" "<작업폴더>/_book.md"`로 바꿈 → 3번에서 `--split-on h2`를 붙임
   - PDF: 이 플러그인은 PDF를 바꾸지 않음. 쓸 수 있는 변환 스킬(`pdf-ocr-to-md`, `book-ocr-to-md` 등)이 있으면 그것으로 md를 만들고, 없으면 사용자에게 md 변환을 요청하고 멈춤.
2. `progress.py set "<작업폴더>" STEP1 진행`
3. `python3 "$PLUGIN/scripts/split_chapters.py" "<책.md>" "<작업폴더>" --title "<제목>"` (EPUB에서 온 md는 `--split-on h2` 추가)
   - 머리말·감사의 글·주·색인 같은 설교가 아닌 장은 분석 대상에서 빠짐.
   - 종료 코드 3이면 대상 장이 2개 미만 → **단일 설교 책**. 유형을 나누지 않고 `02_단일설교메모.md`(P1~P4 관찰)로 정리한 뒤, 사용자에게 알리고 아웃라인 1편만 씀. 메모의 형식은 관찰 노트(`output-templates.md`)와 같음.
   - 공저 책이면 사용자에게 어느 장이 다른 저자의 글인지 확인하고, 그 장은 `boundaries.json`에서 `include: false`로 뺌.
4. 출력된 장 목록(번호·줄 범위·분량·제목)을 사용자에게 보여 주고 **AskUserQuestion**으로 확인받음: [이대로 진행 / 경계·제목 수정].
   - 수정이면 `boundaries.json`의 `start`·`end`·`title`·`include`를 고치고 `--boundaries`로 다시 실행. OCR 본은 장 번호 헤딩이 빠지는 일이 많으므로 차례(목차)와 대조해서 고침.
5. `progress.py set "<작업폴더>" STEP1 완료 --note "설교 N장, 제외 …"`

## STEP 2 — 패턴 분석 (pattern-analyst 에이전트)

1. `progress.py set "<작업폴더>" STEP2 진행`
2. `pattern-analyst` 에이전트를 호출함. 넘길 것: 작업폴더 절대 경로, PLUGIN 경로, (수정 요청이면) 수정 내용과 범위.
3. 에이전트 보고를 받은 뒤 직접 확인:
   ```bash
   python3 "$PLUGIN/scripts/check_profile.py" "<작업폴더>"
   ```
   실패하면 실패 목록을 붙여 에이전트에 한 번 더 맡김. 두 번째도 실패하면 사용자에게 보고하고 멈춤.
4. `progress.py set "<작업폴더>" STEP2 완료 --note "유형 N개"`

## ⛔ GATE — 패턴 승인 (생략 불가)

1. `02_패턴프로필.md`의 요약·유형별 정의·슬롯·장별 배정표를 사용자에게 보여 줌 (분석 메모 포함).
2. **AskUserQuestion**: [승인 / 수정 요청 / 유형 수 변경(2~3 범위)]
   - 사용자가 "자동으로 진행"을 미리 말했어도 이 질문을 함.
3. 승인 → `progress.py approve "<작업폴더>"` 후 STEP 3로.
4. 수정 요청 / 유형 수 변경 → 그 내용을 pattern-analyst에 넘겨 STEP 2를 해당 부분만 다시 함 → 다시 GATE.
5. STEP 3에 들어가기 전에 반드시 확인:
   ```bash
   python3 "$PLUGIN/scripts/progress.py" gate "<작업폴더>"   # 종료 코드 1이면 STEP 3 금지
   ```

## STEP 3 — 아웃라인 (outline-writer 에이전트)

1. `progress.py gate "<작업폴더>"`가 0으로 끝나는지 확인하고 `progress.py set "<작업폴더>" STEP3 진행`
2. 아웃라인 스타일을 AskUserQuestion으로 한 번 물음. 사용자가 이미 말했으면 묻지 않음.
   - `기본` (추천): `## Ⅰ` → `1.` → `가.` 슬롯 개조식
   - `논증`: `## Ⅰ` → `1.` → `1)` → `-`. 주장·반문·근거·전환·대안 순서로 논증 흐름을 따라감 (`references/output-templates.md` 「논증 스타일」)
   고른 스타일은 `progress.py set "<작업폴더>" STEP3 진행 --note "스타일: <기본|논증>"`으로 기록함.
3. `outline-writer` 에이전트를 호출함. 넘길 것: 작업폴더 절대 경로, PLUGIN 경로, 스타일. 장이 많으면 장 범위를 나눠 여러 번 호출함.
4. 직접 확인: `python3 "$PLUGIN/scripts/check_outline.py" "<작업폴더>"`. 실패하면 실패 목록을 붙여 한 번 더 맡김.
5. `progress.py set "<작업폴더>" STEP3 완료 --note "아웃라인 N편, 스타일: <기본|논증>"`

## STEP 4 — STE 검사 (ste-reviewer 에이전트)

1. `progress.py set "<작업폴더>" STEP4 진행`
2. `ste-reviewer` 에이전트를 호출함 (회차 1). 아웃라인을 쓴 에이전트와 다른 에이전트여야 함.
3. `04_STE검사보고.md`의 `되돌림` 목록(의미가 바뀌는 수정)이 있으면 outline-writer에 넘겨 고치게 하고, ste-reviewer를 한 번 더 호출함 (회차 2).
4. 프로필과 다르게 쓴 장이 있다는 권고가 나오면 사용자에게 보여 주고 [변형으로 표시 / 그대로 둠]을 물음.
5. `progress.py set "<작업폴더>" STEP4 완료 --note "잔여 위반 N"`

## STEP 5 — 뷰어와 최종 보고

1. 뷰어와 단독 HTML을 만듦:
   ```bash
   python3 "$PLUGIN/scripts/build_viewer.py" "<작업폴더>" --title "<책 제목> 설교 아웃라인" --out "<작업폴더>/outline_viewer.html"
   python3 "$PLUGIN/scripts/build_viewer.py" "<작업폴더>" --title "<책 제목> 설교 아웃라인" --standalone --out "<작업폴더>/<책제목>_설교_아웃라인.html"
   ```
2. `progress.py set "<작업폴더>" STEP5 완료`
3. 보고: 유형별 장 수, 아웃라인 파일 수, 잔여 위반 수, 변형으로 표시한 장, 결과물 경로.

## 여러 책에서 설교자 공통 패턴 만들기

같은 설교자의 책 2권 이상이 GATE 승인까지 끝났고 사용자가 요청하면 `corpus-synthesizer` 에이전트를 호출함. 넘길 것: 코퍼스 폴더(책별 작업 폴더의 상위), PLUGIN 경로, 제외할 책. 결과 `00_설교자공통패턴.md`는 `check_corpus.py`로 확인하고, 사용자 승인을 받은 뒤에만 아웃라인의 `공통 유형`에 씀.
