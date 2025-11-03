import pygame
import sys
import random
from pathlib import Path

# 画像フォルダ
LOCAL_ASSETS = Path(__file__).resolve().parent / "assets" / "cards"
FALLBACK = Path(r"C:\Users\やまだ\Desktop\100apps_30days\babanuki_51")
ASSET_DIR = LOCAL_ASSETS if LOCAL_ASSETS.exists() else FALLBACK

SUITS = ["spades", "hearts", "diamonds", "clubs"]
RANKS = ["A"] + [str(n) for n in range(2, 11)] + ["J", "Q", "K"]
RANK_TO_VAL = {r: i for i, r in enumerate(RANKS, start=1)}

# 画面・UI
WIDTH, HEIGHT = 860, 540
FPS = 60
CARD_W, CARD_H = 86, 120
PADDING = 12
TEXT = (30, 30, 30)
HINT = (220, 235, 225)

CPU_Y = 56
CENTER_Y = HEIGHT // 2 - CARD_H // 2
PLAYER_Y = HEIGHT - CARD_H - 56

HAND_MAX = 5

# CPU思考（見つけてから出すまで待つ）
CPU_SCAN_MS = 120
CPU_REACT_BASE_MS = 700
CPU_REACT_JITTER_MS = 250
BLOCKED_AUTO_FLIP_MS = 1200

def load_card_image(suit: str, rank: str) -> pygame.Surface:
    path = ASSET_DIR / f"{suit}_{rank}.png"
    img = pygame.image.load(str(path)).convert_alpha()
    return pygame.transform.smoothscale(img, (CARD_W, CARD_H))

def load_back() -> pygame.Surface:
    cand = ASSET_DIR / "back_dark.png"
    if cand.exists():
        img = pygame.image.load(str(cand)).convert_alpha()
        return pygame.transform.smoothscale(img, (CARD_W, CARD_H))
    img = load_card_image("spades", "A")
    s = pygame.Surface((CARD_W, CARD_H), pygame.SRCALPHA)
    s.fill((255, 255, 255))
    s.blit(img, (0, 0))
    pygame.draw.rect(s, (180, 185, 190), s.get_rect(), 2)
    return s

def make_felt_surface(w, h):
    surf = pygame.Surface((w, h))
    base = (25, 90, 55)
    surf.fill(base)
    rng = random.Random(12345)
    arr = pygame.PixelArray(surf)
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            d = rng.randrange(-6, 7)
            r, g, b = base
            arr[x:x+3, y:y+3] = (max(0, r+d), max(0, g+d), max(0, b+d))
    del arr
    edge = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(edge, (0, 0, 0, 80), edge.get_rect(), border_radius=22, width=10)
    surf.blit(edge, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
    return surf

class Card:
    __slots__ = ("suit", "rank", "val", "img")
    def __init__(self, suit, rank, img):
        self.suit = suit
        self.rank = rank
        self.val = RANK_TO_VAL[rank]
        self.img = img

    def can_stack_on(self, other_val: int) -> bool:
        v1, v2 = self.val, other_val
        if abs(v1 - v2) == 1:
            return True
        if (v1, v2) in [(1, 13), (13, 1)]:
            return True
        if (v1, v2) in [(1, 2), (2, 1)]:
            return True
        return False

def build_deck():
    deck = []
    for s in SUITS:
        for r in RANKS:
            deck.append(Card(s, r, load_card_image(s, r)))
    random.shuffle(deck)
    return deck

class Game:
    def __init__(self, screen, font, small):
        self.screen = screen
        self.font = font
        self.small = small
        self.back_img = load_back()
        self.bg = make_felt_surface(WIDTH, HEIGHT)
        self.state = "title"   # "title" / "playing" / "result"
        self.reset()

    def reset(self):
        # タイトルでは中央も手札も用意しない
        self.deck = build_deck()
        self.player_stock = []
        self.cpu_stock = []
        self.center_stock = []
        self.player_hand = []
        self.cpu_hand = []
        self.center = []
        self.winner = None

        self.cpu_scan_timer = 0
        self.cpu_react_timer = -1
        self.cpu_target = None
        self.block_timer = 0

    def start_play(self):
        self.deck = build_deck()
        self.player_stock = self.deck[:20]
        self.cpu_stock = self.deck[20:40]
        self.center_stock = self.deck[40:]
        self.player_hand, self.cpu_hand = [], []
        self.refill_hands()
        self.center = []
        self.center.append((self.center_stock.pop(), WIDTH//2 - CARD_W - 10, CENTER_Y))
        self.center.append((self.center_stock.pop(), WIDTH//2 + 10, CENTER_Y))
        self.winner = None

        self.cpu_scan_timer = 0
        self.cpu_react_timer = -1
        self.cpu_target = None
        self.block_timer = 0

        self.state = "playing"

    def refill_hands(self):
        while len(self.player_hand) < HAND_MAX and self.player_stock:
            self.player_hand.append(self.player_stock.pop())
        while len(self.cpu_hand) < HAND_MAX and self.cpu_stock:
            self.cpu_hand.append(self.cpu_stock.pop())

    def all_blocked(self):
        left_val = self.center[0][0].val
        right_val = self.center[1][0].val
        for c in self.player_hand:
            if c.can_stack_on(left_val) or c.can_stack_on(right_val):
                return False
        for c in self.cpu_hand:
            if c.can_stack_on(left_val) or c.can_stack_on(right_val):
                return False
        return True

    def flip_center(self):
        if len(self.center_stock) >= 2:
            self.center = []
            self.center.append((self.center_stock.pop(), WIDTH//2 - CARD_W - 10, CENTER_Y))
            self.center.append((self.center_stock.pop(), WIDTH//2 + 10, CENTER_Y))
            self.cpu_react_timer = -1
            self.cpu_target = None

    def try_play_from_hand(self, who: str, hand_idx: int, target_idx: int) -> bool:
        hand = self.player_hand if who == "player" else self.cpu_hand
        if not (0 <= hand_idx < len(hand)):
            return False
        card = hand[hand_idx]
        center_val = self.center[target_idx][0].val
        if not card.can_stack_on(center_val):
            return False
        self.center[target_idx] = (card, self.center[target_idx][1], self.center[target_idx][2])
        del hand[hand_idx]
        self.refill_hands()
        self.check_winner()
        if who == "player":
            self.cpu_react_timer = -1
            self.cpu_target = None
            self.cpu_scan_timer = 0
        return True

    def check_winner(self):
        if not self.player_hand and not self.player_stock:
            self.winner = "YOU"
            self.state = "result"
        if not self.cpu_hand and not self.cpu_stock:
            self.winner = "CPU"
            self.state = "result"

    def draw(self):
        self.screen.blit(self.bg, (0, 0))

        if self.state == "title":
            # 上下に山札の裏だけ表示（中央や手札は出さない）
            self.screen.blit(self.back_img, (PADDING, CPU_Y))
            self.screen.blit(self.back_img, (PADDING, PLAYER_Y))
            self._draw_center_text("SPEED", HEIGHT//2 - 120, (245, 255, 245))
            self._draw_center_text("Press SPACE to start", HEIGHT//2 - 70, HINT)
            self._draw_center_text("R: retry / ESC: quit", HEIGHT//2 - 40, HINT)
            return

        # 盤面表示
        self.screen.blit(self.back_img, (PADDING, CPU_Y))
        for i in range(len(self.cpu_hand)):
            x = 200 + i * (CARD_W + 10)
            self.screen.blit(self.back_img, (x, CPU_Y))

        for c, x, y in self.center:
            self.screen.blit(c.img, (x, y))

        self.screen.blit(self.back_img, (PADDING, PLAYER_Y))
        for i, c in enumerate(self.player_hand):
            x = 200 + i * (CARD_W + 10)
            self.screen.blit(c.img, (x, PLAYER_Y))

        info1 = f"CPU: stock {len(self.cpu_stock):02d}  hand {len(self.cpu_hand)}"
        info2 = f"YOU: stock {len(self.player_stock):02d}  hand {len(self.player_hand)}"
        s1 = self.small.render(info1, True, HINT)
        s2 = self.small.render(info2, True, HINT)
        self.screen.blit(s1, (PADDING, CPU_Y - 22))
        self.screen.blit(s2, (PADDING, PLAYER_Y + CARD_H + 4))

        if self.state == "playing":
            self._draw_center_text("SPACE: flip center   R: retry   ESC: quit", 10, HINT)
        if self.state == "result":
            self._draw_center_text(f"{self.winner} WIN", HEIGHT//2 - 120, (250, 255, 250))
            self._draw_center_text("SPACE: play again   R: retry   ESC: quit", HEIGHT//2 - 80, HINT)

    def _draw_center_text(self, text, y, color=TEXT):
        surf = self.font.render(text, True, color)
        self.screen.blit(surf, (WIDTH//2 - surf.get_width()//2, y))

    def handle_player_click(self, mx, my):
        if self.state != "playing" or self.winner:
            return
        for i, _ in enumerate(self.player_hand):
            x = 200 + i * (CARD_W + 10)
            y = PLAYER_Y
            if pygame.Rect(x, y, CARD_W, CARD_H).collidepoint(mx, my):
                left_val = self.center[0][0].val
                right_val = self.center[1][0].val
                can_left = self.player_hand[i].can_stack_on(left_val)
                can_right = self.player_hand[i].can_stack_on(right_val)
                if not (can_left or can_right):
                    return
                cx_left = self.center[0][1]
                cx_right = self.center[1][1]
                choice = 0 if abs((x - cx_left)) <= abs((x - cx_right)) else 1
                if choice == 0 and not can_left:
                    choice = 1
                if choice == 1 and not can_right:
                    choice = 0
                self.try_play_from_hand("player", i, choice)
                return

    def cpu_update(self, dt_ms):
        if self.state != "playing" or self.winner:
            return

        if self.all_blocked():
            self.block_timer += dt_ms
            if self.block_timer >= BLOCKED_AUTO_FLIP_MS and len(self.center_stock) >= 2:
                self.block_timer = 0
                self.flip_center()
        else:
            self.block_timer = 0

        if self.cpu_react_timer >= 0:
            self.cpu_react_timer -= dt_ms
            if self.cpu_react_timer <= 0 and self.cpu_target:
                idx, target = self.cpu_target
                if 0 <= idx < len(self.cpu_hand):
                    cval = self.center[target][0].val
                    if self.cpu_hand[idx].can_stack_on(cval):
                        if self.try_play_from_hand("cpu", idx, target):
                            self.cpu_target = None
                            self.cpu_react_timer = -1
                            return
                self.cpu_target = None
                self.cpu_react_timer = -1
            return

        self.cpu_scan_timer += dt_ms
        if self.cpu_scan_timer >= CPU_SCAN_MS:
            self.cpu_scan_timer = 0
            left_val = self.center[0][0].val
            right_val = self.center[1][0].val
            candidates = []
            for idx, c in enumerate(self.cpu_hand):
                if c.can_stack_on(left_val):
                    candidates.append((idx, 0))
                if c.can_stack_on(right_val):
                    candidates.append((idx, 1))
            if candidates:
                self.cpu_target = random.choice(candidates)
                self.cpu_react_timer = CPU_REACT_BASE_MS + random.randint(-CPU_REACT_JITTER_MS, CPU_REACT_JITTER_MS)

def main():
    pygame.init()
    pygame.display.set_caption("Speed #54 – skeleton")
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas,dejavusans,arial", 24)
    small = pygame.font.SysFont("consolas,dejavusans,arial", 16)

    game = Game(screen, font, small)

    running = True
    while running:
        dt = clock.tick(FPS)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    running = False
                elif e.key == pygame.K_r:
                    game.reset()
                    game.state = "title"
                elif e.key == pygame.K_SPACE:
                    if game.state == "title":
                        game.start_play()
                    elif game.state == "playing":
                        game.flip_center()
                    elif game.state == "result":
                        game.reset()
                        game.start_play()
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                mx, my = pygame.mouse.get_pos()
                game.handle_player_click(mx, my)

        game.cpu_update(dt)
        game.draw()
        pygame.display.flip()

    pygame.quit()
    sys.exit()

if __name__ == "__main__":
    main()
