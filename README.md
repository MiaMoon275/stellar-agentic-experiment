# SpaceGamePrototype

SpaceGamePrototype is a playable-in-progress 3D space-flight prototype built
with Panda3D. It combines hands-on game development with a deliberate,
human-led exploration of AI-assisted software development.

## Learning project

This independent learning project is an opportunity to improve AI prompting,
task planning, and agentic coding skills while developing a space game
prototype. The game and the development process are both part of the learning
experience.

All models were generated entirely by GitHub Copilot LLMs in a separate,
earlier AI learning project. They include ships with module slots, weapon and
engine modules, and objects such as asteroids and Highway gates.

## Development restrictions and developer responsibilities

The developer follows these self-imposed rules:

- She largely refrains from writing code herself, but may intervene directly
  when a persistent problem cannot reasonably be resolved through the
  AI-assisted workflow.
- Architecture decisions remain her responsibility.
- Tasks are planned before implementation, with planning depth proportional
  to their complexity and risk.
- Before implementation, the AI identifies unresolved questions and asks the
  developer when a decision or clarification is necessary. It explicitly
  confirms when it has no remaining questions, without claiming certainty
  where uncertainty remains.
- She has to make sure, the project knowledge base stays current, including relevant decisions, verified facts, and open questions, to reduce complications in future tasks.
- After each task, she independently tests the application as applicable,
  evaluates the result, and makes the necessary decisions.

## AI collaboration rules

AI agents support investigation and implementation; the developer retains
ownership of priorities, decisions, and acceptance.

- Architecture decisions are discussed with and approved by the developer.
  The AI may propose options but does not decide independently.
- The knowledge base evolves alongside the project and records architecture
  decisions, verified information, and unresolved questions.
- Task planning uses the existing [implementation plan](docs/implementation-plan.md).
  There is no competing integration plan, and small fixes do not automatically
  require formal plan entries.
- AI-produced changes are checked against the actual code, relevant
  documentation, and appropriate tests. Automated and headless checks do not
  substitute for the developer's manual visual testing.

## Models and token-conscious workflow

The intended model usage is a workflow preference, not a measured statistic
or a technical guarantee:

- **GPT-6.1 Terra** is used occasionally for planning and rarely for more
  complex implementation tasks or persistent debugging.
- **GPT-6 Luna** is intended for approximately 90% of tasks, co-writing task
  plans and independently implementing agreed tasks.

The workflow aims to use tokens thoughtfully: provide relevant context, plan
in proportion to the task, investigate focused questions, and verify changes
without unnecessary repetition. Accuracy and appropriate testing take priority
over minimizing token usage.

## Current prototype

The project is an early, evolving prototype rather than a complete game. The
current runtime starts in the `sol` map with an assembled modular ship. Players
can fly using arcade controls, switch travel drive, select world objects, and
fire equipped weapons. The map includes a player-traversable Highway and
generated fields. A compact status HUD, targeting indicators, damage and
object respawn are implemented as prototype systems.

Current limitations include:

- The full HUD, object list, in-game settings, and window management are
  incomplete. Player-ship physical collision with world objects is deferred.
- World-object state is stored in memory and does not survive a restart.
  Combat values are provisional.
- NPC AI, multi-system navigation and autopilot, economy and quests,
  persistent world simulation, and multiplayer networking are planned, not
  implemented.
- Some features still need visual or performance acceptance; headless results
  alone do not establish that acceptance.

For detailed status and remaining acceptance work, see the
[documentation index](docs/README.md) and
[implementation plan](docs/implementation-plan.md).

## Getting started

### Prerequisites

- Python with `venv` and `pip`. Python 3.12 has been used locally; a complete
  supported-version range has not been established.
- A desktop environment capable of running Panda3D for the game window.
- Tkinter for the separate Map Editor and model viewer.

Panda3D 1.10.16 is pinned in [requirements.txt](requirements.txt). Install
dependencies into a project-local virtual environment. From the repository
root, in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

If a suitable `.venv` already exists, use it rather than recreating it.
Press **Escape** to exit the game. Startup display and control preferences are
in [userconfig.json](userconfig.json); video and field presentation options
are in [video_settings.json](video_settings.json). See
[Debugging and Settings](docs/debugging-and-settings.md) for details.

### Basic controls

| Input | Action |
| --- | --- |
| Left mouse click | Select an object; click empty space to clear selection. |
| Hold and drag left mouse | Steer pitch and yaw. |
| W/S, A/D | Strafe vertically and sideways. |
| Q/E | Roll. |
| Mouse wheel | Adjust the forward speed target. |
| T | Toggle travel drive. |
| C | Set the speed target to zero and brake. |
| Hold right mouse | Request continuous weapon fire. |
| Num Lock | Toggle automatic horizon recovery. |
| F11 | Toggle the flight debug overlay. |

T, C, and Num Lock are default bindings and can be configured. See
[Flight Controls and Camera](docs/flight-controls-and-camera.md) for the full
control and Highway behavior.

### Standalone tools

The Map Editor and model viewer use Tkinter for their interfaces and Panda3D
for their viewports. They are separate from the game's DirectGUI interface:

```powershell
.\.venv\Scripts\python.exe map-editor\editor.py
.\.venv\Scripts\python.exe model-viewer.py
```

The [Map Editor guide](docs/map-editor.md) describes its supported authoring
workflows. The viewer is a standalone asset preview, not the game runtime.

## Validation

From the repository root, use the local environment to check the scene and
run the automated test suite:

```powershell
.\.venv\Scripts\python.exe -B main.py --validate
.\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

The first command validates resources and scene construction without opening a
display window. Neither command replaces a visible desktop check of rendering,
controls, or the user experience. See
[Quality and Acceptance](docs/quality-and-acceptance.md) for project acceptance
criteria.

## Repository guide

- [game/](game/) contains the runtime, gameplay systems, presentation, and
  shared asset and map code.
- [assets/](assets/) contains structured game asset definitions;
  [content/](content/) contains models, textures, and sounds.
- [map-editor/](map-editor/) contains the standalone authoring tool.
- [tests/](tests/) contains automated tests and development checks.
- [docs/](docs/) contains the project knowledge base and technical guides.

Start with the [documentation index](docs/README.md), which defines document
authority and precedence. Useful next stops are
[Architecture](docs/architecture.md),
[Implementation Plan](docs/implementation-plan.md),
[Decisions and Open Questions](docs/decisions-and-open-questions.md), and
[Planned Features](docs/planned-features.md). Requirements and plans describe
intended behavior; they are not by themselves evidence of implementation.
