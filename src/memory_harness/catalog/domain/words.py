"""Split identifiers into business words, the way the keyword labeler splits a prompt."""

import re

# A key of one to three singular business words.
Key = tuple[str, ...]

# Words that name code structure, language features, or framework parts, not business domains.
TECH = set(
    """
    src lib libs app apps pages page api apis server client clients common shared core config configs
    configuration util utils utility utilities helper helpers hook hooks component components ui view views
    layout layouts style styles css asset assets public static test tests spec specs e2e mock mocks fixture
    fixtures type types typing interface interfaces model models schema schemas service services controller
    controllers repository repositories repo dao dto dtos entity entities route routes router routers handler
    handlers middleware middlewares provider providers context contexts store stores slice slices reducer
    reducers action actions selector selectors module modules package packages internal cmd main index init
    base default constant constants enum enums error errors exception exceptions log logger logging script
    scripts tool tools bin doc docs example examples sample samples demo template templates migration
    migrations seed seeds db database data sql query queries generated gen dist build env setting
    settings feature features domain domains infra infrastructure deploy deployment docker k8s helm terraform
    ci cd github workflow workflows job jobs worker workers task tasks event events lambda function
    functions resource resources web www http https rest graphql grpc proto openapi swagger v1 v2 v3
    java kotlin python node js ts tsx jsx py go rs tmp temp old new legacy misc other wrapper wrappers
    adapter adapters port ports usecase usecases application presentation impl abstract manager managers
    factory factories builder builders option options param params arg args request response req res
    name names value values file files source sources property properties parameter parameters check checks
    run runs mapping mappings transform transforms formatter formatters serializer serializers deserializer
    deserializers validation validations validator validators integration integrations documentation
    quickstart condition conditions statistic statistics primitive primitives pattern patterns format formats
    parser parsers string strings number numbers object objects array arrays list lists map maps set sets
    item items key keys id ids date dates time times status state states result results output outputs
    input inputs field fields record records entry entries node nodes tree trees path paths url urls link
    links text texts message messages content contents info detail details summary summaries step steps
    stage stages version versions cache caches queue queues lock locks session sessions token tokens secret
    secrets credential credentials auth authentication authorization permission permissions role roles
    table tables card cards form forms modal modals dialog dialogs panel panels section sections button
    buttons icon icons screen screens widget widgets container containers wrapper resolver resolvers mapper
    mappers spec client server program startup kernel console concerns mailer mailers channel channels
    pkg crate mod mods com org net io dev prod staging local global globals vendor live plugin plugins
    extension extensions addon addons dependency dependencies di ioc container bootstrap boot setup
    teardown runner runners command commands cli bot bots dashboard dashboards admin home landing
    """.split()
)
STOP = set(
    """
    a an and are as at be by for from in into is it its of on or that the this to with without not no
    add added adds update updated updates fix fixed fixes remove removed removes use used using make
    change changes changed refactor refactored improve improved support initial wip merge bump chore
    feat docs style perf release minor major patch more less true false null none nil self this
    """.split()
)
# A key needs at least this many letters and digits.
MIN_KEY_CHARS = 3
MAX_KEY_WORDS = 3


def terms(text: str) -> list[str]:
    """Split words the way the store does: on non-letters, keeping CamelCase as one word."""
    return re.findall(r"[^\W_]+", text.casefold())


def words_of(identifier: str) -> list[str]:
    """Split an identifier into lower-case words: snake, kebab, and CamelCase."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", identifier)
    spaced = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", spaced)
    return [w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w]


def singular(word: str) -> str:
    if len(word) <= 3 or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes", "ches", "shes", "zes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def plural(word: str) -> str:
    if word.endswith(("ing", "ness", "ware", "data", "info", "ics")):
        return word
    if word.endswith("y") and len(word) > 2 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh", "z")):
        return word + "es"
    return word + "s"


def business_words(identifier: str) -> list[str]:
    """Return the words of an identifier without technical words, stop words, and numbers."""
    return [
        w
        for w in words_of(identifier)
        if w not in TECH and w not in STOP and not w.isdigit()
    ]


def normalize(identifier: str) -> Key | None:
    """Turn an identifier into a singular key of one to three business words, or None."""
    words = [w for w in words_of(identifier) if not w.isdigit()]
    words = [w for w in words if w not in TECH and w not in STOP and len(w) > 1]
    if not words or len(words) > MAX_KEY_WORDS:
        return None
    key = tuple(words[:-1]) + (singular(words[-1]),)
    if all(w in TECH for w in key) or len("".join(key)) < MIN_KEY_CHARS:
        return None
    return key


def domain_id(key: Key) -> str:
    return "_".join(key)


def phrase_forms(key: Key) -> list[str]:
    """Singular, plural, and joined forms of a key, as the labeler will match them."""
    head = " ".join(key[:-1])
    forms = []
    for last in (key[-1], plural(key[-1])):
        phrase = f"{head} {last}".strip()
        forms.append(phrase)
        if len(key) > 1:
            forms.append(phrase.replace(" ", ""))
    return list(dict.fromkeys(forms))
