# Rules for English prose in deliverables

These rules judge one kind of text: the English a change leaves behind — committed
Markdown, commit messages, a pull-request description. They do not judge a message from the
user, a reply to the user, or a task body. The writer reads them before writing that text,
and the reviewer that [SKILL.md](SKILL.md) starts reports against them.

Two facts about the reader decide them. A later Claude Code session maintains the repo.
That session has the page and nothing of the session that wrote the page (global
CLAUDE.md, "Development policy"). A person who prefers another language reads the page
through machine translation (doc-consistency-policy, "The language matrix").

## Out of scope

- Japanese text, and a review copy (`*.ja.md`).
- Code blocks, command output, identifiers, paths, URLs, generated blocks, and words
  quoted from someone else.
- What a machine can find: spelling, a sentence that is too long, a repeated word,
  Markdown syntax, a dead link, the grammar of a commit subject.
- Whether a statement is true. Rule 1 covers how a fix treats a fact.
- Text the change did not touch, except where the change makes it wrong: a fact that is
  now stated twice, a reference to something the change removed.
- Whether a term the repo's glossary defines is a coined or a rare word (rules 2 and 10).

## Rules

1. **No fact is added.** A fix rewords what the text already states. It brings no number,
   result, cause or name that is not there. When a sentence is weak because a fact is
   missing, the finding is `needs a fact`, and it names the fact to ask for.
2. **The page is enough.** The reader was not in the session. A finding: a reference to
   something the page does not hold (`the fix above`, `as discussed`, `the earlier
   approach`); a name made up during the work and never defined (`the fast path`,
   `phase 2`); `this`, `it` or `that` with no noun on the page to point at. For a commit
   message and a pull-request description, the diff is part of the page.
3. **A document says what is; a commit says what changed.** A finding: a sentence in a
   README or in a page under `docs/` that tells the reader how the text or the behaviour
   used to be. `The hook now reads the transcript` becomes `The hook reads the
   transcript`. Words such as `now`, `no longer` and `previously` often mark such a
   sentence; a word alone is not a finding. History belongs in the commit message, in the
   pull-request description, and in a record whose entries carry dates: a decision table,
   a ledger, a changelog.
4. **The point comes first.** "Output shape" in the global CLAUDE.md asks this of a reply.
   A document, a section, a paragraph and a pull-request description must do the same. A
   finding: background before the point; a paragraph whose first sentence does not say
   what the paragraph is for; a closing summary that is the first place the point appears.
5. **One reading is enough.** A finding when a sentence has to be read twice: a chain of
   modifiers before its noun (`the per-session transcript-scoped id check`); several
   claims joined by commas or dashes alone; a parenthesis that can attach to two things; a
   pronoun with two candidates. The fix is usually two sentences.
6. **Nothing is said twice.** A finding: the same content again with nothing added — a
   restatement after `in other words`, a paragraph that reads a table aloud, a summary of
   the section the reader has just finished.
7. **A sentence is repaired, not annotated.** When a sentence is wrong or unclear, the
   change rewrites that sentence. A finding: a `Note:`, a parenthesis or a second
   explanation that the diff adds beside a sentence to correct it, while the sentence
   itself stays.
8. **Every sentence gives the reader something to check or to act on.** A finding: a
   sentence that only announces the text or comments on it (`This section describes …`,
   `It is worth noting that …`); a sentence that tells the reader how to feel about a fact
   (`surprisingly`, `simply`); a sentence that praises the work, or the care taken, in
   place of saying what was done (`robust`, `carefully`). The quoted words are examples,
   not a list to match. If the sentence still states a fact without the word, propose it
   without the word. If nothing is left, propose deleting the sentence. If a fact is what
   is missing, the finding is `needs a fact`.
9. **One name for one thing.** A thing keeps the name it was first given: `gate`, then
   `check`, then `guard` for one script is a finding. So is one name for two things. Where
   the repo has a glossary, its term is the name.
10. **Plain words.** A finding: an idiom or a figure of speech where a literal phrase
    exists (`the pointer dangles` becomes `the pointer names a file that does not exist`);
    a rare word where a common one says the same; a word coined for the occasion. A term
    established in software is not a finding: `rebase`, `fixture`, `idempotent`.
