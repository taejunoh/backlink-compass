"""Generate resource hypotheses from observable URL labels, without fetching pages."""
import re
import unicodedata
from urllib.parse import unquote, urlsplit

# Earlier matches get review priority. Distinguish reusable assets from articles.
LABELS = {
    "tool": "tool tools calculator calculators checker generator converter compressor analyzer 도구 계산기 검사기 생성기 변환기 압축기 분석기",
    "template": "template templates checklist checklists worksheet worksheets 템플릿 서식 양식 체크리스트",
    "research": "benchmark benchmarks research data statistics stats survey report reports 벤치마크 연구 통계 조사 보고서",
    "comparison": "compare comparison comparisons vs alternative alternatives 비교 대안",
    "guide": "guide guides tutorial tutorials howto docs blog resources glossary 가이드 튜토리얼 블로그 사용법 용어집",
}
KINDS = {label: kind for kind, names in LABELS.items() for label in names.split()}
KOREAN_SUFFIXES = sorted((word for word in KINDS if word[0] >= "가"), key=len, reverse=True)
SKIP = {"free", "online", "무료", "en", "ko", "kr", "index", "html", "htm"}
GENERIC = {"tool", "tools", "도구"}
# Title, input, output, effort, value to a potential citing author, acceptance check.
BRIEFS = {
    "tool": (
        ("Free {topic} self-assessment", "A sample and documented rules",
         "A downloadable result with reasons and a worked example", "Medium",
         "Authors can cite a reproducible check", "Run a known passing and failing case"),
        ("무료 {topic} 점검 도구", "예시 데이터와 공개한 판정 기준",
         "근거와 예시가 포함된 결과 파일", "중간", "독자가 같은 검사를 재현할 수 있음",
         "정상 사례와 실패 사례로 판정 확인")),
    "template": (
        ("Editable {topic} worksheet", "Required fields and an anonymized example",
         "Blank and completed sheets", "Low", "Readers can reuse the worksheet",
         "Fill the blank copy and compare with the example"),
        ("{topic} 작성 양식", "필수 항목과 익명화한 예시", "빈 양식과 작성 예시", "낮음",
         "독자가 양식을 재사용할 수 있음", "빈 양식을 채워 예시와 대조")),
    "research": (
        ("Open {topic} dataset", "Dated public records with reuse rights",
         "A CSV with definitions and a methodology note", "High", "Writers can verify quoted figures",
         "Reproduce one figure from the source records"),
        ("{topic} 공개 데이터셋", "재사용 가능한 날짜별 공개 자료", "항목 정의와 조사 방법을 첨부한 CSV",
         "높음", "인용 수치를 검증할 수 있음", "원자료에서 수치 하나를 다시 계산")),
    "comparison": (
        ("{topic} decision matrix", "Public specifications and dated sources",
         "A table of tradeoffs by use case", "Medium", "Reviewers can cite individual criteria",
         "Verify each row against its cited source"),
        ("{topic} 선택 기준표", "공개 사양과 출처별 확인 날짜", "용도별 장단점 표", "중간",
         "평가 기준별로 인용할 수 있음", "각 행을 원문과 대조")),
    "guide": (
        ("{topic} walkthrough", "A reproducible task and prerequisites",
         "Steps, expected results and a troubleshooting checklist", "Low",
         "Readers can verify a procedure", "Repeat on a clean setup"),
        ("{topic} 실습 가이드", "재현할 과제와 사전 조건", "실행 순서와 예상 결과, 문제 해결 목록",
         "낮음", "독자가 절차를 검증할 수 있음", "새 환경에서 처음부터 재현")),
}


# Focused briefs replace the default self-assessment where the slug names a task.
CALCULATOR = (
    ("Free {topic}", "Values, units and a published formula",
     "A result with a line-by-line calculation", "Medium", "Readers can reproduce an estimate",
     "Compare zero and typical inputs with hand calculations"),
    ("무료 {topic}", "수치와 단위, 공개된 계산식", "계산 과정과 결과", "중간",
     "독자가 추정값을 재현할 수 있음", "0과 일반적인 입력값을 수기로 계산해 대조"))
CONTRAST = (
    ("Free color contrast checker", "Foreground and background colors",
     "Contrast ratio with accessible alternative colors", "Medium",
     "Design guides can cite a verifiable color pair", "Check black on white yields 21 to 1"),
    ("무료 색상 대비 검사기", "글자색과 배경색", "명암비와 대비를 높이는 대체 색상", "중간",
     "디자인 가이드에서 색상 조합을 검증할 수 있음", "검은색과 흰색의 명암비가 21 대 1인지 확인"))


def brief(kind, topic):
    if kind == "tool":
        tokens = topic.split()
        if "calculator" in tokens or "계산기" in tokens or any(t.endswith("calc") for t in tokens):
            return CALCULATOR
        if topic in {"contrast", "color contrast", "contrast checker", "color contrast checker",
                     "색상 대비", "색상대비", "명암비"}:
            return CONTRAST
    return BRIEFS[kind]


# Restrict only known, conflicting programming-language evidence. A generic
# product name or an ambiguous resource URL is not a reason to drop a lead.
LANGUAGES = {
    "python": "python 파이썬", "kotlin": "kotlin 코틀린", "java": "java 자바",
    "javascript": "javascript 자바스크립트", "typescript": "typescript 타입스크립트",
    "ruby": "ruby 루비", "rust": "rust 러스트", "php": "php", "scala": "scala 스칼라",
}
NAMES = {word: family for family, labels in LANGUAGES.items() for word in labels.split()}
PLACEHOLDERS = {"tbd", "todo", "n/a", "none", "unknown", "미정", "없음", "추후", "-", "?"}


def relevant(url, context):
    """Reject a clear topic mismatch for path-only suggestions."""
    def subjects(text):
        normalized = unicodedata.normalize("NFKC", text).casefold()
        return {NAMES[word] for word in re.findall(r"[^\W_]+", normalized) if word in NAMES}

    expected = subjects(" ".join(value for value in context if isinstance(value, str)))
    actual = subjects(unquote(urlsplit(url).path))
    return not expected or not actual or bool(expected & actual)


def actionable(brief):
    """Check minimal brief quality. The caller verifies the evidence URL."""
    if not isinstance(brief, dict):
        return False
    fields = {}
    for key in ("source_url", "title", "input", "output", "effort", "value", "test"):
        value = brief.get(key)
        if not isinstance(value, str):
            return False
        value = " ".join(value.casefold().split())
        if not value or value in PLACEHOLDERS:
            return False
        fields[key] = value
    return len({fields[k] for k in ("input", "output", "test")}) == 3


def resource(url):
    path = unicodedata.normalize("NFKC", unquote(urlsplit(url).path)).casefold()
    kind = None
    topic = ""
    for part in path.split("/"):
        words = []
        for token in re.findall(r"[^\W_]+", part):
            if token in SKIP or token.isdecimal():
                continue
            if token not in KINDS:
                suffix = next((s for s in KOREAN_SUFFIXES if token.endswith(s)), None)
                if not suffix:
                    words.append(token)
                    continue
                words.append(token[:-len(suffix)])
                token = suffix
            # In a developer guide, data types and template engines are
            # implementation subjects, not downloadable datasets or forms.
            if kind == "guide" and token in {"template", "templates", "템플릿"} and re.search(
                    r"(?:jinja|rendering|engine|렌더링|엔진)", path):
                words.append(token)
                continue
            if token == "data" and (part != "data" or kind == "guide"):
                words.append(token)
                continue
            kind = KINDS[token]
            if kind == "tool" and token not in GENERIC:
                words.append(token)
        if words:
            # Preserve the operation in paths such as /tools/mortgage-calc/annual.
            if kind == "tool" and topic.endswith(("calc", "calculator", "계산기")):
                words.insert(0, topic)
            topic = " ".join(words)
    if topic and len(topic) <= 100:
        return kind, topic


def suggest(rival_urls, own_urls, language):
    """Avoid claiming that alternate spellings represent new content."""
    if language not in ("en", "ko"):
        raise ValueError("language must be en or ko")
    known = {resource(url) for url in own_urls}
    leads = {}
    for url in sorted(rival_urls):
        path = unquote(urlsplit(url).path).casefold()
        # Dated announcements often use "report" or "data" as ordinary words.
        if re.search(r"/(?:news|press|releases|공지사항|보도자료)/", path):
            continue
        if re.search(r"/(?:tutorial|advanced|docs|lessons?)/.*/?templates?/?$", path):
            continue  # Often a template engine tutorial rather than a reusable asset.
        locale = re.match(r"^/([a-z]{2})(?:-[a-z]{2})?/", path)
        if locale and locale[1] not in {"en", "ko", "kr", "us", "uk", "vs", "ai", "ui", "ux"}:
            continue
        key = resource(url)
        if not key or not key[0] or key in known or (None, key[1]) in known:
            continue
        leads.setdefault(key, url)
    kinds = list(LABELS)
    results = []
    for kind, topic in sorted(leads, key=lambda k: (kinds.index(k[0]), k[1]))[:10]:
        title, inputs, output, effort, value, test = brief(kind, topic)[language == "ko"]
        results.append(dict(priority=len(results) + 1, kind=kind, topic=topic,
                            source_url=leads[kind, topic], title=title.format(topic=topic),
                            input=inputs, output=output, effort=effort, value=value, test=test))
    return results
