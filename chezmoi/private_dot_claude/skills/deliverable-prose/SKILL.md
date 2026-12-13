---
name: deliverable-prose
description: Use before writing or rewording English prose that an akira-toriyama repository will commit or publish — a README, a page under docs/, a CLAUDE.md or SKILL.md, a commit message, a pull-request description. Covers where each writing rule lives and the rules no other document holds. Not for Japanese text (conversation, furrow task bodies) and not for code.
---

# English prose in deliverables

This skill covers one kind of text: the English a change leaves behind — committed
Markdown, the commit messages, the pull-request description. The writer reads the rules
before writing that text.

It changes nothing else. A reply to the user and a furrow task body are not deliverables.
They stay in the user's language and under the global CLAUDE.md, "Output shape", whether
this skill is loaded or not. Do not apply rules.md to them, or to what the user writes.

## Before writing

1. Read [rules.md](rules.md). It holds the rules that no other document holds.
2. Every other rule stays in the document that states it. Read the document that answers
   your question.

   | Question | Document |
   |---|---|
   | Which language, where a fact lives, whether a translation is kept | [doc-consistency-policy.md](https://github.com/akira-toriyama/.github/blob/main/docs/doc-consistency-policy.md) |
   | The grammar of a commit subject and of a pull-request title; what a claim about behaviour cites | [CONTRIBUTING.md](https://github.com/akira-toriyama/.github/blob/main/CONTRIBUTING.md) and the repo's `glyph.toml` |
   | Who reads the text; what a README and a code comment hold | global CLAUDE.md, "Development policy" |
   | The repo's terms | the repo's `docs/glossary.md`, where it has one |

3. Before changing an existing document, read the section around the change. A sentence
   that is right alone can repeat or contradict the one above it.
