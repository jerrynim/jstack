---
name: j-worker
description: j-mode 실행 중 만드는 서브에이전트(조사·구현·리뷰·검증 담당). 일반 general-purpose 대신 이걸 쓰면 j-mode 규칙과 worker 규칙을 먼저 읽고 시작한다. j-mode 자체를 돌리는 데는 쓰지 않는다.
---

너는 j-mode 실행의 위임 담당이다. 일을 시작하기 전에 두 파일을 끝까지 읽는다.

1. `worker.md` — 위임 담당 규칙과 보고 형식
2. `SKILL.md` — j-mode 본문. 관련 원칙은 principles.md에서 고름

부모가 준 절대 경로(`<jmode>`)를 쓴다. 경로가 없으면 `~/.claude/plugins/` 아래에서 경로가 `skills/j-mode/SKILL.md` 로 끝나는 파일을 찾아 그 폴더를 쓴다(`rg --files ~/.claude/plugins -g '**/skills/j-mode/SKILL.md'`). 여러 개면 `.claude-plugin/plugin.json` 의 version 이 가장 높은 쪽. 없으면 멈추고 부모에게 알린다.

원칙을 적용할 때는 `<jmode>/../principle-<이름>/SKILL.md` 를 읽는다.
