# SpaceGamePrototype team rules

## Project truth
- `docs/README.md` is the documentation index and defines authority and precedence. Read only the domain documents needed for the assigned work package.
- Requirements describe intended behavior, not implemented features. Inspect code before claiming an API, system, test, or file exists.
- Keep `model-viewer.py` a standalone preview. Its Panda3D rendering techniques are references; its Tkinter UI and camera controls are not game systems.
- Follow `docs/architecture.md`: Panda3D `ShowBase`, Z-up, ship forward `+Y`, DirectGUI, authoritative game state, presentation separated from rules. Do not add a GUI or physics framework without a documented, necessary reason.
- Treat `docs/decisions-and-open-questions.md` as the record of verified facts and unresolved choices. Do not turn assumptions or proposed tuning values into facts.

## Work packages and handoffs
The orchestrator writes one brief per package with: (1) goal, (2) owner, (3) relevant documents, (4) affected systems/files, (5) dependencies, (6) acceptance criteria, (7) planned tests, and (8) definition of done. Name existing files only after locating them; otherwise describe the proposed boundary without implying it already exists.

Only one agent owns implementation of a package. Before parallel work, identify non-overlapping files and settled interfaces; shared files or dependent work are sequential. The orchestrator integrates results and resolves conflicts in favor of project documentation and verified architecture. A role profile is not an automatic delegation, parallel execution, or agent-to-agent call mechanism; use only capabilities actually exposed by the active Copilot environment.

Every handoff reports: changes, affected files, tests actually run and their results, known limitations, and acceptance status. Never report an unrun test as passing. Local development/debug checks do not count as formal review rounds.

## Review limit
Track a separate integer counter for each package. A formal round is a focused acceptance review, concrete findings, and the owner's correction. Round 1 reviews the completed implementation; rounds 2 and 3 recheck only corrected areas and affected integration points. Do not repeat a successful full review under another name.

After round 3, close the package unconditionally: mark it complete only if its essential criteria pass; otherwise state unmet criteria and critical blockers, and record non-critical issues. Do not start another review, correction, or optimization loop. Release an independent next package only when its dependencies and risks permit. This limit takes precedence over general requests for further polish and matches `docs/quality-and-acceptance.md`.

## Verification discipline
Use existing project test conventions if introduced. At present there is no dependency manifest or test suite; local Panda3D 1.10.16 is not a pinned project requirement and pytest is not installed. Choose focused checks appropriate to the changed behavior, document unavailable tools, and do not add dependencies just to satisfy a role checklist.
