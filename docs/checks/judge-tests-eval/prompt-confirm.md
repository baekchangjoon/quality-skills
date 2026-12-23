# 확인 모드 프롬프트

합친 결과에서 `WebFlowIT.updateOwnerRedirectsAndPersists` 항목 하나만 꺼내 입력으로 줬다. 하위 에이전트(`general-purpose`, `sonnet`) 한 번이다.

```
<스킬 폴더>/SKILL.md 를 읽고 확인 모드로 실행하라. 다른 스킬은 쓰지 말라.

대상 저장소: <spring-petclinic 사본 경로> (로컬 전용이다. H2 인메모리 DB를 쓰고 외부 의존이 없다)
확인할 판정: <판정 하나가 든 JSON 경로>

환경에 대해 알려 둘 것:
- 이 컴퓨터의 기본 java는 11이다. 이 프로젝트는 17 이상이 필요하니 `export JAVA_HOME=$(/usr/libexec/java_home -v 21); export PATH="$JAVA_HOME/bin:$PATH"` 를 쓴다.
- Maven은 오프라인으로 빌드된다 (`mvn -o ...`). 의존성은 로컬 캐시에 있다. 네트워크에서 받지 말라.
- 대상 저장소의 `scripts/run-blackbox.sh` 가 서비스와 테스트를 돌리는 방법을 보여 준다. 포트는 다른 프로세스가 쓰지 않는 것을 직접 골라라.
- 대상 저장소의 작업 트리는 읽기만 하라.

결과 JSON은 <출력 경로> 에 쓰고, 응답으로는 항목별 status만 알려 달라.
```

결과는 `spring-petclinic-confirm.json`에 있다.
