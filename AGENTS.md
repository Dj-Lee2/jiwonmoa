# AGENTS.md

이 저장소에서 일하는 모든 도구(Claude Code, Hermes, OpenClaw, Codex)가 따르는 규칙.

## 작업 위치

- 원본은 GitHub `Dj-Lee2/jiwonmoa`의 main이다. 공공 GitLab(`gov`)은 같은 기록의 사본이다.
- 작업하는 곳: 로컬 클론 또는 서버의 `/srv/jiwonmoa`(같은 저장소가 연결된 운영 폴더).

## 순서

1. 시작 전에 `git pull --ff-only`로 최신 main을 받는다.
2. `site/app.js`·`site/style.css`를 고쳤으면 `bash deploy/build_assets.sh`로 줄인 파일(`app.min.js`·`style.min.css`, 화면이 실제로 읽는 것)을 다시 만들어 함께 커밋한다(테스트가 어긋남을 잡는다).
   고친 뒤 커밋한다. 메시지는 짧은 제목 한 줄로 쓰고 AI 표기(Co-Authored-By 등)는 넣지 않는다.
3. `git push gov main`(GitLab)을 먼저 하고, 통과하면 `git push origin main`(GitHub). **공공 GitLab이 점검으로 닫힌 동안(2026-11-12~, 재개 일정 미정)은 GitHub에만 올리고, 다시 열리면 `git push gov main` 한 번으로 밀린 커밋을 올린다**(`deploy/check.py`의 `GOV_PAUSED`도 함께 False로). GitLab은 올릴 때 보안 검사(Gitleaks·Semgrep·OSV·Trivy)를 하며 걸리면 push 전체가 거부된다. 거부되면 고쳐서 커밋한 뒤 다시 GitLab부터 올린다.
4. 서버 반영: 로컬에서는 `bash deploy/push.sh`, 서버에서는 `python3 collector/build_site.py`.

## 지키는 것

- `.env`(인증키), `data/`, `site/data/`, `logs/`, `deploy/local.env`는 커밋하지 않는다.
- 서버 IP·계정명 같은 운영 정보를 저장소에 적지 않는다.
- 실명·개인 메일·소속 같은 개인정보를 파일·커밋 메시지에 적지 않는다. 커밋 메일은 GitHub 가림 주소(`…@users.noreply.github.com`)를 쓴다.
- 화면에는 설명 문구를 늘리지 않는다(근거·수집 시각·면책·출처만).
