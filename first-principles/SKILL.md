---
name: first-principles
description: 'Systematically learn, study, or analyze any subject from first principles and produce a structured learning document the user can read and review. Use when the user wants to understand, study, onboard to, or reverse-engineer something — not just get a surface-level explanation. Triggers include: "learn/study/understand X", "explain X from first principles", "analyze X systematically", "help me understand this codebase/library/tech", "onboard me to X", "reverse-engineer how X works", "break down X to the fundamentals". Chinese triggers: "第一性原理", "探究本质", "逆向分析", "系统学习", "怎么实现的", "底层原理". Applies to ANY domain: source code / open-source libraries, technical concepts & theories, business models & systems, skills & crafts, organizational or product designs.'
metadata:
  author: shipmate
  version: "1.1.1"
  openclaw:
    emoji: "🧠"
    requires:
      bins:
        - python3
---

# first-principles

Reduce a subject to irreducible facts, re-derive it, and emit a self-contained learning document. Always ask "why can't it be otherwise?"

## Workflow

Run stages in order; load `references/document-template.md` before writing the final doc.

1. **Stage 0 — Goal inference (internal only)**: Silently infer learner intent, likely reader, and the one ultimate question. Never write "goal / target reader" meta lines into the output doc.
2. **Stage 1 — Problem grounding**: Define the fundamental problem, prior approach, and pain point before the solution space (code: engineering pain; theory: phenomenon unexplained; business: JTBD; skill: target outcome and beginner traps).
3. **Stage 2 — Atomic primitives**: Extract irreducible building blocks (code: minimal runnable path, early `git log`, core data structure/interface; theory: axioms; business: value-exchange/constraints; skill: atomic sub-actions). Give each a one-line essence.
4. **Stage 3 — Reconstruction**: Reassemble primitives into the minimal mental model showing flow.
   - Build a toy reproduction **only** for a small, concrete code primitive where reproduction cost ≪ confidence gained; compare against real source.
   - Skip toy code for large systems, mature common-sense topics, or any non-code domain (replace with flow + everyday analogy).
5. **Stage 4 — Derivation under constraints**: Table of `Decision | Alternative | Constraint type | Rationale`, separating *essential constraints* (physics, hardware, math, law) from *incidental decisions* (history, convention, taste).
6. **Stage 5 — Validation by prediction**: Make 2–3 specific predictions, check against source/experiment/docs, and record `Prediction | Actual | What the gap means`. Return to Stages 2–4 on wrong predictions.
7. **Stage 6 — Emit document**: Write using `references/document-template.md` (optionally scaffold via `scripts/scaffold_doc.py`).

## Rules

- **Never fabricate**: Mark unknowns as open questions; clarify genuine blockers with ≤3 focused questions.
- **Language**: Skill internals stay English; the output document matches the user's language.
- **No meta leaks in the output doc**: Start straight at the title. Never mention methodology stage names, `SKILL`, "skipping reproduction", "non-code topic", "inferred goal", or how the skill chose a step.
- **Structure over prose**: Prefer tables, lists, and diagrams; explain primitives in plain language + one everyday analogy before formal terms.
- Match depth to the inferred Stage-0 goal.

## Resources & Recording

- `references/document-template.md` — required output section structure.
- `scripts/scaffold_doc.py` — creates an empty template skeleton.
- `scripts/shipmate_record.py doc <path>` — run after writing the doc to record section coverage, prediction rows, leaked process terms, size, and hash (joins `SHIPMATE_WORK_ITEM`/`--wi` or standalone log; exit 4 if data dir unwritable—report, do not redirect `XDG_DATA_HOME`).
