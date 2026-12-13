# 작업별 기준 문서

현재 동작을 바꿀 때는 아래 문서 한 곳에서 시작한다. 개인 결정과 권한은 현재 요청과 저장소 규칙을 먼저 확인한다.

| 판단할 일 | 기준 문서 |
|---|---|
| 개인 코딩 기준을 언제 저장하고 바꿀지 | [내 jstack](../plugins/jstack/skills/refresh-jstack/personal.md) |
| 언제 왜 하는지 물을지, 목표를 어떻게 제안할지 | [의도와 목표](../plugins/jstack/skills/in-your-own-words/SKILL.md) |
| 어떤 항목을 모아 묻고 무엇을 직접 선택해야 하는지 | [질문과 결정](../plugins/jstack/skills/policy-qa/SKILL.md) · [입력 예](../plugins/jstack/skills/policy-qa/examples.md) |
| 설계안을 몇 개 비교할지 | [서버 설계](../plugins/jstack/skills/arena/SKILL.md) |
| 구현을 맡긴 뒤 어디까지 준비할지 | [최종 검토 준비](../plugins/jstack/skills/j-mode/playbooks/autonomous-run.md) |
| PR에 답하거나 대화를 닫아도 되는지 | [리뷰 대응](../plugins/jstack/skills/j-mode/playbooks/review-response.md) |
| 기존 오류를 별도 PR로 처리할지 | [버그 수정](../plugins/jstack/skills/j-mode/playbooks/bug-fix.md) |
| 실험 코드를 지워도 되는지 | [실험 종료](../plugins/jstack/skills/principle-experiments-stay-contained/SKILL.md) |
| 기존 기능의 담당 위치와 실행 근거를 찾을 때 | [작업별 원칙](../plugins/jstack/skills/j-mode/principles.md) |
| 사용자 선호를 더 파악할 때 | [인터뷰](../plugins/jstack/skills/policy-qa/interview.md) |

## 참고한 작업 방식

| 자료 | 가져온 기준 |
|---|---|
| ayghri의 [i-have-adhd](https://github.com/ayghri/i-have-adhd/blob/658a9d0ff51e087300d864d8fa3569426337f997/skills/i-have-adhd/SKILL.md) | 핵심부터 말하고 지금 할 일을 짧게 보여 준다. 일반 설명은 작은 덩어리로 나누고 질문은 [질문과 결정](../plugins/jstack/skills/policy-qa/SKILL.md)에 따라 모은다. |
| Felix Rieseberg의 [Be More Ambitious](https://www.youtube.com/watch?v=ig6qrUzLd1c)와 [발표자의 글](https://felixrieseberg.com/how-to-be-more-ambitious-a-tutorial-for-humans-with-models/) | 요청한 일이 끝난 뒤 어떤 판단이나 행동이 달라져야 하는지 본다. 이미 겪은 사례와 독립된 검사로 더 나은 접근인지 확인한다. |
| Addy Osmani의 [How to write a good spec for AI agents](https://addyosmani.com/blog/good-spec/) | 원하는 결과와 범위를 먼저 잡고, 세부 계획은 확인할 수 있는 단계로 나눈다. |
| pstack [in-your-own-words](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/in-your-own-words/SKILL.md) | 제안한 기능이 실제로 이루려는 목적과 어떻게 이어지는지 내 말로 설명한다. |
| Matt Pocock의 [grill-me](https://github.com/mattpocock/skills/blob/8497ce434abe59d36dc159ef47d46b4f84912c4f/skills/productivity/grill-me/SKILL.md)와 연결된 [grilling](https://github.com/mattpocock/skills/blob/8497ce434abe59d36dc159ef47d46b4f84912c4f/skills/productivity/grilling/SKILL.md) | 지금 답할 수 있는 결정들을 모아 묻고, 실제 답에 따라 다음 질문을 다시 고른다. |
| Multica의 [Karpathy Guidelines](https://github.com/multica-ai/andrej-karpathy-skills/blob/2c606141936f1eeef17fa3043a72095b4765b9c2/skills/karpathy-guidelines/SKILL.md) | 다른 해석이 결과를 바꾼다면 임의로 하나를 고르지 않는다. 각 변경을 요청과 연결하고 검증할 방법을 정한다. |
| Dietrich Gebert의 [Ponytail](https://github.com/DietrichGebert/ponytail/blob/4b36f09c2754e7663f93afe1ee8b79b684e59356/skills/ponytail/SKILL.md) | 기존 기능을 우선 활용한다. 새 코드와 의존성을 줄이면서 영향을 받는 경로와 테스트까지 마친다. |
| pstack [버그 수정](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/poteto-mode/playbooks/bug-fix.md) · [원인 추적](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/principle-fix-root-causes/SKILL.md) | 원인을 보여 주는 실행 근거를 찾는다. 고친 뒤 같은 조건에서 다시 본다. |
| pstack [리팩터링](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/poteto-mode/playbooks/refactoring.md) · [동작 테스트](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/principle-test-behavior-not-implementation/SKILL.md) · [직접 확인](https://github.com/cursor/plugins/blob/c6a1d764ee9eb0308ee099e17c04e566c76128b9/pstack/skills/principle-prove-it-works/SKILL.md) | 먼저 밖에서 볼 수 있는 결과를 테스트로 고정한다. 구조를 바꾼 뒤 같은 테스트를 돌리고 결과를 직접 확인한다. |

독립된 질문을 모아 묻기, 특정 선택에 직접 답받기, 기존 서버 코드를 단계적으로 옮기는 방식은 사용자가 정한 기준이다. 외부 프로젝트의 PR 비율이나 처리 시간은 추정하지 않는다.

위 자료는 작업 원칙을 참고한 출처다. 별도 플러그인을 설치하지 않아도 이 안내와 연결된 jstack 지침만으로 쓸 수 있다. 사용자 요청과 저장소 필수 절차가 우선이다. 사용자 요청에 따라 버그 수정안과 원인 검증을 병행하며, 이를 pstack 원문의 요구로 해석하지 않는다.
