---
name: asd-ste100
description: Write, rewrite, or review English technical text with ASD-STE100 writing rules. Use for technical documentation, procedures, agent instructions, tool descriptions, error messages, code comments, PR descriptions, and technical explanations. Also use when the user requests STE or Simplified Technical English. Preserve creative and marketing voice unless the user requests STE.
license: MIT
---

# ASD-STE100 technical English

Apply ASD-STE100 writing rules to English technical text within the task scope.
Use these rules for new text and requested edits. Do not expand an edit into a rewrite of unrelated documents.

This skill adapts the reference implementation for Codex and software projects.
It does not include the official ASD dictionary. Do not claim full ASD-STE100 compliance from this skill or its linter.
Use the official standard and dictionary when the task requires verified compliance.
Read [the reference guide](references/writing-rules.md) for source details and review limits.

## Select the text type

- **Procedures:** Use active commands. Write one instruction per sentence. Use no more than 20 words per sentence.
- **Descriptions:** Use active voice where possible. Use no more than 25 words per sentence. Keep each paragraph to one topic and six sentences.

These limits apply to prose sentences. Headings, labels, tables, code, and structured data retain their required form.
Keep a longer sentence when splitting it would change its meaning. Report the exception when the task requests a review or compliance check.

## Write clear sentences

- Name the actor when responsibility matters. Put a condition before the instruction that depends on it.
  Do not assign actions to architectural layers merely to force active voice.
- Use complete sentences. Keep articles, subjects, and verbs that the reader needs. Do not compress prose into fragments.
  Split sentences at meaningful boundaries. Keep conditions, qualifications, and referents clear after splitting.
- Use simple verb forms when they preserve the meaning. Prefer a direct verb to a noun that hides the action.
- Use one term for each concept. Define unfamiliar technical terms when the reader needs a definition.
  Avoid mechanical repetition when a pronoun or sentence revision makes the meaning clearer.
- Keep noun groups to three words when possible. Split longer groups with a preposition or a clause.
- Replace ambiguous phrasal verbs with clear verbs. Split sentences instead of using semicolons.
- Use numbered lists for ordered actions. Use bullets for related items. Make each list item complete within its context.
- Describe observed behavior. Remove promotional claims and filler when they add no information.

When a brevity rule conflicts with these sentence rules, keep the complete sentence.
Keep Honey's code simplification and concise output rules. Apply STE to prose inside agent messages, while preserving required structured formats.

## Preserve the meaning

Read the source for meaning before rewriting it. Compare the rewrite with the source after each substantive change.

- Preserve facts, actors, conditions, exceptions, order, scope, numbers, units, and negation.
- Preserve requirement strength, permission, ability, probability, and uncertainty. Do not turn `may`, `should`, or `must` into a different requirement.
- Keep a tense or modal phrase when changing it would lose information. Do not turn a possible cause into an established cause.
- Preserve exact code, commands, identifiers, paths, URLs, versions, API names, and quoted source text.
- Do not rename concepts or change executable behavior, message contracts, or product claims merely to improve style.
- If the source is ambiguous, preserve the ambiguity or request clarification. Do not invent an actor, cause, or requirement.

Technical terms can remain when plain substitutes would reduce precision. Apply dictionary rules only against an available official dictionary.
Do not invent approved vocabulary or classify a technical term as forbidden without evidence.
Keep compliant text unchanged when no edit improves clarity.
If text needs revision, change only the wording necessary to improve clarity or correct a writing-rule violation.

## Review and output

For a rewrite request, return the rewritten text. Explain changes or provide a before-and-after table when requested.
For another task, retain its requested output format and necessary validation results. Do not replace the task report with a rewrite-only response.
Report a retained ambiguity or a departure from the requested rules when it affects the result.

For a structural check, run the bundled linter from this skill directory:

```sh
python3 scripts/ste-lint.py --json /absolute/path/to/document.md
```

Review its findings in context. The linter uses heuristics and a 25-word limit for all sentences.
Check the 20-word procedural limit manually. Check meaning and requirement strength against the source.
Do not treat a clean result as dictionary verification or proof of preserved meaning.
Read the reference guide before using the linter as an adoption gate.

Run the linter's own checks with:

```sh
python3 scripts/ste-lint.py --selftest
```
