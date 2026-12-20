# Autonomous Search-and-Rescue Drone Simulator
 
A Python and pygame simulation of a search-and-rescue drone that looks for a missing person on its own.
 
You set who is missing, where and when they were last seen, and the drone's battery and flight ceiling. The drone then builds a probability map of where the person could be, flies to the most likely areas first, routes around mountains it can't fly over, and looks harder in forest and bad weather. Every decision is explained in a live log. As the operator you can guide the search without flying the drone, and a dashboard runs several simulations side by side so you can compare search strategies and settings.
 
Built by a team of seven students for CS 361 (Software Engineering I) at Oregon State University. The team name was "Bear Grylls Bot", which is still the name of the built app.
 
## Features
 
- **Probability-based search.** A Bayesian map of where the person could be, based on terrain, person type, distance from the last known position and time since last seen. Every look from the camera updates it.
- **Autonomous planning.** The drone chooses where to search next and replans by itself when what it sees, the operator, the battery or its settings change.
- **Obstacle avoidance.** A* routes never enter or clip terrain above the drone's ceiling.
- **Realistic camera.** What the drone can see depends on distance, vegetation and weather (Clear, Rain, Fog, Night). It checks unclear objects up close, so animals and rocks are not mistaken for the person, and it can fly under tall trees.
- **Battery.** The drone always keeps enough charge to fly home and land.
- **Operator tools.** Boost, set or exclude areas of the probability map, send the drone to a tile, or have it sweep a box.
- **Experiments.** Run identical searches that differ in one setting, compare the results in a table and export them to CSV.
- **Tested headless core.** The simulation runs without a window, so it is covered by automated tests.
 
## Getting Started
 
Requires Python 3.9 or newer (tested on 3.9, 3.12 and 3.13) on Windows, macOS or Linux.
 
```
pip install -r requirements.txt
python game.py          # start the simulation
python -m pytest        # run all tests (in tests/)
```
 
On macOS and Linux use `python3` (and `python3 -m pip`). On Windows you can use `py` (for example `py -m pip install -r requirements.txt` and `py game.py`).
 
Running the tests without opening windows:
 
- macOS / Linux: `SDL_VIDEODRIVER=dummy python3 -m pytest`
- Windows PowerShell: `$env:SDL_VIDEODRIVER="dummy"; py -m pytest`
 
**Dependencies** (`requirements.txt`): `numpy`, `pygame-ce`, `pytest`, and `pyinstaller` (only for building the macOS app).
 
**Troubleshooting:** the project uses `pygame-ce`. If the original `pygame` package is also installed, the two clash because both are imported as `pygame`. Run `pip uninstall pygame`, then install the requirements again.
 
## macOS App
 
Install the requirements, then build the windowed macOS application from the repository root:
 
```
python3 -m pip install -r requirements.txt
python3 -m PyInstaller --noconfirm --clean --windowed --name "Bear Grylls Bot" --osx-bundle-identifier com.beargrylls.bot --add-data "images:images" game.py
```
 
The app bundle is created at `dist/Bear Grylls Bot.app` (the team name). The `images/` folder is bundled with the app, and `resources.py` finds it both when running from source and in the built app. The app isn't signed, so the first time macOS may say it "can't be opened": right-click it and choose **Open**, or run `xattr -dr com.apple.quarantine "dist/Bear Grylls Bot.app"` for a downloaded build.
 
## How to Use It
 
1. **Setup.** The sidebar reads "Set the last known position". On the left, choose the person type (Hiker, Swimmer, Mountain climber, Tourist), time elapsed since last seen (default 1 h), map size (default 50 × 40), land cover (Mixed, Forest, Plains) and weather (Clear, Rain, Fog, Night). On the right, choose battery (1 to 60 min, default 4 min), ceiling (the highest the drone may fly, default 400 m), launch point and search strategy (Probability, Sweep, Spiral). To launch somewhere other than the last known position, press **Pick**, then click a free tile.
2. **Start.** Click the map to set the last known position. The mission starts and the drone searches on its own.
3. **Watch.** The left sidebar shows Target, Position, Searched %, Speed, Altitude, Time elapsed (a clock since the person was last seen) and Battery. The *Drone thinking* log on the right explains every decision.
4. **Guide the search** with the map tools on the right panel. The drone isn't ordered around: it re-weighs the probability map and replans, and the log says why.
5. **Result.** The mission ends when the person is found, when the drone lands at home on a low battery, or when you abort it. The sidebar then shows a Mission Summary: person type, weather, where the person was found, battery consumed, time elapsed, tiles checked, tiles scanned and MISSION SUCCESS or MISSION FAILURE.
6. **Dashboard** (Tab, or the Dashboard button): every simulation is shown as a card. Add one with **+ New simulation**, clone one, or run an experiment preset (Strategies, Ceilings, Batteries, Guidance, Under trees) to get identical searches that differ in one setting. Use Run all, Fast-forward and Speed (1×, 4×, 16×), then **Table** to compare them and **Export CSV**. Exported tables go to `experiments/` in the project when run from source, or `~/Documents/Bear Grylls Bot/` from the built app.
 
## Controls
 
| Input | Action |
|-------|--------|
| Left click | Use the selected map tool: **Boost** (make likelier, the default), **Set %** (exact probability per tile), **Exclude** (rule out), **Fly to** (send the drone) |
| Shift-drag or right-drag (Mac: Ctrl- or Cmd-drag) | Use the map tool on a box (with Fly to: sweep the box) |
| Alt/Option-click | Boost: make less likely. Exclude: put the area back |
| B / V / E / F | Pick Boost / Set % / Exclude / Fly to |
| [ and ] | Smaller / bigger brush |
| Left drag, mouse wheel, + / − | Move and zoom the map |
| 1 – 6 | Toggle map layers: elevation colors, contour lines, target backlog, searched area, probability, planned A* route (or click them in the sidebar) |
| G, or the A1 button | Show or hide tile coordinates |
| Pause / Resume button | Freeze or continue the mission |
| Show Unknown / Hide Unknown button | Show or hide where the person, animals and rocks are |
| P | Clear queued fly-to targets |
| X | Abort the current mission (Mission Summary shows MISSION FAILURE) |
| Tab or D | Dashboard of all simulations |
| W | Next weather (on the setup screen) |
| Space, or the Reset button | Back to the setup screen with a new map; battery, ceiling and strategy are kept (Space does nothing on the setup screen itself) |
| Esc | Close an open menu, or quit |
 
The window can be resized or maximized; the map is repainted in more detail at larger sizes. The right panel's Map view switches one simulation between Terrain, Heatmap, Obstacles and Tactical; the dashboard's View buttons switch all of them.
 
## How the Drone Searches
 
- **Obstacles.** A tile is an obstacle if the drone can't fly over it below its ceiling: mountain peaks always (at the default 400 m ceiling, exactly the peaks), and with a lower ceiling also high ground and tall vegetation (ground + vegetation height + clearance above the ceiling). Routes never enter an obstacle or cut its corner; every step is checked again before the drone takes it. Clicking an obstacle with Fly to sends the drone to the nearest reachable tile instead.
- **Vegetation.** Grassland, brush (1–3 m), deciduous forest (8–25 m) and conifers (20–45 m) differ in how they look, how tall they are, and how much they hide a person from the camera.
- **Detection.** Each look finds a visible person with a chance that depends on cover, distance and weather. Unclear objects are investigated up close, so animals and rocks are not reported as the person.
- **Probability.** A Bayesian map: prior (terrain, person type, distance from the last known position, time since last seen) × operator guidance × what has been searched. Every look multiplies a tile by (1 − chance the camera would have spotted the person there), so dense canopy is cleared slowly and open ground quickly. Tiles above the ceiling hold no probability.
- **Under the canopy.** Where the goal is in woods tall enough to fly under, enough probability is at stake and the battery is at least 35%, the drone drops through a nearby clearing, flies slowly between the trunks (about 1.2 tiles/s; it sees the forest floor, but only 3 tiles ahead) and climbs back out through a clearing. It never passes through the crowns or under trees too short to fly beneath. On the map it is drawn smaller as it descends, then seen through the leaves with a faint ring around it.
- **Drone size.** The drone is drawn bigger the higher it flies and smaller as it comes down.
- **Battery.** The drone always keeps enough charge to fly home. When it can't reach any likely area and still get back, it stops searching, flies straight to its launch tile and lands.
- **Replanning.** The drone re-picks its goal when the operator changes the map, the ceiling or search strategy changes, its goal turns out to be already searched or excluded, a much better goal appears, or the battery can't reach the goal and still get home.
 
## Code Layout
 
| File | Component | Purpose |
|------|-----------|---------|
| `game.py` | Interface | Pygame window and main loop: setup screen, search view and dashboard; input, then simulation updates, then draw |
| `operator_panel.py` | Interface | Right panel: battery, ceiling, launch point, strategy, view style, map tools, the drone's dialogue |
| `sidebar.py` | Interface | Left panel: setup choices, mission status, Pause / Reset / Show Unknown buttons, map layer switches |
| `dashboard.py` | Interface | Cards for every simulation, run/pause/clone/experiment controls, comparison table |
| `renderer.py` | Display | All pygame drawing of the map: cached satellite picture, view styles, overlays, route, drone |
| `satellite.py` | Display | Procedural satellite-style map picture: terrain colors, tree crowns, texture, hillshading, contour lines |
| `minimap.py` | Display | Small numpy pictures of a simulation in each view style |
| `world.py` | Environment | Terrain, elevation, vegetation, obstacles for a ceiling, and the navigation grid |
| `terrain_gen.py` | Environment | Random terrain generation for each land cover |
| `weather.py` | Environment | Weather types and how they shorten the camera's range |
| `simulation.py` | Navigation | Headless simulation: drone movement, mission flow, guidance, replanning, metrics |
| `sim_manager.py` | Navigation | Several isolated simulations: create, clone, experiments, run, compare, CSV export |
| `sim_config.py` | Navigation | Drone settings (`SimConfig`) and reproducible scenarios (`Scenario`) |
| `belief.py` | Navigation | Bayesian probability map: observations, boost / set / exclude |
| `probability.py` | Navigation | Prior probability from terrain, person type and distance |
| `strategies.py` | Navigation | Search strategies: probability-greedy, sweep (lawnmower), spiral |
| `mission.py` | Navigation | Search logic: what the camera sees, detections, belief updates |
| `target_identifier.py` | Navigation | Drone field of view, visibility through vegetation and mountains, object placement |
| `battery.py` | Navigation | Battery drain and the charge needed to get home |
| `motion.py` | Navigation | Acceleration, climbing and descending |
| `dialogue.py` | Navigation | The drone's timestamped internal dialogue |
| `rover.py` | Navigation | Optimistic A* rover; `update(dt)` drives it in real time at `speed` tiles/second |
| `astar.py`, `frontier.py`, `grid.py`, `sensor.py` | Navigation | Pathfinding, frontier exploration, occupancy grid, simulated lidar |
| `integration.py` | Integration | Headless adapter for teammates (see `docs/INTEGRATION_GUIDE.md`) |
| `config.py` | Shared | Shared settings: map size, drone speed, battery, window size |
| `resources.py` | Shared | Finds bundled files (images) from source and in PyInstaller builds |
| `tests/` | Testing | Automated tests, one file per component (`python -m pytest`) |
| `docs/` | Documentation | Supporting guides |
| `images/` | Display | Tile, drone, and background images |
 
Only `game.py`, `renderer.py`, `operator_panel.py`, `dashboard.py` and `sidebar.py` use pygame; the simulation runs headless, so it can be tested (and run many times over for experiments) without a window.
 
## Testing
 
519 automated pytest tests in 28 files under `tests/`, one file per component. They cover pathfinding, collision safety against the ceiling, the belief map, battery, detection, vegetation and under-canopy search, weather, replanning, terrain generation, multiple simulations, the dashboard, the UI panels, zoom and window resizing, and drawing speed.
 
```
python -m pytest                              # all tests
python -m pytest tests/test_collision.py      # one component
```
 
## Known Issues
 
- Weather can be changed only on the setup screen (W), not during a mission.
- `tests/test_battery.py::test_low_battery_flies_home_and_lands` fails: when no remaining area is reachable, the drone heads home earlier (around 38% battery) than the test expects (close to the 5% reserve).
- pygame-ce shows a deprecation warning for `pygame.Window.from_display_module()` in `game.py`; a future pygame-ce version may remove it.
 
# Project Background
 
The sections below come from the course project plan.
 
## Project Goal
 
The main goal of our project is a system that simulates a rescue drone operation in a realistic virtual environment while giving the operator input options. The system is made of several components, integrated so that each can be developed independently. The **Environment Component** generates and holds the virtual environment, including its obstacles. The **Navigation Component** holds all drone data and handles autonomous navigation, obstacle avoidance and target detection. The **Display Component** shows the virtual environment, the drone and its objectives in real time in a way that is clear and easy to understand. The **Interface Component** gives the operator input options such as search parameters, area guidance and simulation control.
 
## User Story
 
As a search-and-rescue drone operator, I need a drone that can search for a person autonomously and also accept my input, so that I am able to rescue more missing people.
 
## Primary Users
 
Search-and-rescue drone operator, Product Owner, Software Licensing team of the Search and Rescue department, and the leader responsible for training operators to use the software.
 
## User Scenario
 
As a search-and-rescue drone operator, I use the simulated drone software to locate a missing person in a virtual environment that simulates a real-world search area. My goal is to find the missing person as efficiently and safely as possible while keeping control over the drone's flight parameters. I set up the search with the person type, time since last seen, last known position, battery, ceiling and search strategy, and the system prepares the drone to begin its autonomous search.
 
Once the simulation starts, I monitor the drone as it searches without needing constant manual control. The system displays the drone's position, speed, altitude, battery and search progress, so I can check that it is operating within the desired flight parameters. If I get new information, I guide the search by boosting, setting or excluding areas, sending the drone to a tile or a search box, or changing the ceiling or strategy, and the drone replans. When the drone detects the missing person, the system alerts me and reports the location. At the end of the mission, a summary shows how the search went.
 
## Functional Requirements
 
FR-01
The system shall provide a simulated search-and-rescue environment that has a defined search area, obstacles, and a missing-person target.
 
FR-02
The system shall allow drone operators to start, pause, resume, and stop the search mission.
 
FR-03
The system shall navigate autonomously through the simulated search area without requiring continuous manual control.
 
FR-04
The system shall detect obstacles within the simulated environment and adjust its route to avoid collisions.
 
FR-05
The system shall identify a missing-person target when the target satisfies the simulation's detection conditions.
 
FR-06
The system shall allow the operator to provide search parameters, including the starting location and search area.
 
FR-07
The system shall display the drone's current position and search progress during a mission.
 
FR-08
The system shall notify the operator when a missing-person target is detected and report its location.
 
FR-09
The system shall calculate a navigation path to cover the designated search area.
 
FR-10
The system shall record mission results, including areas searched, targets detected, and mission completion status.
 
FR-11
The system shall allow the operator to restart a simulation or begin a new search mission.
 
FR-12
The system shall end the mission when the search is completed or the operator issues a stop command.
 
## Nonfunctional Requirements
 
NFR-01 Performance
The simulation shall initialize within 5 seconds under the agreed testing environment.
 
NFR-02 Response Time
The system shall process operator commands within 1 second during normal operation.
 
NFR-03 Reliability
The system shall complete at least 95% of predefined test missions without an unexpected software failure.
 
NFR-04 Accuracy
The target detection component shall correctly identify at least 90% of detectable targets across the agreed test scenarios.
 
NFR-05 Usability
A new operator shall be able to start a basic search mission within 3 minutes using the provided instructions.
 
NFR-06 Maintainability
The software shall separate navigation, obstacle detection, target detection, and user interaction into independently testable components.
 
NFR-07 Compatibility
The application shall run successfully in the team's documented development environment.
 
NFR-08 Safety
The simulated drone shall avoid collisions in at least 95% of the team's predefined obstacle-avoidance tests.
 
NFR-09 Testability
Each major functional component shall have documented test cases covering expected behavior and at least one failure condition.
 
NFR-10 Documentation
The GitHub repository shall contain setup instructions, execution instructions, dependencies, and a description of the main system components.
 
## Definition of Done
 
Our team's shared definition of done defines a finished software increment as one that can be demonstrated in the fully integrated system (it runs without bugs within the entire program), has specific tests that it passes, and is integrated into the shared GitHub repository.
 
## Team
- Jason Chen
- Mahad Awais
- Aung Aung Myint Myat
- Andrew Gustafson
- Connor Powers
- Abdul Wahid Khan
- Muhammad Ali Badar Bajwa
 
