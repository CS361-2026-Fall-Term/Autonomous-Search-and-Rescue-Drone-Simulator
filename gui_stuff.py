import pygame
import random
from rover import Rover
from grid import Grid

# --- Target identification ---
from target_identifier import place_objects, BLOCKING_TILES
from mission import Mission

pygame.init()
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
NUM_TILES_W = 20
NUM_TILES_H = 16
TILE_W = int(SCREEN_WIDTH/NUM_TILES_W)
TILE_H = int(SCREEN_HEIGHT/((NUM_TILES_H+1)*0.5))

P_MAX = TILE_W / 5
P_RATE = (TILE_W * 2)/300

# --- Target identification: drawing settings ---
OBJECT_COLORS = {
    "PERSON": (220, 50, 50),
    "ANIMAL": (240, 150, 40),
    "ROCK":   (140, 140, 140),
}
UNKNOWN_COLOR = (250, 220, 60)
FOV_COLOR = (80, 160, 255, 70)
SHOW_HIDDEN_OBJECTS = True   # draw not-yet-seen objects faintly (for debugging/demo)

rover_path = [(0,0)]
class Drone:
    pos = None
    texture = None
    path = []
    def __init__(self, x, y, t):
        self.pos = (x,y)
        self.texture = t
        self.path = []
    def update(self):
        if self.path:
            self.pos = self.path.pop(0)
            


class Tile:
    plus:int = 0
    icon_num:int = 0
    e:int = 0
    ref = None
    def __init__(self, e = 0, icon_num=0):
        self.icon_num = icon_num
        self.plus = e
        self.e = e
    def hover(self):
        if self.icon_num == 4:
            self.ref.hover()
            self.ref.hover()
        elif self.plus <= P_MAX+self.e:
            self.plus += P_RATE

    def check(self):
        
        if self.plus > self.e:
            self.plus -= P_RATE
        else:
            self.plus = self.e

    
        


class GUI:
    """Owns everything that isn't the map: background, coordinates button, input events."""
    def __init__(self, screen):
        self.screen = screen

        self.coords = pygame.image.load("images/coordinates.png").convert_alpha()
        self.coords = pygame.transform.scale(self.coords, (SCREEN_WIDTH / 6, SCREEN_HEIGHT / 12))
        self.coords_rect = self.coords.get_rect(center = (SCREEN_HEIGHT / 12, SCREEN_HEIGHT - SCREEN_HEIGHT / 24))

        self.background = pygame.image.load("images/background.jpg").convert()
        self.background = pygame.transform.scale(self.background, (SCREEN_WIDTH,SCREEN_HEIGHT))
        
        d_texture = pygame.image.load("images/drone.png").convert_alpha()
        d_texture = pygame.transform.scale(d_texture, (TILE_W/1.5, TILE_H/1.5))
        
        self.drone = Drone(0,0,d_texture)

        # --- Target identification ---
        self.font = pygame.font.SysFont(None, 24)
        self.fov_tile = pygame.Surface((TILE_W, int(TILE_H / 2)), pygame.SRCALPHA)
        self.fov_tile.fill(FOV_COLOR)


    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN:
            # # if self.coords_rect.collidepoint(event.pos):
            # #     print("Working...")
            # else:
                mouse_tile = (int(event.pos[0]/TILE_W), int(event.pos[1]/(TILE_H/2)))
                if mouse_tile[0] in range(NUM_TILES_W) and mouse_tile[1] in range(NUM_TILES_H):
                    return mouse_tile
        return None


    def draw_background(self):
        self.screen.blit(self.background, (0, 0))

    def draw_overlay(self):
        self.screen.blit(self.drone.texture, ((self.drone.pos[0]+0.25)*(TILE_W), (self.drone.pos[1])*(TILE_H/2)))
        # self.screen.blit(self.coords, (0, SCREEN_HEIGHT - SCREEN_HEIGHT / 12))

    # --- Target identification ---

    def tile_center(self, pos):
        """Screen position for the middle of a tile (matches the drone's drawing)."""
        x, y = pos
        return (int((x + 0.5) * TILE_W), int(y * (TILE_H / 2) + TILE_H / 4))

    def draw_fov(self, cells):
        """Shade the tiles in the drone's current view cone."""
        for (x, y) in cells:
            self.screen.blit(self.fov_tile, (x * TILE_W, y * (TILE_H / 2)))

    def draw_objects(self, mission):
        """
        Draw objects by what the drone knows about them:
          not seen yet  -> faint outline (only if SHOW_HIDDEN_OBJECTS)
          seen, unclear -> yellow
          identified    -> its own color
        """
        for pos, obj_type in mission.objects.items():
            center = self.tile_center(pos)
            known = mission.known.get(pos)

            if known is None:
                if SHOW_HIDDEN_OBJECTS:
                    pygame.draw.circle(self.screen, OBJECT_COLORS[obj_type], center, 5, 1)
            elif known == "UNKNOWN":
                pygame.draw.circle(self.screen, UNKNOWN_COLOR, center, 7)
            else:
                pygame.draw.circle(self.screen, OBJECT_COLORS[known], center, 7)

        if mission.found is not None:
            pygame.draw.circle(self.screen, (255, 255, 255), self.tile_center(mission.found), 12, 2)

    def draw_status(self, text):
        label = self.font.render(text, True, (255, 255, 255))
        self.screen.blit(label, (10, 10))


class TileMap:
    """Owns the tile grid, the tile images, and the hover/draw logic."""
    # HEIGHTS = [[5,5,4,3,2,1,0,0,1,2],
    #            [5,4,3,3,2,1,1,1,2,2],
    #            [4,4,3,2,1,1,1,1,2,3],
    #            [3,3,3,2,1,1,1,2,3,3],
    #            [3,3,2,1,1,1,1,2,3,4],
    #            [3,2,2,1,1,1,1,2,3,3],
    #            [3,2,2,1,1,1,1,2,2,3],
    #            [2,2,2,1,1,1,1,2,3,3]]

    # TILE_M =[[0,1,1,1,1,2,3,4,1,1],
    #          [0,0,1,1,0,2,4,4,1,1],
    #          [0,0,0,1,2,3,4,2,1,1],
    #          [0,1,0,2,2,4,4,2,0,1],
    #          [0,1,1,1,3,4,1,1,0,1],
    #          [1,1,1,2,4,4,1,2,0,0],
    #          [0,1,1,1,2,2,1,1,0,0],
    #          [1,1,1,0,2,0,1,1,1,0]]
    # REFS = [(0,6),(2,5),(4,4)]

    def __init__(self, screen):
        self.screen = screen

        self.base = pygame.image.load("images/base_tile_p.png").convert_alpha()
        self.base = pygame.transform.scale(self.base, (TILE_W, TILE_H))
        self.tree = pygame.image.load("images/tree_tile_p.png").convert_alpha()
        self.tree = pygame.transform.scale(self.tree, (TILE_W, TILE_H))
        self.moun = pygame.image.load("images/mountain_tile_p.png").convert_alpha()
        self.moun_b = pygame.transform.scale(self.moun, (TILE_W*2, TILE_H*2))
        self.moun = pygame.transform.scale(self.moun, (TILE_W, TILE_H))

        # self.tiles = [[Tile((5-self.HEIGHTS[i][j]) * TILE_H*0.04, self.TILE_M[i][j]) for j in range(NUM_TILES_W)] for i in range(NUM_TILES_H)]

        # for i in self.REFS:
        #     t = self.tiles[i[0]][i[1]]
        #     self.tiles[i[0]][i[1]+1].ref = t
        #     self.tiles[i[0]+1][i[1]+1].ref = t
        #     self.tiles[i[0]+1][i[1]].ref = t
        self.tiles = []
        self.randomize()
        self.tiles[0][0].icon_num = 0

    def randomize(self):
        self.tiles = [[Tile(random.randint(-1,3),random.randint(-1,2)) for j in range(NUM_TILES_W)] for i in range(NUM_TILES_H)]

    def update_and_draw(self, mouse_pos):
        mouse_tile = [int(mouse_pos[0]/TILE_W), int(mouse_pos[1]/(TILE_H/2))]
        for i in range(NUM_TILES_H):
            for j in range(NUM_TILES_W):
                t = self.tiles[i][j]
                if j == mouse_tile[0] and i == mouse_tile[1]:
                    t.hover()
                else:
                    t.check()
                if t.icon_num == 1:  
                    self.screen.blit(self.tree, (j*(TILE_W), i*(TILE_H/2)-t.plus))
                elif t.icon_num == 2: 
                    self.screen.blit(self.moun, (j*(TILE_W), i*(TILE_H/2)-t.plus))
                elif t.icon_num == 0 or t.icon_num == -1:
                    self.screen.blit(self.base, (j*(TILE_W), i*(TILE_H/2)-t.plus))
                elif t.icon_num == 3:
                    self.screen.blit(self.moun_b, (j*(TILE_W), ((i*(TILE_H/2)-(TILE_H/4)-t.plus))))


class Game:
    def __init__(self,screen_width=SCREEN_WIDTH,screen_height=SCREEN_HEIGHT):
        self.screen = pygame.display.set_mode((screen_width,screen_height))
        self.clock = pygame.time.Clock()
        self.running = True
        self.dt = 0
        self.screen_man_t = 0
        self.move_timer = 0
        self.player_pos = pygame.Vector2(self.screen.get_width() / 2, self.screen.get_height() / 2)
        self.player_y = 0

        self.gui = GUI(self.screen)
        self.tile_map = TileMap(self.screen)

        # --- Target identification ---
        self.grid = None
        self.mission = None

    # --- Target identification: mission setup ---

    def build_nav_grid(self):
        """Convert the tile map into the 0/1 grid navigation expects (mountains block)."""
        grid = Grid(NUM_TILES_W, NUM_TILES_H, 0)
        for i in range(NUM_TILES_H):
            for j in range(NUM_TILES_W):
                if self.tile_map.tiles[i][j].icon_num in BLOCKING_TILES:
                    grid.grid[i][j] = 1
        return grid

    def new_mission(self):
        """Build the nav grid, place objects, and start a fresh search."""
        x, y = self.gui.drone.pos
        self.tile_map.tiles[y][x].icon_num = 0   # drone never starts on a mountain
        self.gui.drone.path = []

        self.grid = self.build_nav_grid()
        objects = place_objects(self.tile_map.tiles, exclude=[self.gui.drone.pos])
        self.mission = Mission(self.tile_map.tiles, objects)
        print("Objects placed:", objects)

        self.handle_action(self.mission.look(self.gui.drone.pos))

    # --- Target identification: moving the drone ---

    def go_to(self, tile):
        """Plan a path to tile and start the drone along it. Used by clicks and POIs."""
        if tile == self.gui.drone.pos:
            self.gui.drone.path = []
            return 'success'

        rover = Rover(self.grid, self.gui.drone.pos, tile, 100)
        result = rover.run()
        messages = {
                'success':     f"Goal reached! Steps: {len(rover.history)}  Replans: {rover.replans}",
                'unreachable': "Goal is unreachable on this map. Try a different destination.",
                'stuck':       f"Rover got stuck. Steps: {len(rover.history)}  Replans: {rover.replans}",
        }
        print(messages[result])
        if result == 'success':
            rover.history.append(rover.path[0])
            self.gui.drone.path = rover.history
        return result

    def send_drone(self, tile):
        """Operator clicked a tile."""
        print('destination selected: ', tile)
        self.mission.operator_go(tile)
        result = self.go_to(tile)
        if result != 'success':
            self.handle_action(self.mission.operator_failed())
        elif not self.gui.drone.path:      # clicked the drone's own tile
            self.handle_action(self.mission.on_arrival(self.gui.drone.pos))

    def handle_action(self, action):
        """Carry out what the mission decided."""
        while action is not None:
            kind = action[0]

            if kind == "found":
                self.gui.drone.path = []
                print(f"PERSON FOUND at {action[1]}")
                return

            if kind == "investigate":
                poi = action[1]
                print(f"Investigating {poi}")
                result = self.go_to(poi)
                if result != 'success':
                    action = self.mission.poi_unreachable()
                    continue
                if not self.gui.drone.path:    # already on the POI
                    action = self.mission.on_arrival(self.gui.drone.pos)
                    continue
                return

            if kind == "cleared":
                print(f"{action[1]} checked: {action[2]}")
                action = self.mission.start_next()
                if action is None:
                    self.gui.drone.path = []
                continue

            return

    def handle_events(self):
        clicked = None
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            r = self.gui.handle_event(event)
            if r:
                clicked = r
        return clicked

    def handle_keys(self):
        keys = pygame.key.get_pressed()
        # if keys[pygame.K_w]:
        #     self.player_pos.y -= pow(300 * self.dt, self.player_pos.y/400)
        # if keys[pygame.K_s]:
        #     self.player_pos.y += pow(300 * self.dt, self.player_pos.y/400)
        # if keys[pygame.K_a]:
        #     self.player_pos.x -= pow(300 * self.dt, self.player_pos.y/400)
        # if keys[pygame.K_d]:
        #     self.player_pos.x += pow(300 * self.dt, self.player_pos.y/400)
        if keys[pygame.K_SPACE] and self.screen_man_t > 10:
            self.tile_map.randomize()
            self.new_mission()      # new map needs a new nav grid and new objects
            self.screen_man_t = 0

    def draw(self):
        self.gui.draw_background()
        self.tile_map.update_and_draw(pygame.mouse.get_pos())
        self.gui.draw_fov(self.mission.last_fov)
        self.gui.draw_objects(self.mission)
        self.gui.draw_overlay()
        self.gui.draw_status(self.mission.status())

    def update(self):
        """One frame of the game."""
        r = self.handle_events()
        if r:
            self.send_drone(r)

        self.draw()
        self.handle_keys()

        if self.move_timer > 1:
            prev = self.gui.drone.pos
            self.gui.drone.update()
            self.move_timer -= 1
            cur = self.gui.drone.pos

            # --- Target identification: scan after every move ---
            if cur != prev:
                self.handle_action(self.mission.on_move(prev, cur))
                if not self.gui.drone.path:
                    self.handle_action(self.mission.on_arrival(cur))

        # flip() the display to put your work on screen
        pygame.display.flip()
        self.screen_man_t += 1
        # limits FPS to 60
        # dt is delta time in seconds since last frame, used for framerate-
        # independent physics.
        self.dt = self.clock.tick(60) / 1000
        self.move_timer += self.dt * 3

    def run(self):
        self.new_mission()
        while self.running:
            self.update()
        pygame.quit()


if __name__ == "__main__":
    game = Game()
    game.run()