# 인스타 카드뉴스 자동화 — 설정 가이드

예술과 공간(새 전시 · 예술 공간 · 신진 작가 · 공연 · 머무는 공간 · 공모전)을 소개하는 한영 병기 카드뉴스를 **자동으로 만들고 → 메일로 승인받고 → 승인하면 인스타에 게시**하는 워크플로우입니다.
모두 GitHub Actions 위에서 돌아가서 컴퓨터를 켜 둘 필요가 없습니다.

```
[Actions에서 직접 실행]  (평일 자동 예약은 API 비용 때문에 꺼 둠)
        │
        ▼
1. 정보 수집 ── Gemini + 구글 검색 (실패하면 Claude 웹 검색)
        │       공식 출처의 사실·날짜·링크만 모음
        ▼
2. 문구 작성 ── Claude: 큐레이터 톤, 5~8장 구성 + 캡션 + 해시태그
        ▼
3. 카드 그리기 ── cards.json → HTML 한 파일 → 헤드리스 크로미움으로 1080×1350 JPEG 캡처
        ▼
4. 승인 요청 ── GitHub 이슈가 열리고, GitHub 이 내 메일로 미리보기·캡션·출처를 보냄
        │
        ├─ 메일에 "승인" 답장  → 5. 인스타 캐러셀 게시 → 게시 링크를 다시 메일로
        ├─ "수정: 고칠 내용"   → 반영해 다시 만들고 새 미리보기 메일
        └─ "반려"              → 게시 없이 닫기
```

> 승인 답장이 오기 전에는 절대 게시되지 않습니다. 저장소 주인(본인) 계정의 답장만 받습니다.

---

## 폴더 구성

| 경로 | 내용 |
|---|---|
| `config.yaml` | 계정 아이디, 분류 6가지, 톤, 장 수, 모델 이름 |
| `theme.json` | 카드 디자인 값 (색·서체·글자 크기·배경 이미지) |
| `templates/slides.css` | 카드 배치 (여백·그라데이션·구분선) |
| `src/gather.py` | 1단계 정보 수집 |
| `src/photos.py` | 사진 이용 조건 확인 (통과한 것만 사용) |
| `data/venues.json` | 무료 사진이 있는 장소와, 직접 보고 골라 둔 사진 목록 (더하거나 뺄 수 있음) |
| `src/venues.py` | 장소 사진 찾기 (위키미디어 공용, Openverse·Flickr) |
| `src/write.py` | 2단계 문구 작성 (한국어·영어) |
| `src/render.py` | 3단계 카드 그리기 (HTML 만들기 + 캡처) |
| `src/publish.py` | 5단계 인스타 게시 |
| `src/pipeline.py` | 위 단계를 묶어 실행 |
| `.github/workflows/draft.yml` | 초안 만들기 + 승인 요청 |
| `.github/workflows/approve.yml` | 메일 답장(승인/수정/반려) 처리 |
| `.github/workflows/refresh-token.yml` | 인스타 토큰 매달 점검 |
| `samples/sample-cards.json` | 디자인 확인용 예시 카드 (실제 전시 아님) |
| `preview/sample-preview.jpg` | 예시 카드 저해상도 미리보기 |
| `skills/art-cardnews-curator/SKILL.md` | 채팅에서 카드뉴스를 같은 규칙으로 만들 때 쓰는 Claude 스킬 |

---

## 준비물

1. **GitHub 계정**
2. **인스타그램 프로페셔널 계정** (비즈니스 또는 크리에이터) — 앱 설정 > 계정 유형에서 전환
3. **Meta 개발자 계정** — https://developers.facebook.com
4. **Anthropic API 키** — https://platform.claude.com 의 API Keys
5. **Gemini API 키** (선택, 권장) — https://aistudio.google.com 의 Get API key
   없으면 Claude 웹 검색으로 정보를 모읍니다.

---

## 1단계. GitHub 저장소 만들기

1. GitHub 에서 **New repository** → 이름 예: `insta-cardnews` → **Public** 으로 만들기
2. 이 폴더의 파일을 모두 올리기 (`.github` 폴더 포함)
   - 웹에서: 저장소 첫 화면 **Add file → Upload files** 로 폴더째 끌어다 놓기
   - 또는 터미널: `git init && git add . && git commit -m init && git remote add origin <주소> && git push -u origin main`

> **왜 공개(Public) 저장소인가요?**
> 인스타그램은 이미지를 "누구나 열 수 있는 주소"에서 직접 내려받아 게시합니다. 공개 저장소의 이미지 주소(raw.githubusercontent.com)를 그대로 쓰기 때문에 공개여야 합니다. API 키·토큰은 Secrets 에 들어가서 공개되지 않지만, **초안 카드 이미지와 문구는 승인 전에도 저장소에서 보입니다.**
> 초안까지 숨기고 싶으면 나중에 이미지 저장소를 Cloudinary 같은 곳으로 바꾸면 됩니다.

## 2단계. 승인 메일 받도록 GitHub 알림 켜기

1. GitHub 오른쪽 위 프로필 → **Settings → Notifications**
2. **Participating, @mentions and custom** 에서 **Email** 체크
3. 저장소 첫 화면 오른쪽 위 **Watch → All Activity** (또는 Participating)

이렇게 하면 초안이 만들어질 때마다 미리보기가 담긴 메일이 옵니다. 그 메일에 **답장**하면 GitHub 이 이슈 댓글로 올려 주고, 워크플로우가 그 첫 줄을 읽습니다.

## 3단계. 인스타 게시 권한(토큰) 만들기

2026년 말 기준으로 새로 만든 앱은 **Unified login** 방식을 씁니다. 화면 이름이 다르면 화면 안내를 따라 주세요.

1. https://developers.facebook.com → **내 앱 → 앱 만들기** → 이용 사례 **Instagram에서 메시지 및 콘텐츠 관리** 선택
2. 앱 대시보드 → **이용 사례 → 맞춤 설정 → API setup with Unified login** 에서 **비즈니스 포트폴리오** 연결 (없으면 새로 만들기)
3. **구성(configuration)** 만들기: 권한에 `instagram_basic`, `instagram_content_publish` 가 있는지, 토큰 만료가 어떻게 되어 있는지 확인
4. **액세스 토큰 생성 → 계정 추가** 로 내 인스타 계정(**프로페셔널 + 공개 계정**만 가능)을 **Instagram Tester** 로 초대
5. 인스타 웹에서 **설정 → 웹사이트 권한 → 앱 및 웹사이트 → 테스터 초대** 를 수락
6. **Generate token** 으로 토큰 만들기 → 이게 `IG_ACCESS_TOKEN` (**한 번만 보이니** 바로 4단계의 Secrets 에 넣기)
7. **IG_USER_ID** 확인: PowerShell 에서 아래를 실행하고 토큰을 붙여 넣으면 `id` 와 `username` 이 보입니다 (토큰은 화면과 기록에 남지 않음)
   ```powershell
   $s = Read-Host '토큰' -AsSecureString; $p = [Net.NetworkCredential]::new('', $s).Password; (Invoke-RestMethod 'https://graph.facebook.com/v27.0/me/assigned_instagram_accounts?fields=id,username' -Headers @{ Authorization = "Bearer $p" }).data; Remove-Variable s, p
   ```

> 본인이 소유·관리하는 계정에만 게시할 때는 앱 검수(App Review)가 필요 없습니다(Standard Access).
> 페이스북 페이지는 필요 없지만 비즈니스 포트폴리오는 필요합니다.

## 4단계. 비밀 값(Secrets) 넣기

저장소 → **Settings → Secrets and variables → Actions → New repository secret**

| 이름 | 값 | 필수 |
|---|---|---|
| `ANTHROPIC_API_KEY` | Anthropic API 키 | 필수 |
| `GEMINI_API_KEY` | Gemini API 키 | 권장 |
| `IG_ACCESS_TOKEN` | 3단계 6번 토큰 | 필수 |
| `IG_USER_ID` | 3단계 7번 `id` | 필수 |

그다음 **Settings → Actions → General → Workflow permissions** 에서 **Read and write permissions** 선택 → Save.

## 5단계. 설정 고치기 (`config.yaml`)

- `account.handle` → 내 인스타 아이디 (예: `@art.curation.kr`)
- `categories` → 분류와 찾는 기준. 돌아가며 한 편씩 만듭니다.
- 자동 예약은 꺼 두었습니다. 켜려면 `.github/workflows/draft.yml` 의 `schedule` 두 줄에서 `#` 을 지우세요. 평일 오전 10시(한국 시간)이고, 주 2회로 줄이려면 `"0 1 * * 1,4"` (월·목).
- 평소에는 `research/` 의 리서치 파일로 내 컴퓨터에서 초안을 만듭니다. `drafts/<id>/` 를 main 에 푸시하면 `request-approval.yml` 이 승인 메일을 보내고, API 비용은 들지 않습니다.
- Drive 의 `.gdoc` 바로가기는 본문이 없고 이메일이 들어 있어 커밋하지 않습니다. 본문을 `.md` 로 저장해 올립니다.
- `GEMINI_API_KEY` 는 결제가 연결된 프로젝트여야 구글 검색을 쓸 수 있습니다(무료 등급은 사용 불가). 없으면 Claude 가 대신 수집합니다.
- `models.gather` 의 Gemini 모델 이름은 구글이 자주 바꿉니다. 실패하면 Claude 로 대신 수집하고 메일에 메모가 남으니, 그때 AI Studio 에서 이름을 확인해 바꿔 주세요.
- Gemini 키가 없으면 웹 조사는 `models.research` 의 Claude 모델이 합니다. 토큰을 가장 많이 쓰는 단계라 저렴한 모델로 둡니다. 단계별 토큰 사용량은 Actions 실행 기록에 "사용량"으로 남습니다.

## 6단계. 토큰 점검 (자동)

Unified login 토큰은 기본이 만료 없음입니다(구성에서 60일로 정할 수도 있음). `refresh-token.yml` 이 매달 1일 토큰이 아직 쓸 수 있는지 확인하고, 쓸 수 없으면 실패 알림 메일이 옵니다. 그때 3단계에서 토큰을 새로 받아 `IG_ACCESS_TOKEN` 을 바꿔 주세요.

## 7단계. 첫 실행

1. 저장소 → **Actions** → **카드뉴스 초안 만들기** → **Run workflow**
   - 분류를 고르거나, 주제를 직접 적을 수 있습니다 (비우면 차례대로)
2. 몇 분 뒤 메일이 옵니다: 카드 미리보기 · 캡션 · "게시 전에 확인해 주세요" 목록 · 출처 링크
3. 처음에는 **`수정: 표지 제목을 더 짧게`** 처럼 수정이나 **`반려`** 로 흐름을 먼저 확인해 보세요.
4. **`승인`** 이라고 답하면 실제로 공개 게시됩니다. 게시가 끝나면 게시 링크가 담긴 메일이 옵니다.

답장 규칙은 첫 줄만 봅니다.
- `승인` / `승인합니다` / `approve` → 게시 (첫 줄이 딱 이 말일 때만. "승인 안 함"은 게시하지 않음)
- `수정: ...` → 다시 만들기. 둘째 줄부터 써도 함께 반영 (인용된 원래 메일 줄은 무시)
- `반려` → 닫기

---

## 디자인 바꾸기

지금 템플릿 구성 (매거진 디자인, 한영 병기):
- 모든 장에 사진을 꽉 채우고 아래쪽만 어둡게. 글은 아래쪽 한 덩어리로, 한국어를 크게, 영어를 바로 아래 작게
- **표지**: 분류 + 두 줄 제목 + 영어 제목 / **정보**: 얇은 선으로 나눈 3~4줄 / **마지막 장**: 할 일 한 가지 + 출처
- 주제는 무료 사진이 넉넉한 장소(`data/venues.json`)에서 고릅니다. 사진이 4장보다 적으면 한 번 다른 주제로 바꾸고, 그래도 없으면 초안을 만들지 않고 멈춥니다(실행 실패로 표시). 주제를 직접 정했을 때는 1장만 있어도 만듭니다.
- 서울연구원 자료실이 자동 내려받기를 막으면(로봇 확인 요구) 위키미디어 사진이 있는 국내외 장소만 씁니다. 쓸 장소가 한 곳뿐인 분류는 건너뛰고('예술 공간'은 제외), 남은 분류가 없으면 유료 조사 전에 멈춥니다.
- 앞 장은 모두 다른 사진, 마지막 장은 표지 사진을 흑백으로 씁니다. 장 수는 구한 사진 수에 맞춥니다(최소 5장).
- 사진이 모자란 장은 카드에 있는 사진을 번갈아 다른 부분으로 쓰고 승인 메일에 알리며, 사진이 한 장도 없으면 짙은 단색이 됩니다.
- 글자가 넘치면 크기를 줄이고(표지 88→72px, 본문 36→32px), 그래도 넘치면 승인 메일에 표시됩니다.

**사진 넣기**: 사용 허락받은 사진을 GitHub 저장소의 `drafts/<초안 이름>/` 폴더에 올리고(예: `cover.jpg`), 승인 메일에
`수정: 표지 사진은 cover.jpg 로` 처럼 답장하면 그 사진으로 다시 만듭니다.

- 색·글자 크기: `theme.json` 의 `colors`, `sizes`
- 서체: `theme.json` 의 `font_css`(웹폰트 주소)와 `fonts`(제목 title · 본문 body · 장 번호 latin)를 함께 바꾸면 모든 장에 똑같이 적용됩니다. 서체를 내려받지 못하면 다른 글꼴로 찍지 않고 멈춥니다.
- 내 컴퓨터에서 미리보기만 보기:
  ```
  pip install -r requirements.txt
  python -m playwright install chromium
  python src/render.py samples/sample-cards.json --preview
  ```
  `samples/preview.jpg` 에 작은 미리보기가 생깁니다. `--preview` 를 빼면 `cards.html`(브라우저에서 바로 열리는 한 파일)과 게시용 JPEG 까지 만듭니다.

## 비용 (대략)

- GitHub Actions: 공개 저장소는 무료
- Claude (`claude-opus-5-6`): 문구 작성은 한 편에 대략 0.1~0.2달러. 웹 검색과 사진 조건 확인까지 Claude 가 하면 한 편에 0.5~2달러 정도로 예상합니다(실측 전).
- Gemini: 구글 검색은 유료 등급에서만 되고, 매달 일정량까지 무료입니다 (구글 정책에 따라 다름)
- 인스타 게시: 무료. API 게시는 하루(24시간) 수십 건 한도가 있어 하루 1건이면 걱정 없습니다.

> Claude Opus 5.6 은 Anthropic 계정의 30일 데이터 보관 설정이 필요합니다(기본값). 거절 응답이 나올 때 다른 모델로 자동 재시도하는 설정(`fallbacks`)을 켜 두었습니다.

## 지켜야 할 것

- **사진**: 수익화를 목표로 하므로 상업적 이용, 변경, 재배포를 모두 허락하는 사진만 자동으로 씁니다.
  - 자동 사용: 공공누리 0·1유형, CC0, 퍼블릭 도메인, CC BY. 코드가 페이지를 열어 표시를 다시 확인하고 출처를 카드와 캡션에 넣습니다.
  - 쓰지 않음: 공공누리 2·3·4유형, CC BY-SA·NC·ND, 조건이 불분명한 사진
  - 허락 필요: 보도·홍보용 사진, 작품·사람·공연 장면이 찍힌 사진. 승인 메일에 후보와 이유만 적습니다.
  - 장소 사진: 전시·공연이 열리는 건물 사진을 서울연구원 '사진으로 본 서울', 위키미디어 공용, Flickr 에서 찾습니다. 이름이 정확히 맞는지 보고, 조건을 원래 페이지에서 다시 확인하고, 작품이나 사람이 크게 찍힌 것은 뺍니다. 목록에 있는 장소는 미리 골라 둔 사진을 쓰고, 처음 보는 사진만 Claude 가 봅니다.
  - 사진의 이용 조건은 사진가의 권리만 풀어 줍니다. 건물과 실내 디자인의 권리, 시설의 촬영 규정은 따로 확인해야 할 수 있습니다.
  - 자동 확인이 법률 판단을 대신하지는 않습니다. 승인 전에 링크를 한 번 열어 확인해 주세요.
- **사실 확인**: 메일의 "게시 전에 확인해 주세요" 목록과 출처 링크를 보고 날짜·금액을 한 번 확인한 뒤 승인해 주세요. AI 수집은 틀릴 수 있습니다.
- **두 번 게시 방지**: 이미 게시한 초안은 다시 승인해도 게시하지 않습니다.

## 문제 해결

| 증상 | 원인과 해결 |
|---|---|
| 메일이 안 옴 | 2단계 알림 설정 확인. 이슈 탭에 승인 요청이 열렸는지 확인 |
| 답장했는데 반응 없음 | 저장소 주인 계정으로 답장했는지, 첫 줄이 `승인`/`수정:`/`반려` 인지 확인. Actions 탭에서 "카드뉴스 승인 처리" 실행 기록 확인 |
| 게시 실패: 이미지를 가져오지 못함 | 저장소가 비공개(Private)면 인스타가 이미지를 못 받습니다 → Public 으로 |
| 게시 실패: 토큰 오류 (190) | 토큰 만료 → 3단계에서 새 토큰 → `IG_ACCESS_TOKEN` 교체 |
| 수집 메모에 "Gemini 실패" | 모델 이름 변경 또는 무료 한도 초과 → `config.yaml` 의 `models.gather` 확인 |
| 문구 작성 실패 | Actions 에서 다시 실행. 계속되면 `ANTHROPIC_API_KEY` 와 크레딧 확인 |
