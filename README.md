# Bear-Grylls-Bot

# Getting Started

Requires Python 3.10+.

```
pip install -r requirements.txt
python game.py          # interactive search-and-rescue simulation
python -m pytest        # run all tests (in tests/)
```

## macOS App

Install the requirements, then build the windowed macOS application from the
repository root:

```
python3 -m pip install -r requirements.txt
python3 -m PyInstaller --noconfirm --clean --windowed --name "Bear Grylls Bot" --osx-bundle-identifier com.beargrylls.bot --add-data "images:images" game.py
```

The app bundle is created at `dist/Bear Grylls Bot.app`. The `images/` folder is
bundled with the app, and `resources.py` resolves its path both in development
and in PyInstaller builds.

**Controls (game.py):**

| Input | Action |
|-------|--------|
| Left click | Send the drone to a tile |
| Right click + drag | Select an area; its tiles are queued as targets |
| P | Clear queued targets |
| X | Abort the current mission |
| 1 – 6 | Toggle map layers: elevation colors, contour lines, target backlog, searched area, probability, planned A* route (or click them in the sidebar) |
| Space | New map and mission |
| Esc | Quit |

The window can be resized or maximized; the map is repainted in more detail at larger sizes.

## Code Layout

| File | Component | Purpose |
|------|-----------|---------|
| `game.py` | Interface | Pygame window and main loop: input, then `Simulation.update(dt)`, then draw |
| `renderer.py` | Display | All pygame drawing: cached satellite map, view cone, route, objects, drone, status text |
| `satellite.py` | Display | Procedural satellite-style map picture: terrain colors, tree crowns, texture, hillshading, contour lines |
| `sidebar.py` | Interface | Google Maps-style operator panel: mission status, Pause / Reset / Show hidden buttons, map layer switches |
| `simulation.py` | Navigation | Headless simulation: drone movement and mission flow, advanced by `update(dt)` |
| `world.py` | Environment | Random terrain, elevation, and moisture, and conversion to a navigation grid |
| `mission.py` | Navigation | Search logic: what to investigate next, when the person is found |
| `target_identifier.py` | Navigation | Drone field of view, visibility through trees/mountains, object placement |
| `rover.py` | Navigation | Optimistic A* rover; `update(dt)` drives it in real time at `speed` tiles/second |
| `astar.py`, `frontier.py`, `grid.py`, `sensor.py` | Navigation | Pathfinding, frontier exploration, occupancy grid, simulated lidar |
| `integration.py` | Integration | Headless adapter for teammates (see `docs/INTEGRATION_GUIDE.md`) |
| `config.py` | | Shared settings: map size, drone speed, window size |
| `tests/` | Testing | Automated tests, one file per component (`python -m pytest`) |
| `docs/` | Documentation | Supporting guides |
| `images/` | Display | Tile, drone, and background images |

Everything except `game.py` and `renderer.py` runs without pygame, so it can be tested headless.

# Project Goal 
The main goal for our project is to create a system that accurately simulates a rescue drone operation in a realistic virtual environment while including user input options. The system will be composed of multiple components, and each are integrated in a way that allows for each component to be developed independent of other components. The core component is the **Environment Component**, which generates and holds the virtual environment and is responsible for obstacle generation as well. To simulate the drone the **Navigation Component** holds all drone data, and handles autonomous navigation and obstacle avoidance and target detection. The **Display Component** will display the virtual environment and the drone as well as its objectives in real time in a manner that is accessible and easily understandable for users. This will complement the **Interface Component** which presents the user with input options such as area targeting.


# User Story 
As a search-and-rescue drone operator, I need to have a drone that can autonomously search for a person as well as accept user input so that I am able to rescue more missing people.


# Primary Users 
Search and Rescue drone operator, Product Owner, Software Licensing team of Search and Rescue department, Leader responsible for training operators to use the software

# User Scenario 
As a search-and-rescue drone operator, I use the simulated drone software system to locate a missing person in a virtual environment that simulates a real-world search area. My primary goal is to find the missing person as efficiently and safely as possible while maintaining control over the drone’s flight parameters. I interact with the system through a user interface that accepts varied operator inputs, such as target locations and points of interest. Based on these inputs, the system initializes the simulation and prepares the drone to begin its autonomous search.

Once the simulation starts, I monitor the drone as it navigates the environment and searches for the missing person without requiring constant manual control. Throughout the mission, the system tracks and displays the drone’s current speed and altitude, allowing me to verify that it is operating within the desired flight parameters. If I need to change the target area or adjust the drone’s speed or height, I provide new instructions through the interface, and the system responds by updating the drone’s behavior. When the simulated drone detects the missing person, the system alerts me and provides the relevant location information so I can assess the result. By the end of the simulation, I expect to have successfully located the missing person.

# Functional Requirements
FR-01
The system shall provide a simulated search and rescue environment that have a defined search area, obstacles, and a missing person target.

FR-02
The system  allows  drone operators to start, pause, resume, and stop the search mission.

FR-03
The system will autonomously navigate through the simulated search area without requiring continuous manual control.

FR-04
The system detects obstacles within the simulated environment and adjust its route according to it  to avoid collisions.

FR-05
The system shall identify a missing person target when the target satisfies the simulation's detection conditions and requirements.

FR-06
The system also allows the operator to provide search parameters, including the starting location and search area.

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
The system shall terminate the mission when the search is completed or the operator issues a stop command



# Nonfunctional Requirements

NFR-01  Performance
The simulation shall initialize within 5 seconds under the agreed testing environment.

NFR-02  Response Time
The system shall process operator commands within 1 second during normal operation.

NFR-03  Reliability
The system shall complete at least 95% of predefined test missions without an unexpected software failure.

NFR-04  Accuracy
The target detection component shall correctly identify at least 90% of detectable targets across the agreed test scenarios.

NFR-05  Usability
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

# Definition of Done
Our team’s shared definition of done defines a finished software increment as one that can be demonstrated in the context of the fully integrated system (be runnable without bugs within the entire program), has specific tests and is able to pass them, and is integrated into the shared GitHub repository. We will make sure that future software increments follow these guidelines so we have a standard for our progress.


## Team Members
- Jason Chen
- Mahad Awais
- Aung Aung Myint Myat
- Andrew Gustafson
- Connor Powers
- Abdul Wahid Khan  
- Muhammad Ali Badar Bajwa