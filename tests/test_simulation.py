from simulation import Simulation
from target_identifier import EMPTY, TREE, MOUNTAIN
from world import TerrainMap


def make_sim(terrain=None, objects=None, width=7, height=7, speed=2.0):
    """Simulation on a fixed map, with no console output."""
    sim = Simulation(width, height, speed=speed, seed=0, log=lambda *_: None)
    sim.terrain.terrain = terrain or [[EMPTY] * width for _ in range(height)]
    sim.new_mission(objects if objects is not None else {})
    return sim


def run_for(sim, seconds, dt=1 / 64):   # power-of-two dt sums exactly
    for _ in range(round(seconds / dt)):
        sim.update(dt)


# --- Terrain map ---

def test_same_seed_same_map():
    assert TerrainMap(10, 8, seed=3).terrain == TerrainMap(10, 8, seed=3).terrain


def test_nav_grid_blocks_mountains_only():
    terrain = TerrainMap(3, 1, seed=0)
    terrain.terrain = [[EMPTY, TREE, MOUNTAIN]]
    assert terrain.to_nav_grid().grid.tolist() == [[0, 0, 1]]


def test_drone_never_starts_on_a_mountain():
    terrain = [[MOUNTAIN] * 7 for _ in range(7)]
    sim = make_sim(terrain)
    assert sim.terrain.terrain[0][0] == EMPTY


# --- Operator commands and movement ---

def test_drone_flies_over_time():
    sim = make_sim()
    sim.send_drone((4, 0))
    assert sim.drone.moving
    assert sim.drone.pos == (0, 0)          # nothing moves until update(dt)

    run_for(sim, 1.0)                        # 2 tiles per second
    assert sim.drone.pos == (2, 0)

    run_for(sim, 1.0)
    assert sim.drone.pos == (4, 0)
    assert not sim.drone.moving
    assert "Searching" in sim.status()[0]


def test_unreachable_destination_keeps_drone_still():
    terrain = [[EMPTY] * 7 for _ in range(7)]
    for y in range(7):
        terrain[y][3] = MOUNTAIN
    sim = make_sim(terrain)
    sim.send_drone((6, 6))
    assert not sim.drone.moving
    assert sim.mission.operator_target is None


def test_clicking_off_the_map_is_ignored():
    sim = make_sim()
    sim.send_drone((99, 99))
    assert not sim.drone.moving


# --- Mission flow ---

def test_person_in_view_at_start_is_found():
    sim = make_sim(objects={(0, 3): "PERSON"})
    assert sim.mission.found == (0, 3)


def test_drone_investigates_unknown_and_finds_person():
    terrain = [[EMPTY] * 7 for _ in range(7)]
    terrain[1][0] = TREE                     # the person is only half visible at the start
    sim = make_sim(terrain, objects={(0, 3): "PERSON"})
    assert sim.mission.current_poi == (0, 3)
    assert sim.drone.moving

    run_for(sim, 5.0)
    assert sim.mission.found == (0, 3)
    assert not sim.drone.moving


def test_finding_person_stops_drone_mid_flight():
    # Facing S at the start the person is out of view; the first step east turns the drone toward them.
    sim = make_sim(objects={(5, 1): "PERSON"})
    assert sim.mission.found is None
    sim.send_drone((6, 0))
    run_for(sim, 5.0)
    assert sim.mission.found == (5, 1)
    assert sim.drone.pos == (1, 0)
    assert not sim.drone.moving


def test_regenerate_starts_a_new_mission():
    sim = make_sim()
    sim.send_drone((6, 6))
    old_mission = sim.mission
    sim.regenerate()
    assert sim.mission is not old_mission
    assert sim.mission.operator_target is None   # old destination dropped
    assert sim.terrain.terrain[0][0] == EMPTY
    assert "PERSON" in sim.mission.objects.values()

def test_randomize_only_uses_terrain_codes():
    terrain = TerrainMap(20, 16, seed=1)
    allowed = {EMPTY, TREE, MOUNTAIN}
    assert all(code in allowed for row in terrain.terrain for code in row)
    assert len(terrain.contours) == 16 and len(terrain.contours[0]) == 20

def test_person_under_drone_at_start_is_found():
    sim = make_sim(objects={(0, 0): "PERSON"})
    assert sim.mission.found == (0, 0)


def test_finding_person_clears_queued_targets():
    sim = make_sim(objects={(0, 3): "PERSON"})      # found right away
    sim.targets = [(6, 6), (5, 6)]                   # left over from earlier clicks
    sim.current_target = (6, 0)
    sim._handle_action(("found", (0, 3)))
    assert sim.targets == [] and sim.current_target is None
    run_for(sim, 2.0)
    assert sim.drone.pos == (0, 0)                   # drone stays put


def test_operator_can_still_move_drone_after_found():
    sim = make_sim(objects={(0, 3): "PERSON"})
    assert sim.mission.found == (0, 3)
    sim.push_target([(4, 0)])
    run_for(sim, 3.0)
    assert sim.drone.pos == (4, 0)
    assert sim.mission.last_fov                       # cone moved with the drone
    assert all(x >= 4 for x, _ in sim.mission.last_fov)

def test_no_object_is_investigated_twice(monkeypatch):
    """Run seeded missions with operator clicks; each unknown object is
    investigated at most once (a click only pauses and resumes it)."""
    import random
    from collections import Counter
    import mission as mission_mod

    started, resumed = Counter(), Counter()
    orig_start, orig_go = mission_mod.Mission.start_next, mission_mod.Mission.operator_go

    def start_next(self):
        action = orig_start(self)
        if action:
            started[(id(self), action[1])] += 1
        return action

    def operator_go(self, tile):
        if self.current_poi is not None:
            resumed[(id(self), self.current_poi)] += 1
        return orig_go(self, tile)

    monkeypatch.setattr(mission_mod.Mission, "start_next", start_next)
    monkeypatch.setattr(mission_mod.Mission, "operator_go", operator_go)

    for seed in range(10):
        rng = random.Random(seed)
        sim = Simulation(20, 16, seed=seed, log=lambda *_: None)
        for frame in range(3000):
            if frame % 150 == 75:                      # operator clicks mid-search
                sim.push_target([(rng.randrange(20), rng.randrange(16))])
            sim.update(1 / 30)
            if sim.mission.found:
                break

    assert started, "the test maps should produce some unknown objects"
    for poi, count in started.items():
        assert count - resumed[poi] <= 1
    
