import pygame
import random
from rover import Rover
from grid import Grid

pygame.init()
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
NUM_TILES_W = 20
NUM_TILES_H = 16
TILE_W = int(SCREEN_WIDTH/NUM_TILES_W)
TILE_H = int(SCREEN_HEIGHT/((NUM_TILES_H+1)*0.5))

P_MAX = TILE_W / 5
P_RATE = (TILE_W * 2)/300

rover_path = [(0,0)]
class Drone:
    pos = None
    texture = None
    path = []
    def __init__(self, x, y, t):
        self.pos = (x,y)
        self.texture = t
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
        self.player_pos = pygame.Vector2(self.screen.get_width() / 2, self.screen.get_height() / 2)
        self.player_y = 0

        self.gui = GUI(self.screen)
        self.tile_map = TileMap(self.screen)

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
            self.screen_man_t = 0

    def draw(self):
        self.gui.draw_background()
        self.tile_map.update_and_draw(pygame.mouse.get_pos())
        self.gui.draw_overlay()

    def run(self,grid):
        i = 0
        while self.running:
            r = self.handle_events()
            if r:
                rover = Rover(grid, self.gui.drone.pos, r, 100)
                result = rover.run()
                print('destination selected: ', r)
                print('pathfinding')
                messages = {
                        'success':     f"Goal reached! Steps: {len(rover.history)}  Replans: {rover.replans}",
                        'unreachable': "Goal is unreachable on this map. Try a different destination.",
                        'stuck':       f"Rover got stuck. Steps: {len(rover.history)}  Replans: {rover.replans}",
                }
                print(messages[result])
                if result == 'success':
                    rover.history.append(rover.path[0])
                    self.gui.drone.path = rover.history
                
            self.draw()
            self.handle_keys()
            if i > 1:
                self.gui.drone.update()
                i -= 1
            # flip() the display to put your work on screen
            pygame.display.flip()
            self.screen_man_t += 1
            # limits FPS to 60
            # dt is delta time in seconds since last frame, used for framerate-
            # independent physics.
            
            self.dt = self.clock.tick(60) / 1000
            i += self.dt * 3

            


if __name__ == "__main__":
    grid = Grid(NUM_TILES_W, NUM_TILES_H, 0)
    game = Game()
    for i in range(NUM_TILES_H):
        for j in range(NUM_TILES_W):
            if game.tile_map.tiles[i][j].icon_num == 2:
                grid.grid[i][j] = 1
    game.run(grid)