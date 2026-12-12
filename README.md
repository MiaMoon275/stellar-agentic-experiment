# Stellar Agentic Experiment

Stellar Agentic Experiment is a playable-in-progress 3D space-flight prototype built
with Panda3D. Its current runtime features a modular player ship, arcade
flight, Highway traversal, object targeting, weapons, and a compact status
HUD. A standalone Map Editor and automated tests support development. The
project also explores human-led, AI-assisted software engineering.

## Engineering highlights

- **Time-based flight:** Arcade movement, travel-drive transitions, and
  emergency braking are implemented in [game/flight.py](game/flight.py), with
  focused checks in [tests/test_flight.py](tests/test_flight.py).
- **Highway traversal:** Renderer-independent traversal rules are implemented
  in [game/highway_traversal.py](game/highway_traversal.py) and tested in
  [tests/test_highway_traversal.py](tests/test_highway_traversal.py).
- **Target state:** [game/target_system.py](game/target_system.py) tracks
  runtime object instances separately from reusable asset IDs and owns the
  selected target state.
- **Authoring and presentation:** The project includes a standalone
  [Map Editor](docs/map-editor.md) and a compact in-game DirectGUI status HUD
  prototype.

## AI-assisted development

I use AI coding agents for repository investigation, planning, and
implementation while retaining responsibility for requirements, priorities,
architectural decisions, and final acceptance. Changes are checked against
the codebase, documented requirements, and relevant tests. Agent reports
alone do not establish completion; visible desktop acceptance remains
necessary where required.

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

### Asset provenance

The 3D models used here were generated entirely by GitHub Copilot LLMs in a
separate, earlier project. They include ships with module slots, weapon and
engine modules, and objects such as asteroids and Highway gates.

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
