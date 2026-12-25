# 깃허브 스킬·도구 검토 (2026-12-24)

검토용으로만 내려받아 읽었고, 이 워크플로우에 그대로 넣은 코드는 없습니다.

| 이름 | 하는 일 | 라이선스 | 관리 상태 | 판단 |
|---|---|---|---|---|
| [bear2u/my-skills — card-news-generator(-v2)](https://github.com/bear2u/my-skills) | 한국어 카드뉴스 Claude 스킬. 파이썬(PIL)으로 카드 이미지 생성, 배경 이미지 지원 | README 에 MIT 표기 | 마지막 수정 2026-06 | 참고만. 600×600 정사각이라 인스타 세로(1080×1350)와 안 맞고, 스크립트·폰트 파일이 함께 있어 SKILL.md 하나로 저장할 수 없음 |
| [marcolang/marketing-skills — instagram-carousel](https://github.com/marcolang/marketing-skills) | HTML 로 캐러셀을 디자인하고 Playwright 로 1080×1350 PNG 내보내기. 색 체계·서체 짝 가이드가 좋음 | 라이선스 파일 없음 | 마지막 수정 2026-04 | 참고만. 라이선스가 없어 내용을 옮겨 쓸 수 없고, 기본 언어가 포르투갈어 |
| [anthropics/skills — frontend-design, canvas-design](https://github.com/anthropics/skills) | Anthropic 공식 디자인 스킬 (웹 디자인, 포스터·그래픽) | Apache-2.0 | 활발 (2026-12-22 수정) | 채팅에서 템플릿 디자인을 새로 짤 때 유용. canvas-design 은 폰트 파일이 함께 있어 SKILL.md 하나로는 저장 불가 |
| n8n 공식 템플릿 (예: 리서치→캐러셀→Slack 승인→게시) | 노코드로 비슷한 흐름 구성 | n8n 템플릿 | 활발 | 채택 안 함. n8n Cloud 는 유료, 직접 설치는 서버가 필요. GitHub Actions 는 공개 저장소에서 무료 |
| Instagram 공식 Content Publishing API | 캐러셀 게시 (컨테이너 → 캐러셀 → 게시) | — | 공식 | 별도 라이브러리 없이 `src/publish.py` 에서 직접 호출 |

## 대신 만든 것
- `skills/art-cardnews-curator/SKILL.md` — 계정 톤·사실 확인·카드 구성·cards.json 형식을 담은 스킬. 파일 하나라 Claude 설정의 스킬 메뉴에서 그대로 올릴 수 있습니다.
