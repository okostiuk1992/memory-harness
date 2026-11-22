# Sources and review limits

## Authoritative standard

[ASD-STE100](https://www.asd-ste100.org/) is the primary reference.
Issue 9 dates from 2025-01-15. It contains writing rules and a controlled dictionary.
The standard also permits technical nouns and verbs under its terminology rules.
The official dictionary is not bundled with this skill.

- Read [About STE](https://www.asd-ste100.org/about_STE.html) for the standard's scope.
- Use [STE Downloads](https://www.asd-ste100.org/STE_downloads.html) to obtain an official copy.
- Use that copy for exact rule wording, word counts, vocabulary approval, and any compliance review.

This software adaptation applies sentence structure and terminology discipline.
It preserves source meaning when a mechanical rewrite would lose information.
Such exceptions require review when the task requires formal compliance.

## Reference implementation

The user selected [danyuchn/asd-ste100-skill](https://github.com/danyuchn/asd-ste100-skill) as the implementation reference.
This adaptation uses commit `32511c6992ecb5f1971e46a2943f2e6adceedafe`.
The bundled `scripts/ste-lint.py` is an unchanged copy from that commit.
The upstream MIT license and copyright notice are in [LICENSE](../LICENSE).

The Codex instructions add ordinary technical writing as a default use case.
They preserve the task's output format and resolve conflicts with fragment-based prose compression.

## Structural checks

The linter checks semicolons, selected phrasal verbs, promotional words, selected nominalizations, sentence length, and incomplete list endings.
It also reports possible passive voice, compound tenses, and synonym changes.

The linter does not parse full English grammar or full Markdown syntax.
It evaluates physical lines, so wrapped sentences can evade its sentence length check.
It uses a 25-word limit and does not identify procedures with a 20-word limit.
It cannot check noun groups, the official dictionary, complete meaning, or requirement strength.
Its synonym groups can contain different domain concepts. Review those findings instead of replacing terms automatically.
Code fences and inline code receive special handling. URLs, tables, examples, and quotations can still produce misleading findings.

An exit code of zero means that configured hard findings did not exceed the baseline.
It does not mean that the document complies with the full standard.
The linter reports possible passive voice and compound tenses as advisory findings.
It does not flag modal uncertainty as a style defect.

The optional `--baseline N` accepts up to `N` hard findings.
The optional `--disable rule1,rule2` excludes the named checks.
Use these options only for a documented adoption policy or a justified exception. Do not hide findings to claim compliance.
Installing this skill does not add a repository lint gate or require a rewrite of existing documents.
