# sermon-pattern-outline

설교집 한 권 또는 유튜브 설교 영상 한 편을 받아 **설교 패턴을 분석**하고, **한국어 개조식 아웃라인**과 HTML 뷰어로 정리하는 Claude Code 플러그인입니다.

- 설교를 대신 쓰지 않습니다. 이미 있는 설교를 읽고 구조를 정리합니다.
- 아웃라인은 ASD-STE100 원칙을 한국어 개조체에 맞춘 규칙(STE-KR)을 따르며, 스크립트로 자동 검사합니다.

## 스킬 3개

| 스킬 | 입력 | 하는 일 |
|---|---|---|
| `sermon-outline` | 유튜브 주소 또는 설교집 파일 | **통합 입구.** 입력을 보고 아래 둘 중 알맞은 절차로 보냄 |
| `youtube-sermon-outline` | 유튜브 주소 (+ 설교 시작 시각) | 자막 받기 → 패턴 분석 → 아웃라인 → HTML |
| `book-sermon-outline` | 설교집 `.md` / EPUB | 장 분할 → 패턴 유형 2~3개 도출 → **사용자 승인** → 장별 아웃라인 → 검수 |

## 설치

```
/plugin marketplace add paul4you-isaac/sermon-pattern-outline
/plugin install sermon-pattern-outline@sermon-pattern-outline
```

필요한 것: Python 3.10 이상, 유튜브 스킬은 `yt-dlp` (`brew install yt-dlp`).

## 바로 써 보기

```
/sermon-outline https://youtu.be/<영상ID> 23:30부터 설교 시작
```

```
/sermon-outline <설교집.epub 경로>
```

자세한 사용법은 **[사용자 매뉴얼(웹)](https://paul4you-isaac.github.io/sermon-pattern-outline/)** 또는 [사용자 매뉴얼(md)](docs/사용자_매뉴얼.md)을 보십시오. 개발 요구사항은 [docs/prd.md](docs/prd.md)에 있습니다.

## 폴더

```
skills/      스킬 3개 (통합 입구 · 유튜브 · 설교집)
agents/      pattern-analyst · outline-writer · ste-reviewer · corpus-synthesizer
scripts/     자막 받기, 장 분할, EPUB 변환, 문체 검사, 구조 검사, 뷰어 생성
references/  패턴 항목(P1~P4), STE-KR 규칙, 출력 형식
templates/   아웃라인 뷰어 틀
tests/       python3 -m unittest discover -s tests
```

## 라이선스

[MIT](LICENSE)
