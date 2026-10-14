import pygame
import random



pygame.init()
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 1200
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
NUM_TILES_W = 8
NUM_TILES_H = 10
TILE_W = int(SCREEN_WIDTH/NUM_TILES_W)
TILE_H = int(SCREEN_HEIGHT/((NUM_TILES_H+1)*0.5))


clock = pygame.time.Clock()
running = True
dt = 0
P_MAX = TILE_W / 5
P_RATE = (TILE_W * 2)/300
print(P_RATE)
class Tile:
    plus:int = 0
    icon_num:int = 0

    def __init__(self, icon_num=0):
        self.icon_num = icon_num
    def hover(self):
        if self.plus <= P_MAX:
            self.plus += P_RATE
    def check(self):
        if self.plus > 0:
            self.plus -= P_RATE
        else:
            self.plus = 0

player_pos = pygame.Vector2(screen.get_width() / 2, screen.get_height() / 2)

base = pygame.image.load("images/base_tile_p.png").convert_alpha()
base = pygame.transform.scale(base, (TILE_W, TILE_H))
tree = pygame.image.load("images/tree_tile_p.png").convert_alpha()
tree = pygame.transform.scale(tree, (TILE_W, TILE_H))
moun = pygame.image.load("images/mountain_tile_p.png").convert_alpha()
moun = pygame.transform.scale(moun, (TILE_W, TILE_H))


background = pygame.image.load("old/background_test1.jpg").convert()
background = pygame.transform.scale(background, (SCREEN_WIDTH,SCREEN_HEIGHT))

player_y = 0

tiles = [[Tile(random.randint(1,5)) for j in range(NUM_TILES_W)] for i in range(NUM_TILES_H)]
# print(tiles)

screen_man_t = 0
while running:
    # poll for events
    # pygame.QUIT event means the user clicked X to close your window
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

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
            else:
                
                screen.blit(base, (j*(TILE_W), i*(TILE_H/2)-t.plus))

    # pygame.draw.circle(screen, "red", player_pos, pow(30, player_pos.y/500))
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