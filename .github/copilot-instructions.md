# SpaceGamePrototype team rules

## Project truth
- `docs/README.md` is the documentation index and defines authority and precedence. Read only the domain documents needed for the assigned work package.
- Requirements describe intended behavior, not implemented features. Inspect code before claiming an API, system, test, or file exists.
- Keep `model-viewer.py` a standalone preview. Its Panda3D rendering techniques are references; its Tkinter UI and camera controls are not game systems.
- Follow `docs/architecture.md`: Panda3D `ShowBase`, Z-up, ship forward `+Y`, DirectGUI, authoritative game state, presentation separated from rules. Do not add a GUI or physics framework without a documented, necessary reason.
- For gameplay/runtime changes, follow the client-server command boundary in `docs/multiplayer-architecture.md`: introduce relevant commands incrementally, have the local dispatcher forward to existing gameplay systems, and keep gameplay rules independent of dispatch and transport. The dispatcher is not yet implemented; do not add generic networking or speculative interfaces.
- Treat `docs/decisions-and-open-questions.md` as the record of verified facts and unresolved choices. Do not turn assumptions or proposed tuning values into facts.

## Work packages and handoffs
### Default ownership and delegation
- For a small, cohesive feature, the current agent is the end-to-end implementation owner across the affected code, focused tests, and necessary documentation. Do not split work merely because it crosses UI/gameplay or another nearby boundary.
- Bring in a specialist only when the task needs expertise the owner lacks, an independent risk/acceptance review is valuable, or genuinely independent work can proceed in parallel. Specialist roles are available options, not mandatory assignments.
- Split work into separate packages only when each part is independently deliverable, has a stable interface and non-overlapping files, and separation provides a real benefit. Keep dependent or shared-file work sequential under one owner where practical.
- Use a concise local brief for routine changes: goal, concrete code anchor, and the check that will verify the behavior. Write the full eight-part package brief (goal, owner, relevant documents, affected systems/files, dependencies, acceptance criteria, planned tests, definition of done) when work is multi-step, needs a handoff/parallel owner, or must be tracked as a formal implementation-plan package. Do not add plan entries automatically for small fixes.
- Read only the relevant domain documents. Name existing files only after locating them; otherwise describe a proposed boundary without implying it already exists. Keep project documentation and verified architecture authoritative.

When ownership is transferred, provide a concise handoff with changes/files, tests actually run and results, limitations, and acceptance status. Do not create a separate handoff ceremony when no transfer occurs; summarize the outcome directly. Never report an unrun test as passing. Local development/debug checks do not count as formal review rounds.

## Review limit
For each formally tracked package, track a separate integer counter. A formal round is a focused acceptance review, concrete findings, and the owner's correction. Round 1 reviews the completed implementation; rounds 2 and 3 recheck only corrected areas and affected integration points. Do not create formal rounds for routine local fixes unless project acceptance requires them, and do not repeat a successful full review under another name.

After round 3, close the package unconditionally: mark it complete only if its essential criteria pass; otherwise state unmet criteria and critical blockers, and record non-critical issues. Do not start another review, correction, or optimization loop. Release an independent next package only when its dependencies and risks permit. This limit takes precedence over general requests for further polish and matches `docs/quality-and-acceptance.md`.

## Verification discipline
Use the project's existing test conventions: Panda3D is pinned in `requirements.txt`, and automated tests live under `tests/`. After an edit, run the narrowest check that can falsify the changed behavior. Run the full suite once at the end when the change's scope, risk, or project acceptance gates justify it; do not rerun it for unrelated local edits. After a fix, rerun the focused check for that slice, then broaden only if its impact requires it. For documentation-only edits, use an appropriate diff/format or link check when available.

Report checks actually run and any unavailable visual/manual checks. Do not treat headless validation as visible rendering acceptance, fix unrelated failures as part of a narrow task, or add dependencies solely to satisfy an agent-role checklist.
