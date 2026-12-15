# WORKFLOW.md — How every session works

This is the loop that keeps the project bug-free and token-efficient.
Follow it EXACTLY. Do not skip steps.

---

## The per-task loop

1. **Read context (always first, always in order):**
   `RULES/AGENTS.md` → `RULES/ARCHITECTURE.md` → `RULES/CODING_STANDARDS.md` →
   `PROGRESS.md`.

2. **Pick the ONE task** from `PROGRESS.md` -> "Next up".
   - Take the first unfinished item. Never jump ahead.
   - If you must do a different task, say why and update `PROGRESS.md`.

3. **State the plan.** 2-4 lines: what you will change, in which files, why.
   This catches wrong assumptions before any code is written.

4. **Implement the smallest correct solution.**
   - One file/responsibility at a time.
   - Follow `RULES/CODING_STANDARDS.md`.
   - Do NOT touch anything outside the task.

5. **Test.**
   - `python -m unittest discover -s tests -v`
   - Add tests for any new pure-logic code.
   - Fix failures. Never declare success without running tests.

6. **Update `PROGRESS.md`.**
   - Move the finished task from "Next up" to the "Completed log" (dated entry).
   - Note anything the next session must know (decisions, gotchas, next task).

---

## Definition of Done

A task is complete ONLY when ALL of these are true:

- [ ] Code exists and runs
- [ ] Errors are handled (logged / raised with context)
- [ ] Tests pass (`python -m unittest discover -s tests -v`)
- [ ] No unrelated files were changed
- [ ] `PROGRESS.md` is updated
- [ ] No secrets, generated files, or junk were introduced

---

## When in doubt

- **Ask before guessing.** Ambiguous requirement = ask the user.
- **Small steps.** A big task is many small tasks; do them one at a time.
- **Never "improve" unrelated code.** Working code stays untouched.
