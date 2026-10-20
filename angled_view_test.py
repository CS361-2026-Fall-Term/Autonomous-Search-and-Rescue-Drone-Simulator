import pygame
import random




pygame.init()
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
NUM_TILES_W = 10
NUM_TILES_H = 8
TILE_W = int(SCREEN_WIDTH/NUM_TILES_W)
TILE_H = int(SCREEN_HEIGHT/((NUM_TILES_H+1)*0.5))


clock = pygame.time.Clock()
running = True
dt = 0
P_MAX = TILE_W / 5
P_RATE = (TILE_W * 2)/300
print(P_RATE)

class Drone:
    pos = None
    texture = None
    def __init__(self, x, y, t):
        self.pos = (x,y)
        self.texture = t

"""
class InputButton:
    pos = (SCREEN_WIDTH / 18, SCREEN_HEIGHT - SCREEN_HEIGHT / 6)
"""
        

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


player_pos = pygame.Vector2(screen.get_width() / 2, screen.get_height() / 2)

base = pygame.image.load("images/base_tile_p.png").convert_alpha()
base = pygame.transform.scale(base, (TILE_W, TILE_H))
tree = pygame.image.load("images/tree_tile_p.png").convert_alpha()
tree = pygame.transform.scale(tree, (TILE_W, TILE_H))
moun = pygame.image.load("images/mountain_tile_p.png").convert_alpha()
moun_b = pygame.transform.scale(moun, (TILE_W*2, TILE_H*2))
moun = pygame.transform.scale(moun, (TILE_W, TILE_H))

coords = pygame.image.load("images/coordinates.png").convert_alpha()
coords = pygame.transform.scale(coords, (SCREEN_WIDTH / 6, SCREEN_HEIGHT / 12))
coords_rect = coords.get_rect(center = (SCREEN_HEIGHT / 12, SCREEN_HEIGHT - SCREEN_HEIGHT / 24))


background = pygame.image.load("images/background.jpg").convert()
background = pygame.transform.scale(background, (SCREEN_WIDTH,SCREEN_HEIGHT))

player_y = 0

HEIGHTS = [[5,5,4,3,2,1,0,0,1,2],
           [5,4,3,3,2,1,1,1,2,2],
           [4,4,3,2,1,1,1,1,2,3],
           [3,3,3,2,1,1,1,2,3,3],
           [3,3,2,1,1,1,1,2,3,4],
           [3,2,2,1,1,1,1,2,3,3],
           [3,2,2,1,1,1,1,2,2,3],
           [2,2,2,1,1,1,1,2,3,3]]

TILE_M =[[0,1,1,1,1,2,3,4,1,1],
        [0,0,1,1,0,2,4,4,1,1],
        [0,0,0,1,2,3,4,2,1,1],
        [0,1,0,2,2,4,4,2,0,1],
        [0,1,1,1,3,4,1,1,0,1],
        [1,1,1,2,4,4,1,2,0,0],
        [0,1,1,1,2,2,1,1,0,0],
        [1,1,1,0,2,0,1,1,1,0]]
REFS = [(0,6),(2,5),(4,4)]

tiles = [[Tile((5-HEIGHTS[i][j]) * TILE_H*0.04,TILE_M[i][j]) for j in range(NUM_TILES_W)] for i in range(NUM_TILES_H)]
# print(tiles)


for i in REFS:
    t = tiles[i[0]][i[1]]
    tiles[i[0]][i[1]+1].ref = t
    tiles[i[0]+1][i[1]+1].ref = t
    tiles[i[0]+1][i[1]].ref = t

screen_man_t = 0
while running:
    # poll for events
    # pygame.QUIT event means the user clicked X to close your window
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.MOUSEBUTTONDOWN: # might needa move this further down
            if coords_rect.collidepoint(event.pos):
                print("Working...")

    # fill the screen with a color to wipe away anything from last frame
    screen.blit(background, (0, 0))
    
    mouse_pos = pygame.mouse.get_pos()
    mouse_tile = [int(mouse_pos[0]/TILE_W), int(mouse_pos[1]/(TILE_H/2))]
    # print(mouse_pos)
    # print(mouse_tile)
    # print(dt)
    for i in range(NUM_TILES_H):
        for j in range(NUM_TILES_W):
            t = tiles[i][j]
            if j == mouse_tile[0] and i == mouse_tile[1]:
                t.hover()
            else:
                t.check()
            if t.icon_num == 1:  
                screen.blit(tree, (j*(TILE_W), i*(TILE_H/2)-t.plus))
            elif t.icon_num == 2: 
                screen.blit(moun, (j*(TILE_W), i*(TILE_H/2)-t.plus))
            elif t.icon_num == 0:
                
                screen.blit(base, (j*(TILE_W), i*(TILE_H/2)-t.plus))
            elif t.icon_num == 3:
                screen.blit(moun_b, (j*(TILE_W), ((i*(TILE_H/2)-(TILE_H/4)-t.plus))))
    # pygame.draw.circle(screen, "red", player_pos, pow(30, player_pos.y/500))

    screen.blit(coords, (0, SCREEN_HEIGHT - SCREEN_HEIGHT / 12))

    keys = pygame.key.get_pressed()
    # if keys[pygame.K_w]:
    #     player_pos.y -= pow(300 * dt, player_pos.y/400)
    # if keys[pygame.K_s]:
    #     player_pos.y += pow(300 * dt, player_pos.y/400)
    # if keys[pygame.K_a]:
    #     player_pos.x -= pow(300 * dt, player_pos.y/400)
    # if keys[pygame.K_d]:
    #     player_pos.x += pow(300 * dt, player_pos.y/400)
    # print(player_pos)
    if keys[pygame.K_SPACE] and screen_man_t > 10:
        tiles = [[Tile(random.randint(1,5)) for j in range(NUM_TILES_W)] for i in range(NUM_TILES_H)]
        screen_man_t = 0


    # flip() the display to put your work on screen
    pygame.display.flip()
    screen_man_t += 1
    # limits FPS to 60
    # dt is delta time in seconds since last frame, used for framerate-
    # independent physics.
    # print(screen_man_t)
    dt = clock.tick(60) / 1000

pygame.quit()