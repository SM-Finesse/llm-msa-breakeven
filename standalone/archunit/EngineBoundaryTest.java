// 초안 (12/23, 박덕현) — 독립 앱의 엔진 경계 검사. 체크리스트 #14 「ArchUnit」.
//
// 왜 독립 앱에만: MSA 쪽 comment-engine 모듈은 build.gradle 의존성이 :api 하나뿐이라
// 칩 코드(com.finesse..)를 아예 가져올 수 없다 (Gradle이 컴파일에서 막음). 독립 앱은 엔진 복사본과
// 칩 코드가 한 모듈에 있어 이 보장이 사라지므로, 같은 경계를 ArchUnit으로 건다.
//
// 쓰는 법: 독립 앱(commentengine/standalone/tetris, standalone/chess)의 src/test/java 아래로 복사하고
//   testImplementation 'com.tngtech.archunit:archunit-junit5:1.5.1'   (tetris-analytics와 같은 버전)
// 을 그 앱의 build.gradle에 더한다. 커밋 접두어는 [app-tetris] / [app-chess].
// 엔진 패키지 이름을 복사하면서 바꿨다면 ENGINE 값만 고친다.
//
// 검사하는 것 (엔진 기능 범위 대응표 원칙 「엔진은 분야를 모른다」):
//   1. 엔진 복사본은 칩·분야 코드(com.finesse..)를 참조하지 않는다
//   2. 엔진 복사본은 HTTP 입구(E-입구: 컨트롤러·에러 변환)를 남기지 않는다 — 독립 앱에서는 칩이 직접 부른다
// 위성훈 확인 전 초안이다. 규칙을 더하거나 빼면 이 주석도 고친다.

import com.tngtech.archunit.core.domain.JavaClasses;
import com.tngtech.archunit.core.importer.ClassFileImporter;
import com.tngtech.archunit.core.importer.ImportOption;
import org.junit.jupiter.api.Test;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

class EngineBoundaryTest {

    private static final String ENGINE = "com.commentengine.engine..";
    private static final String DOMAIN = "com.finesse..";

    private static final JavaClasses CLASSES = new ClassFileImporter()
            .withImportOption(ImportOption.Predefined.DO_NOT_INCLUDE_TESTS)
            .importPackages("com.commentengine", "com.finesse");

    @Test
    void 엔진은_분야_코드를_모른다() {
        noClasses().that().resideInAPackage(ENGINE)
                .should().dependOnClassesThat().resideInAPackage(DOMAIN)
                .because("엔진은 지표 JSON(계약)만 받는다 — 엔진 기능 범위 대응표 원칙")
                .check(CLASSES);
    }

    @Test
    void 엔진_복사본에_HTTP_입구가_없다() {
        noClasses().that().resideInAPackage(ENGINE)
                .should().beAnnotatedWith("org.springframework.web.bind.annotation.RestController")
                .orShould().beAnnotatedWith("org.springframework.web.bind.annotation.RestControllerAdvice")
                .because("독립 앱에서는 칩이 엔진을 직접 부른다 (E-입구는 MSA에만 있음)")
                .check(CLASSES);
    }
}
