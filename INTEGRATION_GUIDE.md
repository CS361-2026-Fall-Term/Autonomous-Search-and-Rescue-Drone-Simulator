# CS 361 rover integration guide

The upstream files are preserved. `integration.py` is an optional headless adapter for the Bear Grylls Bot team.

## Data contract

- `cells`: rectangular 2D array, `cells[y][x]`; 0 = free, 1 = obstacle.
- `start`, `goal`, and `status()['position']`: `(x, y)` tuples, zero-based.
- `status()` returns `state`, `position`, `goal`, `steps`, `replans`, `path`.
- `start()`, `pause()`, `stop()`, `tick()`, `run(max_steps)` are callable from an operator UI or simulation loop.
- `run()` is bounded by `max_steps`; state may remain `running` when the budget is exhausted.
- An unreachable goal returns `stuck` in this adapter; it does not expose the original `run()`'s ground-truth `unreachable` precheck.

## Example

```python
from integration import NavigationController
cells = [[0, 0, 0], [0, 1, 0], [0, 0, 0]]
nav = NavigationController(cells, start=(0, 0), goal=(2, 2))
nav.start()
while nav.status()['state'] == 'running':
    update = nav.tick()
    print(update['position'], update['state'])
```

## Running tests

`python -m unittest discover -s tests -v`

## Limitations / integration TODO

- `LidarSensor` reads a full ground-truth occupancy map, so external live sensor observations are not yet supported.
- The upstream `Rover.run()` performs a ground-truth reachability check. The adapter uses `step()` instead.
- `tick()` is synchronous and does not provide live replanning from changing environment data.
- `stop()` is terminal; construct a new controller to restart.
- Visualizer remains upstream and was not modified.
- A* is 4-connected; no diagonal motion, robot footprint, or physical dynamics.
- Coordinate conversion may be needed for teammates' graphics/target identification modules.
