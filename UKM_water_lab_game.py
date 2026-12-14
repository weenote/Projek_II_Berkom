"""
UKM_water_lab_game.py
Educational water-quality lab simulation (pygame only).

Layout: 1366x768 window
  - Left viewport  (0..1000)    : lab background (assets/images/lab/lab_room.png) + player
  - Right panel    (1000..1366) : live parameter table + decision buttons

Calibration: semua parameter game & hitbox berada di bagian atas file ini.
Tekan F1 di dalam game untuk melihat overlay hitbox serta koordinat mouse & pemain.

Struktur proyek:
  - UKM_water_lab_game.py         : entry point utama game & logika laboratorium
  - modals/                   : modul minigame stasiun (titration, spectro, microbio, sensor, optic)
  - assets/images/ui/         : skin panel & tombol UI
  - assets/images/lab/        : ruangan lab, meja, wastafel, dan sprite sheet karakter
  - assets/images/minigames/  : seluruh sprite alat & bahan minigame stasiun
  - assets/fonts/             : font Pixelify Sans (Regular & Bold)
"""

import math
import os
import random
import sys

import pygame

# ============================================================================
# PENGATURAN GAME 
# ============================================================================

# --- 1. Jendela & Performa --------------------------------------------------
WIN_W, WIN_H = 1366, 768
VIEW_W = 1000
PANEL_X = 1000
PANEL_W = 366
FPS = 60

# --- 2. Karakter (Player) ---------------------------------------------------
PLAYER_SPEED = 180.0          # kecepatan jalan karakter (piksel / detik)
PLAYER_ACCEL = 1600.0         # akselerasi jalan (px/dtk^2 — responsif ~0,11 dtk)
PLAYER_DECEL = 2000.0         # deselerasi saat berhenti (px/dtk^2 — tegas ~0,09 dtk, tidak licin)
WALK_STOP_GRACE = 0.06        # jeda toleransi (dtk) agar ketukan arah cepat tidak snap ke frame 0
PLAYER_SPAWN_POS = (240, 440) # posisi awal karakter saat mulai game (x, y)
SPRITE_SCALE = 1.0            # ukuran karakter (1.0 = asli, 0.8 = kecil, 1.2 = besar)
ANIM_SPEED = 0.125            # detik per frame animasi jalan (~0,75 dtk/siklus 6 frame)
FEET_HEIGHT = 14              # tinggi hitbox kaki untuk tabrakan (px)
SPRITE_GRID = (11, 5)         # (kolom, baris): kol 0 = diam, kol 1..10 = jalan, baris 4 = emote diam
SPRITE_ROWS = ["down", "left", "right", "up", "idle"]
SPRITE_FALLBACK_SIZE = (37, 64)
IDLE_FRAME = 0
WALK_FRAMES = [3, 4, 2, 5, 6, 8]
WALK_FRAMES_BY_DIR = {
    "down": [3, 4, 2, 5, 6, 8],
    "left": [2, 9, 8, 10, 3, 4],
    "right": [3, 4, 2, 5, 6, 8],
    "up": [5, 4, 8, 1, 2],
}
IDLE_EMOTE_ROW = "idle"       # nama baris pose emote diam di SPRITE_ROWS
IDLE_EMOTE_DIRECTIONS = ("down",)  # arah hadap yang memicu siklus emote diam
IDLE_EMOTE_FRAMES = [2, 6, 3, 7, 5, 4, 1]  # urutan pose emote (kacamata, clipboard, jam, berpikir, pinggang, lipat tangan, saku)
IDLE_EMOTE_DELAY = 2.5        # jeda diam (detik) sebelum mulai pose emote
IDLE_EMOTE_DURATION = 5     # durasi tiap pose emote tampil (detik)
IDLE_EMOTE_REST = 0.6         # jeda singkat kembali ke pose netral antar emote (detik)

# --- 3. Stopwatch, Skor & Alur Permainan ------------------------------------
STOPWATCH_BONUS_PAR = 180.0   # target waktu (detik) untuk bonus kecepatan (mis. 180 = 03:00)

SCORE_BASE_POINTS = 10        # poin dasar tiap klasifikasi benar
SCORE_STREAK_STEP = 2         # tambahan poin per jawaban benar beruntun
SCORE_STREAK_CAP = 5          # batas maksimum pengali beruntun
SCORE_TIME_BONUS_STEP = 20    # +1 poin bonus waktu per kelipatan detik lebih cepat dari target

MODAL_CLOSE_DELAY = 0.9       # jeda (detik) sebelum modal yang selesai tertutup otomatis
FEEDBACK_DURATION = 6.0       # durasi (detik) pesan feedback tampil

# --- 4. Skenario & Parameter Kasus Uji (Baku Mutu) -------------------------
# Daftar skenario sumber sampel air: (Nama Sumber Sampel, Apakah Layak/Aman)
#   - True  (Layak Minum): seluruh 14 parameter diacak di dalam batas aman
#     baku mutu (maks 80% batas atas, 0 CFU mikroba, dan "Tidak berbau").
#   - False (Tercemar)   : parameter diacak di seluruh rentang generator (min, max)
#     di bawah serta berstatus "Berbau", dengan minimal 1 parameter melebihi batas.
SCENARIOS = [
    ("Air Mata Air Bersih", True),              # Sumber alami terlindungi: jernih, bebas mikroba/logam, aman diminum
    ("Limpasan Limbah Pertanian", False),       # Air terpapar pupuk/organik & bakteri: berisiko nitrat/nitrit/coliform tinggi
    ("Kontaminasi Logam Berat Industri", False),# Air buangan industri: berisiko mengandung Cr6+, Fe, Mn, atau TDS berlebih
    ("Air Sungai Keruh", False),                # Air permukaan tercemar: berisiko kekeruhan, warna, bau, & cemaran biologis
    ("Air Sumur Olahan", True),                 # Air tanah yang telah disaring/disterilkan: seluruh parameter memenuhi baku mutu
]

# Parameter kualitas air (Baku Mutu):
# kind: "max" -> value <= limit ; "range" -> lo <= value <= hi ; "zero" -> == 0 ; "odor" -> kategorikal
PARAMETERS = [
    # key, station, display name, unit, kind, limit / (lo, hi), generator (min, max)
    ("zat_organik", "T1", "Zat Organik (KMnO4)", "mg/L", "max", 10.0, (2.0, 16.0)),
    ("nitrat", "T2L", "Nitrat (NO3)", "mg/L", "max", 20.0, (1.0, 35.0)),
    ("nitrit", "T2L", "Nitrit (NO2)", "mg/L", "max", 3.0, (0.0, 6.0)),
    ("kromium6", "T2L", "Kromium VI (Cr6+)", "mg/L", "max", 0.01, (0.0, 0.08)),
    ("besi", "T2L", "Besi Terlarut (Fe)", "mg/L", "max", 0.2, (0.0, 0.9)),
    ("mangan", "T2L", "Mangan Terlarut (Mn)", "mg/L", "max", 0.1, (0.0, 0.4)),
    ("ecoli", "T2R", "Escherichia coli", "CFU/100 mL", "zero", 0, (0, 40)),
    ("coliform", "T2R", "Total Coliform", "CFU/100 mL", "zero", 0, (0, 200)),
    ("suhu", "T3L", "Suhu", "C", "range", (22.0, 30.0), (19.0, 33.0)),
    ("TDS", "T3L", "Padatan Terlarut (TDS)", "mg/L", "max", 300, (80, 600)),
    ("pH", "T3L", "pH", "-", "range", (6.5, 8.5), (5.8, 9.2)),
    ("kekeruhan", "T3R", "Kekeruhan", "NTU", "max", 3.0, (0.2, 9.0)),
    ("warna", "T3R", "Warna", "TCU", "max", 10, (0, 30)),
    ("bau", "T3R", "Bau", "-", "odor", "Tidak berbau", None),
]
PARAM_BY_KEY = {p[0]: p for p in PARAMETERS}
STATION_LABELS = {
    "T1": "Meja 1 - Titrasi",
    "T2L": "Meja 2 Kiri - Logam & Kimia",
    "T2R": "Meja 2 Kanan - Mikrobiologi",
    "T3L": "Meja 3 Kiri - Sensor Digital",
    "T3R": "Meja 3 Kanan - Optik & Organoleptik",
}

# --- 5. Pengaturan Minigame -------------------------------------------------
# Meja 1: Titrasi Zat Organik
BURETTE_SCALE = 0.32              # skala gambar buret & labu Erlenmeyer
TITRANT_MAX_ML = 14.0             # volume maksimum titran yang bisa ditambahkan (mL)
TITRATION_DRIP_ML = 0.2           # volume per 1 tetes titran (mL)
TITRATION_TARGET_RANGE = (8.2, 8.8)  # rentang acak titik akhir titrasi (mL)
TITRATION_HOLD_DELAY = 0.45       # jeda tahan klik sebelum tuang otomatis aktif (detik)
TITRATION_POUR_STEP = 0.15        # jeda antar tetes saat tombol ditahan (detik)
TITRATION_ENDPOINT_LOW = 0.25     # batas bawah toleransi titik akhir (target - val)
TITRATION_ENDPOINT_HIGH = 0.35    # batas atas toleransi titik akhir (target + val)
TUBE_OFFSET_X = 126               # posisi tabung terhadap labu (sumbu x)
FLASK_TOP_Y = 795                 # posisi atas labu (sumbu y) di bawah ujung buret
TUBE_LIQ_TOP = 48                 # ujung atas cairan titran di tabung
TUBE_LIQ_BOTTOM = 648             # ujung bawah kolom cairan (tepat di atas kran)
FLASK_MENISCUS_Y = 238            # batas permukaan cairan di water_flask.png

# Meja 2 Kiri: Spektrofotometer UV-Vis
SPECTRO_WL_MIN = 400              # panjang gelombang minimum (nm)
SPECTRO_WL_MAX = 600              # panjang gelombang maksimum (nm)
SPECTRO_WL_STEP = 5               # langkah tombol - / + panjang gelombang (nm)
SPECTRO_INSERT_TIME = 0.45        # durasi animasi memasukkan kuvet (detik)
SPECTRO_SCAN_TIME = 0.65          # durasi proses scan UV-Vis (detik)

# Meja 2 Kanan: Mikrobiologi
MICROBIO_INCUBATE_TIME = 3.5      # durasi animasi inkubator 0 -> 24 jam (detik)
MICROBIO_SPREAD_TARGET_CELLS = 20 # jumlah area unik gosokan untuk mencapai 100%
MICROBIO_MAX_COLONIES = 85        # jumlah maksimum titik koloni yang digambar per cawan

# Meja 3 Kiri: Sensor Digital (Suhu, TDS, pH)
SENSOR_STABILIZE_TIME = 1.8       # durasi fluktuasi kalibrasi hingga stabil (detik)

# Meja 3 Kanan: Optik & Organoleptik
OPTIC_TCU_TOLERANCE = 2           # toleransi kecocokan warna Nessler (± TCU)
OPTIC_INSERT_TIME = 0.45          # durasi animasi memasukkan vial turbidimeter (detik)
OPTIC_SCAN_TIME = 0.65            # durasi scan turbidimeter (detik)
OPTIC_WAFT_STEP = 0.26            # progres deteksi bau per 1x klik kibas (0..1)
OPTIC_WAFT_HOLD_RATE = 0.65       # kecepatan progres deteksi bau saat tombol ditahan (/detik)

# --- 6. Folder Aset (PNG & Font) --------------------------------------------
ASSET_DIR = os.path.dirname(os.path.abspath(__file__))
ASSET_FOLDER = os.path.join(ASSET_DIR, "assets")
IMAGES_DIR = os.path.join(ASSET_FOLDER, "images")
IMAGES_UI_DIR = os.path.join(IMAGES_DIR, "ui")
IMAGES_LAB_DIR = os.path.join(IMAGES_DIR, "lab")
IMAGES_MINIGAMES_DIR = os.path.join(IMAGES_DIR, "minigames")
FONTS_DIR = os.path.join(ASSET_FOLDER, "fonts")

BG_PATH = os.path.join(IMAGES_LAB_DIR, "lab_room.png")
BG_FALLBACK_PATH = os.path.join(ASSET_DIR, "lab_background.png")
SPRITE_SHEET_PATH = os.path.join(IMAGES_LAB_DIR, "character_sheet.png")

FONT_REGULAR = os.path.join(FONTS_DIR, "PixelifySans-Regular.ttf")
FONT_BOLD = os.path.join(FONTS_DIR, "PixelifySans-Bold.ttf")
FONT_SIZE_TINY = 14    # tulisan kecil di panel kanan
FONT_SIZE_SMALL = 16   # tombol dan teks umum
FONT_SIZE_MID = 18     # prompt "Press [E]"
FONT_SIZE_BIG = 24     # judul

# --- 7. Skin UI & Tata Letak Ruangan / Hitbox -------------------------------
PANEL_BORDER = (12, 90, 12, 12)   # (kiri, atas, kanan, bawah) sudut panel tidak di-stretch
BUTTON_BORDER = (14, 14, 14, 14)  # sudut skin tombol yang tidak di-stretch

# Batas lantai yang bisa diinjak mengikuti bentuk ruangan (dinding kiri miring
# dan dinding belakang lurus sesuai assets/images/lab/lab_room.png).
FLOOR_TOP_Y = 238
FLOOR_BOTTOM_Y = 764
FLOOR_RIGHT_X = VIEW_W - 4
LEFT_WALL_TOP = (176, 238)    # sudut pertemuan dinding kiri miring & tembok atas
LEFT_WALL_BOT = (0, 650)      # titik dinding miring menyentuh tepi kiri layar
WALKABLE_POLYGON = [
    LEFT_WALL_TOP,
    (FLOOR_RIGHT_X, FLOOR_TOP_Y),
    (FLOOR_RIGHT_X, FLOOR_BOTTOM_Y),
    (0, FLOOR_BOTTOM_Y),
    LEFT_WALL_BOT,
]

# Susunan meja & wastafel di ruangan lab:
TABLE_FRONT_W = 296   # lebar seragam antar kaki depan tiap meja (px)
TABLE_DESK_H = 100    # tinggi seragam badan meja dari tepi belakang ke bawah kaki (px)

# (asset_file, station_id, front_left_x, bottom_y, sort_y, mode)
LAB_PROP_SPECS = [
    ("sink.png",            "SINK",          148, 246, 268, "sink"),
    ("table_top_left.png",  "TABLE_3_LEFT",  384, 298, 296, "table"),
    ("table_top_right.png", "TABLE_3_RIGHT", 678, 298, 296, "table"),
    ("table_mid_left.png",  "TABLE_2_LEFT",  330, 487, 484, "table"),
    ("table_mid_right.png", "TABLE_2_RIGHT", 624, 485, 484, "table"),
    ("table_bot_left.png",  "TABLE_1",       292, 674, 672, "table"),
    ("table_bot_right.png", None,            586, 674, 672, "table"),
]

# Collision hitbox benda solid (alas meja, wastafel, tempat sampah).
TABLE_1_RECT = pygame.Rect(292, 600, 296, 72)        # meja bawah kiri (titrasi)
TABLE_1B_RECT = pygame.Rect(588, 600, 308, 72)       # meja bawah kanan (dekorasi/alat)
TABLE_2_LEFT_RECT = pygame.Rect(330, 412, 296, 72)   # meja tengah kiri (logam & kimia)
TABLE_2_RIGHT_RECT = pygame.Rect(626, 412, 308, 72)  # meja tengah kanan (mikrobiologi)
TABLE_3_LEFT_RECT = pygame.Rect(384, 238, 296, 60)   # meja atas kiri (sensor digital)
TABLE_3_RIGHT_RECT = pygame.Rect(680, 238, 316, 60)  # meja atas kanan (optik & organoleptik)
SINK_RECT = pygame.Rect(138, 224, 76, 50)            # wastafel kiri atas (solid hingga lantai depan)
TRASH_RECT = pygame.Rect(214, 224, 46, 40)           # tempat sampah di sebelah wastafel
TABLE_COLLISION_RECTS = [
    TABLE_1_RECT, TABLE_1B_RECT, TABLE_2_LEFT_RECT, TABLE_2_RIGHT_RECT,
    TABLE_3_LEFT_RECT, TABLE_3_RIGHT_RECT, SINK_RECT, TRASH_RECT,
]

STATION_RECTS = {
    "TABLE_1": TABLE_1_RECT,
    "TABLE_2_LEFT": TABLE_2_LEFT_RECT,
    "TABLE_2_RIGHT": TABLE_2_RIGHT_RECT,
    "TABLE_3_LEFT": TABLE_3_LEFT_RECT,
    "TABLE_3_RIGHT": TABLE_3_RIGHT_RECT,
    "SINK": SINK_RECT,
}

# Zona pemicu interaksi di sekeliling masing-masing meja stasiun & wastafel
INTERACT_TABLE_1 = TABLE_1_RECT.inflate(36, 70)
INTERACT_TABLE_2_LEFT = TABLE_2_LEFT_RECT.inflate(20, 70)
INTERACT_TABLE_2_RIGHT = TABLE_2_RIGHT_RECT.inflate(20, 70)
INTERACT_TABLE_3_LEFT = pygame.Rect(354, 238, 336, 102)
INTERACT_TABLE_3_RIGHT = pygame.Rect(670, 238, 326, 102)
INTERACT_SINK = pygame.Rect(114, 238, 128, 76)
INTERACT_ZONES = [
    ("TABLE_1", INTERACT_TABLE_1),
    ("TABLE_2_LEFT", INTERACT_TABLE_2_LEFT),
    ("TABLE_2_RIGHT", INTERACT_TABLE_2_RIGHT),
    ("TABLE_3_LEFT", INTERACT_TABLE_3_LEFT),
    ("TABLE_3_RIGHT", INTERACT_TABLE_3_RIGHT),
    ("SINK", INTERACT_SINK),
]

# ----------------------------------------------------------------------------
# Colors
# ----------------------------------------------------------------------------
C_PANEL = (38, 46, 56)
C_PANEL_LINE = (70, 84, 100)
C_TEXT = (230, 236, 242)
C_MUTED = (130, 140, 150)
C_OK = (110, 210, 130)
C_BAD = (235, 90, 80)
C_WARN = (240, 180, 60)
C_BTN = (60, 110, 150)
C_BTN_OFF = (60, 66, 74)
C_DEBUG_FLOOR = (60, 120, 255)
C_DEBUG_TABLE = (255, 60, 60)
C_DEBUG_ZONE = (60, 255, 90)
C_ROW_ALT = (44, 53, 64)
C_ACCENT = (120, 190, 235)
C_DARK_TEXT = (30, 36, 44)

def is_in_standard(key, value):
    p = PARAM_BY_KEY[key]
    kind, limit = p[4], p[5]
    if kind == "max":
        return value <= limit
    if kind == "zero":
        return value == 0
    if kind == "range":
        return limit[0] <= value <= limit[1]
    if kind == "odor":
        return value == "Tidak berbau"
    return True


def format_value(key, value):
    if value is None:
        return "Belum diuji"
    if isinstance(value, str):
        return value
    if PARAM_BY_KEY[key][4] == "zero":
        return f"{int(value)}"
    if key in ("ecoli", "coliform", "TDS", "warna"):
        return f"{value:.0f}"
    if key == "kromium6":
        return f"{value:.3f}"
    return f"{value:.2f}"


def limit_text(key):
    """Teks baku mutu singkat untuk ditampilkan di panel."""
    p = PARAM_BY_KEY[key]
    kind, limit = p[4], p[5]
    if kind == "max":
        return f"maks {limit:g}"
    if kind == "zero":
        return "0"
    if kind == "range":
        return f"{limit[0]:g}-{limit[1]:g}"
    if kind == "odor":
        return "tdk bau"
    return ""


def keys_for_station(station):
    return [p[0] for p in PARAMETERS if p[1] == station]


STATION_CODE = {
    "TABLE_1": "T1",
    "TABLE_2_LEFT": "T2L",
    "TABLE_2_RIGHT": "T2R",
    "TABLE_3_LEFT": "T3L",
    "TABLE_3_RIGHT": "T3R",
}


def format_time(seconds):
    """Format detik menjadi MM:SS."""
    sec = max(0, int(math.ceil(seconds)))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def wrap_text(font, text, width):
    """Pecah teks menjadi beberapa baris agar muat dalam lebar tertentu."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if font.size(test)[0] <= width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


_OVERLAY_CACHE = {}


def get_overlay(alpha):
    """Overlay gelap layar penuh (di-cache, tidak dibuat ulang tiap frame)."""
    if alpha not in _OVERLAY_CACHE:
        ov = pygame.Surface((WIN_W, WIN_H), pygame.SRCALPHA)
        ov.fill((0, 0, 0, alpha))
        _OVERLAY_CACHE[alpha] = ov
    return _OVERLAY_CACHE[alpha]


class WaterSample:
    """Holds the hidden true values for one sample and the measured results."""

    def __init__(self, name, safe_intended):
        self.name = name
        self.true_values = {}
        self.measured = {p[0]: None for p in PARAMETERS}
        self._generate(safe_intended)

    def _generate(self, safe_intended):
        for key, _, _, _, kind, limit, gen in PARAMETERS:
            if kind == "odor":
                self.true_values[key] = "Tidak berbau" if safe_intended else "Berbau"
                continue
            lo, hi = gen
            if safe_intended:
                if kind == "range":
                    v = random.uniform(limit[0] + 0.2, limit[1] - 0.2)
                elif kind == "zero":
                    v = 0
                else:
                    v = random.uniform(lo, limit * 0.8)
            else:
                v = random.uniform(lo, hi)
            if kind == "zero":
                v = int(round(v)) if not safe_intended else 0
            elif key in ("ecoli", "coliform", "TDS", "warna"):
                v = round(v)
            else:
                v = round(v, 3)
            self.true_values[key] = v
        # Guarantee a contaminated sample has at least one out-of-spec value.
        if not safe_intended and all(
            is_in_standard(k, v) for k, v in self.true_values.items()
        ):
            self.true_values["nitrat"] = 28.5

    def is_truly_safe(self):
        return all(is_in_standard(k, v) for k, v in self.true_values.items())

    def out_of_spec_keys(self):
        return [k for k, v in self.measured.items()
                if v is not None and not is_in_standard(k, v)]

    def record(self, key):
        self.measured[key] = self.true_values[key]

    def all_tested(self):
        return all(v is not None for v in self.measured.values())


# ----------------------------------------------------------------------------
# Asset loading & drawing helpers
# ----------------------------------------------------------------------------
ASSETS = {}
_PANEL_CACHE = {}
_BUTTON_CACHE = {}


def load_assets():
    """Muat aset UI PNG dari assets/images/ui/. Yang tidak ada akan dilewati."""
    def _load(folder, name):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            try:
                return pygame.image.load(path).convert_alpha()
            except pygame.error as exc:
                print("Gagal memuat", name, exc)
        return None

    panel = _load(IMAGES_UI_DIR, "ui_box.png")
    if panel is not None:
        ASSETS["panel"] = panel
    button = _load(IMAGES_UI_DIR, "button_skin.png")
    if button is not None:
        ASSETS["button"] = button


OUTLINE_PAD = 4


def _build_outline_from_mask(mask, color=(255, 226, 85), glow=(255, 200, 60, 110)):
    """Buat outline pixel-accurate yang mengikuti siluet mask menggunakan pygame.mask."""
    w, h = mask.get_size()
    pad = OUTLINE_PAD
    out = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    glow_sil = mask.to_surface(setcolor=glow, unsetcolor=(0, 0, 0, 0))
    core_sil = mask.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    # Lapisan luar lembut (radius 3..4 px)
    for dx, dy in ((-4, 0), (4, 0), (0, -4), (0, 4), (-3, -3), (3, -3), (-3, 3), (3, 3)):
        out.blit(glow_sil, (pad + dx, pad + dy))
    # Garis outline tegas (radius 2 px di sekeliling tepi sprite)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            if dx * dx + dy * dy <= 5:
                out.blit(core_sil, (pad + dx, pad + dy))
    # Hapus bagian dalam siluet supaya hanya menyisakan garis luar di tepi meja/alat
    inner = mask.to_surface(setcolor=(0, 0, 0, 255), unsetcolor=(0, 0, 0, 0))
    out.blit(inner, (pad, pad), special_flags=pygame.BLEND_RGBA_SUB)
    return out


class LabProp:
    """Objek ruangan (meja / wastafel) dengan sprite transparan, depth sort_y, dan outline interaksi."""

    def __init__(self, image, station, x, bottom_y, sort_y):
        self.image = image
        self.station = station
        self.x = int(x)
        self.y = int(bottom_y - image.get_height())
        self.bottom_y = int(bottom_y)
        self.sort_y = int(sort_y)
        self.rect = pygame.Rect(self.x, self.y, image.get_width(), image.get_height())
        self.outline = None


def _measure_table_frame(raw):
    """Ukur batas kaki depan (xl, xr) dan tepi belakang permukaan meja (back_y)
    agar seluruh 6 meja diskalakan ke ukuran badan meja yang benar-benar seragam."""
    w, h = raw.get_size()
    bot_xs = [x for x in range(w) if raw.get_at((x, max(0, h - 6))).a > 128]
    xl, xr = (min(bot_xs), max(bot_xs)) if bot_xs else (0, w - 1)
    right_ys = [y for y in range(h) if raw.get_at((max(0, w - 6), y)).a > 128]
    back_y = min(right_ys) if right_ys else 0
    return xl, xr - xl + 1, max(1, h - 1 - back_y)


def load_lab_props():
    """Muat seluruh sprite meja & wastafel sesuai LAB_PROP_SPECS."""
    props = []
    for filename, station, pos_x, bottom_y, sort_y, mode in LAB_PROP_SPECS:
        path = os.path.join(IMAGES_LAB_DIR, filename)
        if not os.path.exists(path):
            continue
        try:
            raw = pygame.image.load(path).convert_alpha()
        except pygame.error as exc:
            print("Gagal memuat prop", filename, exc)
            continue
        rw, rh = raw.get_size()
        if mode == "table":
            xl, front_w, desk_h = _measure_table_frame(raw)
            sx = TABLE_FRONT_W / front_w
            sy = TABLE_DESK_H / desk_h
            size = (max(1, round(rw * sx)), max(1, round(rh * sy)))
            # Geser x supaya kaki depan kiri meja tepat di pos_x
            draw_x = round(pos_x - xl * sx)
        else:
            target_w = 66
            s = target_w / rw
            size = (target_w, max(1, round(rh * s)))
            draw_x = pos_x
        img = pygame.transform.smoothscale(raw, size)
        props.append(LabProp(img, station, draw_x, bottom_y, sort_y))

    # Bangun outline dari siluet TAMPAK masing-masing stasiun (memotong area yang
    # tertutup meja di sebelahnya) agar outline utuh di atas meja tanpa ketimpa.
    masks = [pygame.mask.from_surface(p.image, 120) for p in props]
    for i, p in enumerate(props):
        if not p.station:
            continue
        vis = masks[i].copy()
        for j in range(i + 1, len(props)):
            other = props[j]
            if other.sort_y == p.sort_y and p.rect.colliderect(other.rect):
                vis.erase(masks[j], (other.x - p.x, other.y - p.y))
        # Simpan hanya komponen utama terbesar agar potongan kecil kaki belakang
        # yang mengintip di balik celah kaki meja sebelah ikut dibersihkan.
        vis = vis.connected_component()
        p.outline = _build_outline_from_mask(vis)
    return props


def nine_slice(src, size, border):
    """Skala gambar ke ukuran baru sambil menjaga sudut dan tepi tetap tajam."""
    l, t, r, b = border
    W, H = size
    sw, sh = src.get_size()
    out = pygame.Surface((W, H), pygame.SRCALPHA)
    sx = [0, l, sw - r, sw]
    sy = [0, t, sh - b, sh]
    dx = [0, l, W - r, W]
    dy = [0, t, H - b, H]
    for i in range(3):
        for j in range(3):
            srect = pygame.Rect(sx[i], sy[j], sx[i + 1] - sx[i], sy[j + 1] - sy[j])
            drect = pygame.Rect(dx[i], dy[j], dx[i + 1] - dx[i], dy[j + 1] - dy[j])
            if srect.w <= 0 or srect.h <= 0 or drect.w <= 0 or drect.h <= 0:
                continue
            piece = src.subsurface(srect)
            if drect.size != srect.size:
                piece = pygame.transform.smoothscale(piece, drect.size)
            out.blit(piece, drect)
    return out


def get_panel(size):
    if size not in _PANEL_CACHE:
        _PANEL_CACHE[size] = nine_slice(ASSETS["panel"], size, PANEL_BORDER)
    return _PANEL_CACHE[size]


def get_button_skin(size, enabled):
    key = (size, enabled)
    if key not in _BUTTON_CACHE:
        img = nine_slice(ASSETS["button"], size, BUTTON_BORDER)
        if not enabled:
            img.fill((120, 120, 125, 255), special_flags=pygame.BLEND_RGB_MULT)
        _BUTTON_CACHE[key] = img
    return _BUTTON_CACHE[key]


def load_font(size, bold=False):
    """Muat Pixelify Sans. Jika file tidak ada, pakai Arial sebagai cadangan."""
    path = FONT_BOLD if bold else FONT_REGULAR
    if os.path.exists(path):
        try:
            return pygame.font.Font(path, size)
        except pygame.error as exc:
            print("Gagal memuat font:", exc)
    return pygame.font.SysFont("arial", size, bold=bold)


# ----------------------------------------------------------------------------
# Sprite size helpers
# ----------------------------------------------------------------------------
def get_sheet_frame_size():
    """Ukuran satu frame di sheet asli (sebelum SPRITE_SCALE)."""
    cols, rows = SPRITE_GRID
    if os.path.exists(SPRITE_SHEET_PATH):
        try:
            sw, sh = pygame.image.load(SPRITE_SHEET_PATH).get_size()
            if sw >= cols and sh >= rows:
                return sw // cols, sh // rows
        except pygame.error:
            pass
    return SPRITE_FALLBACK_SIZE


def get_scaled_frame_size():
    """Ukuran frame yang dipakai di game (setelah SPRITE_SCALE)."""
    fw, fh = get_sheet_frame_size()
    return max(1, round(fw * SPRITE_SCALE)), max(1, round(fh * SPRITE_SCALE))


def foot_rect_at(x, y, fw, fh):
    # Pusatkan hitbox kaki di sekitar sepatu agar ayunan tangan tidak menyangkut di sudut meja.
    foot_w = min(32, max(16, fw - 20))
    return pygame.Rect(round(x) + (fw - foot_w) // 2, round(y) + fh - FEET_HEIGHT, foot_w, FEET_HEIGHT)


def left_wall_x(y):
    """Batas x paling kiri lantai yang bisa diinjak pada ketinggian y (dinding kiri miring)."""
    x0, y0 = LEFT_WALL_TOP
    x1, y1 = LEFT_WALL_BOT
    if y <= y0:
        return x0
    if y >= y1:
        return x1
    return x0 + (x1 - x0) * (y - y0) / (y1 - y0)


def foot_is_free(foot, blockers=None):
    """Kaki berada di dalam area lantai ruangan (termasuk dinding miring) dan tidak menabrak benda solid."""
    if foot.top < FLOOR_TOP_Y or foot.bottom > FLOOR_BOTTOM_Y or foot.right > FLOOR_RIGHT_X:
        return False
    if foot.left < left_wall_x(foot.top):
        return False
    rects = TABLE_COLLISION_RECTS if blockers is None else blockers
    return not any(foot.colliderect(b) for b in rects)


def find_free_spawn(x0, y0):
    """Titik lantai terdekat dari (x0, y0) yang kakinya tidak menabrak meja maupun dinding."""
    fw, fh = get_scaled_frame_size()
    best, best_d = (x0, y0), 1e18
    for y in range(FLOOR_TOP_Y - fh, FLOOR_BOTTOM_Y - fh + 1, 4):
        for x in range(0, FLOOR_RIGHT_X - fw + 1, 4):
            if foot_is_free(foot_rect_at(x, y, fw, fh)):
                d = (x - x0) ** 2 + (y - y0) ** 2
                if d < best_d:
                    best, best_d = (x, y), d
    return best


# ----------------------------------------------------------------------------
# Sprite loading
# ----------------------------------------------------------------------------
class Player:
    SPEED = PLAYER_SPEED  # diatur lewat PLAYER_SPEED di bagian atas file

    def __init__(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.w, self.h = get_scaled_frame_size()
        self.facing = "down"
        self.moving = False
        self.anim_t = 0.0
        self.frame_idx = 0
        self.stop_grace_t = 0.0
        self.idle_t = 0.0
        self.emote_frame = None
        self.using_fallback = False
        self.frames = {}
        self.shadow = None
        self.load_sprites()
        self._build_shadow()

    def _build_shadow(self):
        sw = max(24, round(self.w * 0.62))
        sh = max(10, round(FEET_HEIGHT * 0.9))
        self.shadow = pygame.Surface((sw, sh), pygame.SRCALPHA)
        pygame.draw.ellipse(self.shadow, (15, 20, 28, 95), self.shadow.get_rect())

    # Sprites ---------------------------------------------------------------
    def load_sprites(self):
        """Potong SPRITE_SHEET_PATH jadi frames[arah] = [Surface, ...], lalu skala
        dengan SPRITE_SCALE. Jika file tidak ada, pakai karakter buatan kode."""
        self.frames = {}
        self.using_fallback = False
        if os.path.exists(SPRITE_SHEET_PATH):
            try:
                sheet = pygame.image.load(SPRITE_SHEET_PATH).convert_alpha()
                cols, rows = SPRITE_GRID
                fw, fh = sheet.get_width() // cols, sheet.get_height() // rows
                if fw > 0 and fh > 0:
                    for r, direction in enumerate(SPRITE_ROWS[:rows]):
                        row_frames = []
                        for c in range(cols):
                            rect = pygame.Rect(c * fw, r * fh, fw, fh)
                            frame = sheet.subsurface(rect).copy()
                            row_frames.append(self._scale(frame))
                        self.frames[direction] = row_frames
                    if "down" in self.frames and self.frames["down"]:
                        self.w, self.h = self.frames["down"][0].get_size()
                        return
            except pygame.error as exc:
                print("Could not load sprite sheet:", exc)
        self._build_fallback_frames()

    def _scale(self, surf):
        if SPRITE_SCALE == 1.0:
            return surf
        w = max(1, round(surf.get_width() * SPRITE_SCALE))
        h = max(1, round(surf.get_height() * SPRITE_SCALE))
        return pygame.transform.smoothscale(surf, (w, h))

    def _build_fallback_frames(self):
        self.frames = {}
        self.using_fallback = True
        for direction in ("down", "up", "left", "right"):
            base = [self._draw_scientist(direction, f) for f in range(4)]
            self.frames[direction] = [self._scale(f) for f in base]
        self.w, self.h = self.frames["down"][0].get_size()

    @staticmethod
    def _draw_scientist(direction, step):
        w, h = SPRITE_FALLBACK_SIZE
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        bob = [0, -1, 0, -1][step % 4]
        legs = [0, 2, 0, -2][step % 4]
        # legs
        pygame.draw.rect(surf, (60, 66, 80), (w // 2 - 6 + legs, h - 12, 5, 11))
        pygame.draw.rect(surf, (60, 66, 80), (w // 2 + 1 - legs, h - 12, 5, 11))
        # coat
        pygame.draw.rect(surf, (245, 245, 248), (w // 2 - 9, 18 + bob, 18, 20), border_radius=4)
        pygame.draw.rect(surf, (200, 205, 215), (w // 2 - 9, 18 + bob, 18, 20), 1, border_radius=4)
        # head
        pygame.draw.circle(surf, (235, 200, 160), (w // 2, 12 + bob), 7)
        # hair
        pygame.draw.arc(surf, (70, 50, 40), (w // 2 - 7, 4 + bob, 14, 12), 0, math.pi, 3)
        # goggles
        if direction in ("down", "left", "right"):
            ox = {"left": -2, "right": 2}.get(direction, 0)
            pygame.draw.rect(surf, (90, 200, 230), (w // 2 - 5 + ox, 10 + bob, 10, 4), border_radius=2)
        return surf

    # Movement ---------------------------------------------------------------
    def rect_at(self, x=None, y=None):
        return pygame.Rect(round(self.x if x is None else x),
                           round(self.y if y is None else y), self.w, self.h)

    def stop(self):
        """Hentikan kecepatan & siklus jalan saat modal atau popup terbuka."""
        self.vx = 0.0
        self.vy = 0.0
        self.moving = False
        self.stop_grace_t = 0.0
        self.anim_t = 0.0
        self.frame_idx = 0

    def move(self, dt, keys, blockers):
        if dt <= 0.0:
            return

        ix = iy = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            ix -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            ix += 1.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            iy -= 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            iy += 1.0

        prev_facing = self.facing
        has_input = ix != 0.0 or iy != 0.0
        if has_input:
            length = math.hypot(ix, iy)
            ix, iy = ix / length, iy / length
            # Prioritaskan arah kiri/kanan saat jalan diagonal agar animasi langkah samping mulus.
            if abs(ix) >= abs(iy):
                self.facing = "right" if ix > 0 else "left"
            else:
                self.facing = "down" if iy > 0 else "up"
            tx, ty = ix * self.SPEED, iy * self.SPEED
        else:
            tx, ty = 0.0, 0.0

        # Akselerasi & deselerasi halus (cepat responsif, berhenti tegas tanpa terasa licin).
        dvx = tx - self.vx
        dvy = ty - self.vy
        dv = math.hypot(dvx, dvy)
        if not has_input:
            rate = PLAYER_DECEL
        elif self.vx * tx + self.vy * ty < 0.0:
            rate = max(PLAYER_ACCEL, PLAYER_DECEL)
        else:
            rate = PLAYER_ACCEL
        if rate <= 0.0 or dv <= rate * dt or dv <= 1e-6:
            self.vx, self.vy = tx, ty
        else:
            scale = (rate * dt) / dv
            self.vx += dvx * scale
            self.vy += dvy * scale

        old_x, old_y = self.x, self.y
        # Resolve X then Y separately so the player slides along walls.
        if self.vx != 0.0:
            nx = self.x + self.vx * dt
            if self._can_stand(nx, self.y, blockers):
                self.x = nx
            else:
                self.vx = 0.0
        if self.vy != 0.0:
            ny = self.y + self.vy * dt
            if self._can_stand(self.x, ny, blockers):
                self.y = ny
            else:
                self.vy = 0.0

        # Sinkronkan animasi langkah dengan jarak perpindahan nyata agar tidak moonwalking.
        actual_dist = math.hypot(self.x - old_x, self.y - old_y)
        speed_ratio = actual_dist / max(1e-6, self.SPEED * dt)
        actually_moving = speed_ratio > 0.05

        if actually_moving:
            was_walking = self.moving
            self.moving = True
            self.stop_grace_t = 0.0
            self.idle_t = 0.0
            self.emote_frame = None
            walk_frames = self._walk_frames()
            if not was_walking:
                self.anim_t = 0.0
                self.frame_idx = 0
            elif walk_frames and ANIM_SPEED > 0:
                if self.facing != prev_facing:
                    self.frame_idx %= len(walk_frames)
                # Jaga tempo langkah stabil saat jalan normal; pelankan hanya saat akselerasi/deselerasi/terhalang.
                if has_input and speed_ratio >= 0.85:
                    anim_rate = 1.0
                elif has_input:
                    anim_rate = max(0.35, speed_ratio)
                else:
                    anim_rate = min(1.0, speed_ratio)
                self.anim_t += dt * anim_rate
                while self.anim_t >= ANIM_SPEED:
                    self.anim_t -= ANIM_SPEED
                    self.frame_idx = (self.frame_idx + 1) % len(walk_frames)
        else:
            if self.moving:
                self.stop_grace_t += dt
                if self.stop_grace_t >= WALK_STOP_GRACE:
                    self.moving = False
                    self.stop_grace_t = 0.0
                    self.anim_t = 0.0
                    self.frame_idx = 0
            if not self.moving and not has_input:
                if (
                    self.facing in IDLE_EMOTE_DIRECTIONS
                    and IDLE_EMOTE_FRAMES
                    and IDLE_EMOTE_ROW in self.frames
                    and self.frames[IDLE_EMOTE_ROW]
                ):
                    self.idle_t += dt
                    self.emote_frame = self._compute_emote_frame()
                else:
                    self.idle_t = 0.0
                    self.emote_frame = None
            else:
                self.idle_t = 0.0
                self.emote_frame = None

    def _compute_emote_frame(self):
        """Pilih indeks pose emote diam saat berdiri cukup lama, atau None untuk pose netral."""
        elapsed = self.idle_t - IDLE_EMOTE_DELAY
        if elapsed < 0.0 or IDLE_EMOTE_DURATION <= 0.0:
            return None
        step_time = IDLE_EMOTE_DURATION + max(0.0, IDLE_EMOTE_REST)
        if step_time <= 0.0:
            return None
        idx = int(elapsed // step_time) % len(IDLE_EMOTE_FRAMES)
        if (elapsed % step_time) < IDLE_EMOTE_DURATION:
            return IDLE_EMOTE_FRAMES[idx]
        return None

    def _can_stand(self, x, y, blockers):
        return foot_is_free(foot_rect_at(x, y, self.w, self.h), blockers)

    def _walk_frames(self):
        """Ambil daftar kolom animasi jalan yang dikurasi untuk arah hadap saat ini."""
        return WALK_FRAMES_BY_DIR.get(self.facing) or WALK_FRAMES

    def current_image(self):
        """Ambil Surface sprite karakter aktif (jalan, emote diam, atau diam biasa)."""
        frames = self.frames.get(self.facing) or self.frames["down"]
        walk_frames = self._walk_frames()
        if self.moving and walk_frames:
            return frames[walk_frames[self.frame_idx % len(walk_frames)] % len(frames)]
        if self.emote_frame is not None and IDLE_EMOTE_ROW in self.frames and self.frames[IDLE_EMOTE_ROW]:
            emote_frames = self.frames[IDLE_EMOTE_ROW]
            return emote_frames[self.emote_frame % len(emote_frames)]
        return frames[IDLE_FRAME % len(frames)]

    # Draw ------------------------------------------------------------------
    def draw(self, surf):
        px, py = round(self.x), round(self.y)
        if self.shadow is not None:
            sx = px + (self.w - self.shadow.get_width()) // 2
            sy = py + self.h - self.shadow.get_height() // 2 - 4
            surf.blit(self.shadow, (sx, sy))
        surf.blit(self.current_image(), (px, py))


# ----------------------------------------------------------------------------
# Station modals (simplified mini-games; one per station)
# ----------------------------------------------------------------------------
class Button:
    def __init__(self, rect, label, enabled=True, color=None):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.enabled = enabled
        self.color = color  # warna aksen opsional (garis bawah / fallback)

    def hovered(self):
        return self.enabled and self.rect.collidepoint(pygame.mouse.get_pos())

    def draw(self, surf, font):
        hover = self.hovered()
        if "button" in ASSETS:
            surf.blit(get_button_skin(self.rect.size, self.enabled), self.rect)
            if hover:
                glow = pygame.Surface(self.rect.size, pygame.SRCALPHA)
                glow.fill((255, 255, 255, 40))
                surf.blit(glow, self.rect, special_flags=pygame.BLEND_RGBA_ADD)
        else:
            base = self.color or C_BTN
            if not self.enabled:
                base = C_BTN_OFF
            elif hover:
                base = tuple(min(255, c + 30) for c in base)
            pygame.draw.rect(surf, base, self.rect, border_radius=6)
            pygame.draw.rect(surf, C_PANEL_LINE, self.rect, 1, border_radius=6)
        if self.color and self.enabled:
            bar = pygame.Rect(self.rect.x + 10, self.rect.bottom - 6, self.rect.w - 20, 3)
            pygame.draw.rect(surf, self.color, bar, border_radius=2)
        if hover:
            pygame.draw.rect(surf, (255, 240, 180), self.rect, 2, border_radius=6)
        txt = font.render(self.label, True, C_TEXT if self.enabled else C_MUTED)
        surf.blit(txt, txt.get_rect(center=self.rect.center))

    def hit(self, pos):
        return self.enabled and self.rect.collidepoint(pos)


class StationModal:
    title = "Stasiun"
    BOX = pygame.Rect(120, 90, 1126, 588)

    def __init__(self, game):
        self.game = game
        self.done = False
        self.buttons = []
        # Dibuat di __init__ (bukan di draw) supaya event yang datang sebelum
        # frame pertama tidak membuat game crash.
        box = self.BOX
        if "panel" in ASSETS:
            self.back_btn = Button((box.right - 238, box.y + 18, 210, 52), "Kembali [ESC]")
        else:
            self.back_btn = Button((box.right - 190, box.y + 14, 170, 36), "Kembali [ESC]")

    def measured(self, key):
        return self.game.sample.measured[key] is not None

    def handle_event(self, event):
        pass

    def update(self, dt):
        pass

    def draw(self, surf):
        pass

    def key_action(self, key):
        return False

    def _base_panel(self, surf, title, subtitle=""):
        surf.blit(get_overlay(170), (0, 0))
        box = self.BOX
        if "panel" in ASSETS:
            surf.blit(get_panel(box.size), box)
            title_y, sub_y = box.y + 28, box.y + 100
        else:
            pygame.draw.rect(surf, (235, 238, 242), box, border_radius=12)
            pygame.draw.rect(surf, C_PANEL_LINE, box, 2, border_radius=12)
            title_y, sub_y = box.y + 16, box.y + 52
        surf.blit(self.game.font_big.render(title, True, C_DARK_TEXT), (box.x + 24, title_y))
        if subtitle:
            surf.blit(self.game.font_small.render(subtitle, True, (80, 90, 100)), (box.x + 24, sub_y))
        self.back_btn.draw(surf, self.game.font_small)
        self._draw_checklist(surf, box)
        return box

    def _draw_checklist(self, surf, box):
        """Daftar parameter stasiun ini di pojok kanan bawah modal."""
        code = STATION_CODE.get(self.game.modal_station)
        if not code:
            return
        keys = keys_for_station(code)
        x, y = box.right - 262, box.y + 160
        card = pygame.Rect(x - 10, y - 30, 244, 38 + 20 * len(keys))
        pygame.draw.rect(surf, (222, 228, 235), card, border_radius=8)
        pygame.draw.rect(surf, (170, 180, 190), card, 1, border_radius=8)
        surf.blit(self.game.font_tiny.render("Hasil stasiun ini:", True, (80, 90, 100)), (x, y - 24))
        for k in keys:
            val = self.game.sample.measured[k]
            done = val is not None
            mark_col = C_OK if done else (170, 176, 184)
            pygame.draw.circle(surf, mark_col, (x + 7, y + 8), 6)
            if done:
                pygame.draw.lines(surf, (255, 255, 255), False,
                                  [(x + 4, y + 8), (x + 6, y + 11), (x + 10, y + 5)], 2)
            name = PARAM_BY_KEY[k][2]
            surf.blit(self.game.font_tiny.render(name, True, C_DARK_TEXT), (x + 20, y))
            if done:
                vt = self.game.font_tiny.render(format_value(k, val), True, (60, 68, 80))
                surf.blit(vt, (card.right - 10 - vt.get_width(), y))
            y += 20


from modals.microbio_modal import make_microbio_modal_class
from modals.optic_modal import make_optic_modal_class
from modals.sensor_modal import make_sensor_modal_class
from modals.spectro_modal import make_spectro_modal_class
from modals.titration_modal import make_titration_modal_class

_MODAL_HELPERS = {
    "wrap_text": wrap_text,
    "is_in_standard": is_in_standard,
    "asset_folder": IMAGES_MINIGAMES_DIR,
    "images_folder": IMAGES_MINIGAMES_DIR,
    "fonts_folder": FONTS_DIR,
    "config": {
        "BURETTE_SCALE": BURETTE_SCALE,
        "TITRANT_MAX_ML": TITRANT_MAX_ML,
        "TITRATION_DRIP_ML": TITRATION_DRIP_ML,
        "TITRATION_TARGET_RANGE": TITRATION_TARGET_RANGE,
        "TITRATION_HOLD_DELAY": TITRATION_HOLD_DELAY,
        "TITRATION_POUR_STEP": TITRATION_POUR_STEP,
        "TITRATION_ENDPOINT_LOW": TITRATION_ENDPOINT_LOW,
        "TITRATION_ENDPOINT_HIGH": TITRATION_ENDPOINT_HIGH,
        "TUBE_OFFSET_X": TUBE_OFFSET_X,
        "FLASK_TOP_Y": FLASK_TOP_Y,
        "TUBE_LIQ_TOP": TUBE_LIQ_TOP,
        "TUBE_LIQ_BOTTOM": TUBE_LIQ_BOTTOM,
        "FLASK_MENISCUS_Y": FLASK_MENISCUS_Y,
        "SPECTRO_WL_MIN": SPECTRO_WL_MIN,
        "SPECTRO_WL_MAX": SPECTRO_WL_MAX,
        "SPECTRO_WL_STEP": SPECTRO_WL_STEP,
        "SPECTRO_INSERT_TIME": SPECTRO_INSERT_TIME,
        "SPECTRO_SCAN_TIME": SPECTRO_SCAN_TIME,
        "MICROBIO_INCUBATE_TIME": MICROBIO_INCUBATE_TIME,
        "MICROBIO_SPREAD_TARGET_CELLS": MICROBIO_SPREAD_TARGET_CELLS,
        "MICROBIO_MAX_COLONIES": MICROBIO_MAX_COLONIES,
        "SENSOR_STABILIZE_TIME": SENSOR_STABILIZE_TIME,
        "OPTIC_TCU_TOLERANCE": OPTIC_TCU_TOLERANCE,
        "OPTIC_INSERT_TIME": OPTIC_INSERT_TIME,
        "OPTIC_SCAN_TIME": OPTIC_SCAN_TIME,
        "OPTIC_WAFT_STEP": OPTIC_WAFT_STEP,
        "OPTIC_WAFT_HOLD_RATE": OPTIC_WAFT_HOLD_RATE,
    },
    "C_OK": C_OK,
    "C_BAD": C_BAD,
    "C_WARN": C_WARN,
    "C_PANEL_LINE": C_PANEL_LINE,
    "C_DARK_TEXT": C_DARK_TEXT,
    "C_ACCENT": C_ACCENT,
}

TitrationModal = make_titration_modal_class(StationModal, Button, _MODAL_HELPERS)
SpectroModal = make_spectro_modal_class(StationModal, Button, _MODAL_HELPERS)
MicrobioSpreadModal = make_microbio_modal_class(StationModal, Button, _MODAL_HELPERS)
DigitalSensorModal = make_sensor_modal_class(StationModal, Button, _MODAL_HELPERS)
OpticOrganolepticModal = make_optic_modal_class(StationModal, Button, _MODAL_HELPERS)

MODAL_BY_STATION = {
    "TABLE_1": TitrationModal,
    "TABLE_2_LEFT": SpectroModal,
    "TABLE_2_RIGHT": MicrobioSpreadModal,
    "TABLE_3_LEFT": DigitalSensorModal,
    "TABLE_3_RIGHT": OpticOrganolepticModal,
}


# ----------------------------------------------------------------------------
# Game
# ----------------------------------------------------------------------------
class LabGame:
    MODAL_CLOSE_DELAY = MODAL_CLOSE_DELAY   # diatur di bagian atas file
    FEEDBACK_TIME = FEEDBACK_DURATION       # diatur di bagian atas file

    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIN_W, WIN_H))
        pygame.display.set_caption("Lab Kualitas Air")
        self.clock = pygame.time.Clock()
        self.font_small = load_font(FONT_SIZE_SMALL)
        self.font_mid = load_font(FONT_SIZE_MID, bold=True)
        self.font_big = load_font(FONT_SIZE_BIG, bold=True)
        self.font_tiny = load_font(FONT_SIZE_TINY)

        load_assets()
        self.bg = self._load_background()
        self.props = load_lab_props()
        self.player = Player(*find_free_spawn(*PLAYER_SPAWN_POS))
        self.debug = False
        self.modal = None
        self.modal_station = None
        self.modal_close_t = 0.0
        self.score = 0
        self.streak = 0
        self.sample_no = 0
        self.correct_count = 0
        self.sample_elapsed = 0.0
        self.best_time = None
        self.result_popup = None
        self.next_btn = None
        self._feedback = None
        self.feedback_t = 0.0
        self.time = 0.0
        self.decision_btns = [
            Button((1010, 690, 160, 40), "Air Layak", color=C_OK),
            Button((1180, 690, 176, 40), "Air Tercemar", color=C_BAD),
        ]
        self.new_sample()

    # Feedback dengan timer -------------------------------------------------
    @property
    def feedback(self):
        return self._feedback

    @feedback.setter
    def feedback(self, msg):
        self._feedback = msg
        self.feedback_t = self.FEEDBACK_TIME if msg else 0.0

    # Background ------------------------------------------------------------
    def _load_background(self):
        for path in (BG_PATH, BG_FALLBACK_PATH):
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path).convert()
                    return pygame.transform.smoothscale(img, (VIEW_W, WIN_H))
                except pygame.error as exc:
                    print("Could not load background:", exc)
        return self._procedural_lab()

    def _procedural_lab(self):
        surf = pygame.Surface((VIEW_W, WIN_H))
        surf.fill((185, 190, 195))
        pygame.draw.rect(surf, (150, 160, 170), (0, 0, VIEW_W, 130))
        for x in range(0, VIEW_W, 60):
            pygame.draw.line(surf, (170, 175, 180), (x, 130), (x, WIN_H), 1)
        for y in range(130, WIN_H, 60):
            pygame.draw.line(surf, (170, 175, 180), (0, y), (VIEW_W, y), 1)
        for rect in TABLE_COLLISION_RECTS:
            pygame.draw.rect(surf, (120, 128, 136), rect.inflate(10, 10), border_radius=4)
            pygame.draw.rect(surf, (210, 215, 220), rect, border_radius=4)
        return surf

    # Samples ---------------------------------------------------------------
    def new_sample(self):
        name, safe = random.choice(SCENARIOS)
        self.sample = WaterSample(name, safe)
        self.sample_no += 1
        self.sample_collected = False
        self.sample_elapsed = 0.0
        self.feedback = f"Sampel #{self.sample_no} siap. Ambil air di wastafel."

    def collect_sample(self):
        if self.sample_collected:
            self.feedback = "Sampel sudah diambil."
            return
        self.sample_collected = True
        self.feedback = "Sampel air diambil dari wastafel."

    def record_station(self, key, msg):
        self.sample.record(key)
        if msg:
            self.feedback = msg

    def tested_count(self):
        return sum(v is not None for v in self.sample.measured.values())

    def station_progress(self, code):
        keys = keys_for_station(code)
        return sum(self.sample.measured[k] is not None for k in keys), len(keys)

    def objective(self):
        if not self.sample_collected:
            return "Ambil sampel air di wastafel (kiri atas)."
        if not self.sample.all_tested():
            left = [STATION_LABELS[c].split(" - ")[-1] for c in STATION_LABELS
                    if self.station_progress(c)[0] < self.station_progress(c)[1]]
            return "Uji di stasiun: " + ", ".join(left) + "."
        return "Semua parameter teruji. Bandingkan dengan baku mutu lalu klasifikasikan air."

    # Modal -----------------------------------------------------------------
    def open_station(self, station_key):
        cls = MODAL_BY_STATION[station_key]
        self.modal_station = station_key
        self.player.stop()
        self.modal = cls(self)
        self.modal_close_t = 0.0

    def close_modal(self):
        pygame.mouse.set_visible(True)
        self.modal = None
        self.modal_station = None

    def decide(self, says_safe):
        if not (self.sample_collected and self.sample.all_tested()):
            return
        truth = self.sample.is_truly_safe()
        correct = says_safe == truth
        gain = 0
        time_bonus = 0
        new_record = False
        if correct:
            self.streak += 1
            self.correct_count += 1
            under_par = max(0.0, STOPWATCH_BONUS_PAR - self.sample_elapsed)
            time_bonus = int(under_par // SCORE_TIME_BONUS_STEP) if SCORE_TIME_BONUS_STEP > 0 else 0
            gain = SCORE_BASE_POINTS + min(self.streak, SCORE_STREAK_CAP) * SCORE_STREAK_STEP + time_bonus
            self.score += gain
            if self.best_time is None or self.sample_elapsed < self.best_time:
                self.best_time = self.sample_elapsed
                new_record = True
        else:
            self.streak = 0
        bad = [(PARAM_BY_KEY[k][2], format_value(k, self.sample.measured[k]), limit_text(k))
               for k in self.sample.out_of_spec_keys()]
        self.player.stop()
        self.result_popup = {
            "correct": correct,
            "truth": truth,
            "said_safe": says_safe,
            "bad": bad,
            "scenario": self.sample.name,
            "gain": gain,
            "time_bonus": time_bonus,
            "elapsed": self.sample_elapsed,
            "new_record": new_record,
        }
        self.next_btn = Button((543, 528, 280, 46), "Sampel Berikutnya [Enter]", color=C_ACCENT)

    # Input -----------------------------------------------------------------
    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F1:
            self.debug = not self.debug
            return
        if self.result_popup:
            go = (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                  and self.next_btn.hit(event.pos))
            go = go or (event.type == pygame.KEYDOWN
                        and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER))
            if go:
                self.result_popup = None
                self.new_sample()
            return
        if self.modal:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.close_modal()
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.modal.back_btn.hit(event.pos):
                self.close_modal()
                return
            if self.modal.done:
                return  # menunggu modal ditutup otomatis
            if event.type == pygame.KEYDOWN and event.key == pygame.K_SPACE and self.modal.key_action(event.key):
                return
            self.modal.handle_event(event)
            return

        if event.type == pygame.KEYDOWN and event.key in (pygame.K_e, pygame.K_SPACE):
            station = self.station_under_player()
            if station == "SINK":
                self.collect_sample()
            elif station and not self.sample_collected:
                self.feedback = "Ambil sampel dari wastafel dulu (tekan E di wastafel)."
            elif station:
                self.open_station(station)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and PANEL_X <= event.pos[0]:
            for i, btn in enumerate(self.decision_btns):
                if btn.hit(event.pos) and self.sample_collected and self.sample.all_tested():
                    self.decide(says_safe=(i == 0))

    def station_under_player(self):
        foot = foot_rect_at(self.player.x, self.player.y, self.player.w, self.player.h)
        probe = foot.inflate(14, 14)
        hits = []
        for name, zone in INTERACT_ZONES:
            if zone.colliderect(probe):
                center = STATION_RECTS[name].center
                dist = (foot.centerx - center[0]) ** 2 + (foot.centery - center[1]) ** 2
                hits.append((dist, name))
        if not hits:
            return None
        hits.sort()
        return hits[0][1]

    # Update / draw ---------------------------------------------------------
    def update(self, dt):
        self.time += dt
        if self.feedback_t > 0:
            self.feedback_t -= dt
            if self.feedback_t <= 0:
                self._feedback = None
        if self.result_popup:
            return
        # Stopwatch menghitung maju terus selama satu run sampel (termasuk di dalam modal).
        self.sample_elapsed += dt
        if self.modal:
            self.modal.update(dt)
            if self.modal.done:
                self.modal_close_t += dt
                if self.modal_close_t >= self.MODAL_CLOSE_DELAY:
                    self.close_modal()
            return
        keys = pygame.key.get_pressed()
        self.player.move(dt, keys, TABLE_COLLISION_RECTS)

    def _draw_world_ysorted(self, near):
        """Render meja, wastafel, outline interaksi, dan karakter dengan Y-sorting rapi."""
        # Kelompokkan prop berdasarkan sort_y agar pasangan meja sebaris (seperti Table 3)
        # menggambar semua outline dulu baru spritenya sehingga garis sambungan tengah bersih.
        groups = {}
        for prop in self.props:
            groups.setdefault(prop.sort_y, []).append(prop)

        player_sort_y = self.player.y + self.player.h - 2
        items = [(sy, 0, props) for sy, props in groups.items()]
        items.append((player_sort_y, 1, None))
        items.sort(key=lambda it: (it[0], it[1]))

        pulse_alpha = round(185 + 70 * (0.5 + 0.5 * math.sin(self.time * 6.0)))
        show_highlight = near and not self.modal and not self.result_popup

        for _, kind, payload in items:
            if kind == 1:
                self.player.draw(self.screen)
            else:
                # 1) Gambar seluruh sprite meja/alat di baris ini dulu
                for prop in payload:
                    self.screen.blit(prop.image, (prop.x, prop.y))
                # 2) Gambar outline siluet tampak DI ATAS meja agar tidak pernah ketimpa meja sebelah
                if show_highlight:
                    for prop in payload:
                        if prop.station == near and prop.outline is not None:
                            prop.outline.set_alpha(pulse_alpha)
                            self.screen.blit(prop.outline, (prop.x - OUTLINE_PAD, prop.y - OUTLINE_PAD))

    def draw(self):
        self.screen.fill((20, 24, 30))
        self.screen.blit(self.bg, (0, 0))

        near = self.station_under_player()
        self._draw_world_ysorted(near)
        self._draw_station_badges(near)

        if near and not self.modal and not self.result_popup:
            if near == "SINK":
                text = "Sampel sudah diambil" if self.sample_collected else "Tekan [E] Ambil Sampel"
            elif not self.sample_collected:
                text = "Ambil sampel di wastafel dulu"
            else:
                text = "Tekan [E] untuk Menguji"
            prompt = self.font_mid.render(text, True, (255, 240, 180))
            pr = prompt.get_rect(midbottom=(round(self.player.x) + self.player.w // 2, round(self.player.y) - 6))
            pr.clamp_ip(pygame.Rect(4, 4, VIEW_W - 8, WIN_H - 8))
            bg = pr.inflate(14, 8)
            pygame.draw.rect(self.screen, (20, 24, 30), bg, border_radius=6)
            pygame.draw.rect(self.screen, (255, 230, 120), bg, 1, border_radius=6)
            self.screen.blit(prompt, pr)

        self._draw_objective_bar()
        self._draw_stopwatch_badge(pygame.Rect(844, 10, 146, 40))
        if self.debug:
            self._draw_debug()

        self._draw_panel()

        if self.modal:
            self.modal.draw(self.screen)
            # Tampilkan stopwatch tetap terlihat di header modal (di sebelah kiri Kembali)
            self._draw_stopwatch_badge(pygame.Rect(852, 115, 140, 38))
            if self.modal.done:
                self._draw_done_banner()
        if self.result_popup:
            self._draw_result()

        pygame.display.flip()

    # Lab HUD ---------------------------------------------------------------
    def _draw_station_badges(self, near=None):
        """Label status stasiun (nama + progres) di atas semua objek agar selalu terbaca."""
        names = {
            "TABLE_1": "Titrasi",
            "TABLE_2_LEFT": "Logam & Kimia",
            "TABLE_2_RIGHT": "Mikrobiologi",
            "TABLE_3_LEFT": "Sensor Digital",
            "TABLE_3_RIGHT": "Optik & Organoleptik",
            "SINK": "Wastafel",
        }
        for station, rect in STATION_RECTS.items():
            if station == "SINK":
                done = self.sample_collected
                label = names[station]
                anchor = (rect.centerx, rect.bottom + 2)
            else:
                n, total = self.station_progress(STATION_CODE[station])
                done = n == total
                label = f"{names[station]} {n}/{total}"
                anchor = (rect.centerx, rect.bottom - 12)
            txt = self.font_tiny.render(label, True, (255, 255, 255))
            w = txt.get_width() + (26 if done else 16)
            pill = pygame.Rect(0, 0, w, 20)
            pill.midtop = anchor
            pill.clamp_ip(pygame.Rect(4, 4, VIEW_W - 8, WIN_H - 8))
            bg = pygame.Surface(pill.size, pygame.SRCALPHA)
            col = (40, 145, 82, 225) if done else (18, 22, 28, 215)
            pygame.draw.rect(bg, col, bg.get_rect(), border_radius=10)
            if station == near and not self.modal:
                pygame.draw.rect(bg, (255, 228, 95, 255), bg.get_rect(), 2, border_radius=10)
            else:
                pygame.draw.rect(bg, (255, 255, 255, 70), bg.get_rect(), 1, border_radius=10)
            self.screen.blit(bg, pill)
            self.screen.blit(txt, (pill.x + 8, pill.y + 2))
            if done:
                cx = pill.right - 12
                pygame.draw.lines(self.screen, (255, 255, 255), False,
                                  [(cx - 4, pill.centery), (cx - 1, pill.centery + 3), (cx + 4, pill.centery - 3)], 2)

    def _draw_objective_bar(self):
        lines = wrap_text(self.font_small, "Tujuan: " + self.objective(), 560)
        h = 12 + 20 * len(lines)
        rect = pygame.Rect(10, 10, 580, h)
        bg = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(bg, (20, 24, 30, 200), bg.get_rect(), border_radius=8)
        self.screen.blit(bg, rect)
        pygame.draw.rect(self.screen, C_ACCENT, (rect.x, rect.y + 6, 4, rect.h - 12), border_radius=2)
        y = rect.y + 6
        for line in lines:
            self.screen.blit(self.font_small.render(line, True, C_TEXT), (rect.x + 14, y))
            y += 20

    def _draw_stopwatch_badge(self, rect):
        """Badge stopwatch hitung maju (00:00 -> ...) per run sampel."""
        elapsed = self.sample_elapsed
        border_col = C_ACCENT
        text_col = C_TEXT
        fill_col = (20, 26, 34, 215)

        bg = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(bg, fill_col, bg.get_rect(), border_radius=8)
        pygame.draw.rect(bg, (*border_col, 240), bg.get_rect(), 2, border_radius=8)
        self.screen.blit(bg, rect)

        # Ikon stopwatch mini di sisi kiri badge (lingkaran + tombol atas + jarum berputar)
        cx, cy = rect.x + 22, rect.centery + 1
        pygame.draw.line(self.screen, text_col, (cx - 4, cy - 11), (cx + 4, cy - 11), 2)
        pygame.draw.line(self.screen, text_col, (cx, cy - 11), (cx, cy - 9), 2)
        pygame.draw.circle(self.screen, text_col, (cx, cy), 8, 2)
        ang = (elapsed % 60.0) / 60.0 * math.tau - math.pi / 2.0
        hx = cx + round(math.cos(ang) * 5)
        hy = cy + round(math.sin(ang) * 5)
        pygame.draw.line(self.screen, border_col, (cx, cy), (hx, hy), 2)

        t_str = format_time(elapsed)
        txt = self.font_mid.render(t_str, True, text_col)
        self.screen.blit(txt, txt.get_rect(midleft=(rect.x + 40, rect.centery)))

    def _draw_done_banner(self):
        rect = pygame.Rect(0, 0, 520, 60)
        rect.center = (WIN_W // 2, WIN_H // 2)
        pygame.draw.rect(self.screen, (40, 140, 80), rect, border_radius=12)
        pygame.draw.rect(self.screen, (255, 255, 255), rect, 2, border_radius=12)
        t = self.font_mid.render("Stasiun selesai! Kembali ke lab...", True, (255, 255, 255))
        self.screen.blit(t, t.get_rect(center=rect.center))

    def _draw_debug(self):
        s = self.screen
        pygame.draw.polygon(s, C_DEBUG_FLOOR, WALKABLE_POLYGON, 2)
        for r in TABLE_COLLISION_RECTS:
            pygame.draw.rect(s, C_DEBUG_TABLE, r, 2)
        for _, z in INTERACT_ZONES:
            pygame.draw.rect(s, C_DEBUG_ZONE, z, 2)
        foot = foot_rect_at(self.player.x, self.player.y, self.player.w, self.player.h)
        pygame.draw.rect(s, (255, 255, 0), foot, 2)
        mx, my = pygame.mouse.get_pos()
        txt = f"mouse ({mx},{my})  player ({int(self.player.x)},{int(self.player.y)})  [F1]"
        label = self.font_tiny.render(txt, True, (255, 255, 255))
        s.fill((0, 0, 0), (0, WIN_H - 20, label.get_width() + 10, 20))
        s.blit(label, (5, WIN_H - 17))

    # Right panel -----------------------------------------------------------
    def _draw_panel(self):
        s = self.screen
        x0 = PANEL_X
        panel = pygame.Rect(x0, 0, PANEL_W, WIN_H)
        pygame.draw.rect(s, C_PANEL, panel)
        pygame.draw.rect(s, (30, 36, 44), (x0, 0, PANEL_W, 112))
        pygame.draw.line(s, C_PANEL_LINE, (x0, 0), (x0, WIN_H), 2)

        # Header: judul, skor, sampel
        s.blit(self.font_big.render("Lab Air", True, C_TEXT), (x0 + 14, 10))
        sc = self.font_mid.render(f"Skor {self.score}", True, C_WARN)
        s.blit(sc, (x0 + PANEL_W - 14 - sc.get_width(), 12))
        st = self.font_tiny.render(
            f"Beruntun x{self.streak}  |  Benar {self.correct_count}/{self.sample_no - 1 + (1 if self.result_popup else 0)}",
            True, C_MUTED,
        )
        s.blit(st, (x0 + PANEL_W - 14 - st.get_width(), 34))
        smp = self.font_small.render(f"Sampel #{self.sample_no}", True, C_TEXT)
        s.blit(smp, (x0 + 14, 42))
        if self.best_time is not None:
            bt = self.font_tiny.render(f"Tercepat {format_time(self.best_time)}", True, C_ACCENT)
            s.blit(bt, (x0 + 24 + smp.get_width(), 44))
        if self.sample_collected:
            pill_txt, pill_col = "Sampel diambil", (40, 140, 80)
        else:
            pill_txt, pill_col = "Belum diambil", (150, 100, 20)
        pt = self.font_tiny.render(pill_txt, True, (255, 255, 255))
        pill = pygame.Rect(x0 + 14, 64, pt.get_width() + 16, 18)
        pygame.draw.rect(s, pill_col, pill, border_radius=9)
        s.blit(pt, (pill.x + 8, pill.y + 1))

        # Progress pengujian
        done, total = self.tested_count(), len(PARAMETERS)
        pl = self.font_tiny.render(f"Parameter teruji {done}/{total}", True, C_MUTED)
        s.blit(pl, (x0 + PANEL_W - 14 - pl.get_width(), 66))
        bar = pygame.Rect(x0 + 14, 92, PANEL_W - 28, 8)
        pygame.draw.rect(s, (60, 70, 82), bar, border_radius=4)
        if done:
            pygame.draw.rect(s, C_OK, (bar.x, bar.y, round(bar.w * done / total), bar.h), border_radius=4)

        # Tabel parameter
        col_lim = x0 + 192
        col_val = x0 + PANEL_W - 14
        y = 118
        s.blit(self.font_tiny.render("Parameter", True, C_MUTED), (x0 + 14, y))
        s.blit(self.font_tiny.render("Baku mutu", True, C_MUTED), (col_lim, y))
        h = self.font_tiny.render("Hasil", True, C_MUTED)
        s.blit(h, (col_val - h.get_width(), y))
        y += 18
        current_station = None
        row = 0
        for key, station, name, unit, *_ in PARAMETERS:
            if station != current_station:
                current_station = station
                y += 3
                n, tot = self.station_progress(station)
                hc = C_OK if n == tot else C_ACCENT
                s.blit(self.font_tiny.render(STATION_LABELS[station], True, hc), (x0 + 14, y))
                cnt = self.font_tiny.render(f"{n}/{tot}", True, hc)
                s.blit(cnt, (col_val - cnt.get_width(), y))
                y += 17
            if row % 2 == 0:
                pygame.draw.rect(s, C_ROW_ALT, (x0 + 8, y - 1, PANEL_W - 16, 19), border_radius=4)
            row += 1
            val = self.sample.measured[key]
            flag = val is not None and not is_in_standard(key, val)
            color = C_MUTED if val is None else (C_BAD if flag else C_OK)
            s.blit(self.font_tiny.render(name, True, C_TEXT), (x0 + 14, y))
            lim = limit_text(key)
            s.blit(self.font_tiny.render(lim, True, (150, 160, 172)), (col_lim, y))
            vtxt = "-" if val is None else format_value(key, val)
            if flag:
                vtxt = "! " + vtxt
            vs = self.font_tiny.render(vtxt, True, color)
            s.blit(vs, (col_val - vs.get_width(), y))
            y += 19

        # Tooltip satuan saat mouse di atas tabel
        self._draw_unit_tooltip()

        # Kotak feedback / pesan
        box = pygame.Rect(x0 + 10, 590, PANEL_W - 20, 70)
        pygame.draw.rect(s, (30, 36, 44), box, border_radius=8)
        pygame.draw.rect(s, C_PANEL_LINE, box, 1, border_radius=8)
        s.blit(self.font_tiny.render("Log lab", True, C_MUTED), (box.x + 10, box.y + 6))
        if self.feedback:
            yy = box.y + 24
            for line in wrap_text(self.font_tiny, self.feedback, box.w - 20)[:2]:
                s.blit(self.font_tiny.render(line, True, C_WARN), (box.x + 10, yy))
                yy += 18

        # Decision buttons
        ready = self.sample_collected and self.sample.all_tested() and not self.result_popup
        label = "Klasifikasi air:" if ready else "Klasifikasi air (uji semua parameter dulu):"
        s.blit(self.font_tiny.render(label, True, C_TEXT if ready else C_MUTED), (x0 + 14, 668))
        for btn in self.decision_btns:
            btn.enabled = ready
            btn.draw(s, self.font_tiny)
        hint = self.font_tiny.render("WASD jalan  |  E interaksi  |  F1 info", True, C_MUTED)
        s.blit(hint, hint.get_rect(midbottom=(x0 + PANEL_W // 2, WIN_H - 6)))

    def _draw_unit_tooltip(self):
        """Tampilkan nama lengkap + satuan saat mouse berada di baris parameter."""
        mx, my = pygame.mouse.get_pos()
        if mx < PANEL_X or self.modal or self.result_popup:
            return
        y = 136
        current_station = None
        for key, station, name, unit, *_ in PARAMETERS:
            if station != current_station:
                current_station = station
                y += 20
            if y - 1 <= my < y + 18:
                text = f"{name}  ({unit})" if unit != "-" else name
                tip = self.font_tiny.render(text, True, C_DARK_TEXT)
                r = tip.get_rect()
                r.inflate_ip(12, 6)
                r.bottomright = (mx - 6, my - 4)
                r.clamp_ip(pygame.Rect(PANEL_X - 300, 0, WIN_W - PANEL_X + 300, WIN_H))
                pygame.draw.rect(self.screen, (245, 240, 210), r, border_radius=5)
                pygame.draw.rect(self.screen, (120, 110, 80), r, 1, border_radius=5)
                self.screen.blit(tip, (r.x + 6, r.y + 3))
                return
            y += 19

    # Result popup ----------------------------------------------------------
    def _draw_result(self):
        s = self.screen
        s.blit(get_overlay(150), (0, 0))
        box = pygame.Rect(283, 150, 800, 440)
        r = self.result_popup
        accent_bar = C_OK if r["correct"] else C_BAD
        accent_txt = (28, 140, 68) if r["correct"] else (200, 50, 45)
        pygame.draw.rect(s, (240, 243, 246), box, border_radius=14)
        pygame.draw.rect(s, accent_bar, (box.x, box.y, box.w, 8), border_top_left_radius=14, border_top_right_radius=14)
        pygame.draw.rect(s, accent_bar, box, 2, border_radius=14)

        title = "Klasifikasi BENAR" if r["correct"] else "Klasifikasi SALAH"
        if r["correct"]:
            bonus = f" (+{r['time_bonus']} cepat)" if r.get("time_bonus") else ""
            gain = f"+{r['gain']} poin{bonus}"
        else:
            gain = "Beruntun direset"
        s.blit(self.font_big.render(title, True, accent_txt), (box.x + 28, box.y + 24))
        g = self.font_mid.render(gain, True, accent_txt)
        s.blit(g, (box.right - 28 - g.get_width(), box.y + 28))

        truth = "Layak Minum" if r["truth"] else "Tercemar"
        elapsed_str = format_time(r.get("elapsed", 0.0))
        rec_tag = "  [Rekor Tercepat!]" if r.get("new_record") else ""
        said = "Layak Minum" if r["said_safe"] else "Tercemar"
        line2 = f"Jawabanmu: {said}   |   Status sebenarnya: {truth}"
        y = box.y + 68
        for line in (f"Sumber sampel: {r['scenario']}   |   Waktu: {elapsed_str}{rec_tag}", line2):
            s.blit(self.font_small.render(line, True, (40, 46, 56)), (box.x + 28, y))
            y += 24
        y += 10
        pygame.draw.line(s, (200, 205, 212), (box.x + 28, y), (box.right - 28, y), 1)
        y += 12
        if r["bad"]:
            s.blit(self.font_small.render(f"Parameter di luar baku mutu ({len(r['bad'])}):", True, (40, 46, 56)),
                   (box.x + 28, y))
            y += 28
            col_w = (box.w - 56) // 2
            shown = r["bad"][:10]
            for i, (name, val, lim) in enumerate(shown):
                cx = box.x + 28 + (i // 5) * col_w
                cy = y + (i % 5) * 26
                s.blit(self.font_small.render(f"! {name}", True, (200, 50, 45)), (cx, cy))
                vt = self.font_tiny.render(f"{val} (baku {lim})", True, (90, 96, 106))
                s.blit(vt, (cx + col_w - 16 - vt.get_width(), cy + 2))
            if len(r["bad"]) > 10:
                extra = self.font_tiny.render(f"... dan {len(r['bad']) - 10} parameter lainnya.", True, (90, 96, 106))
                s.blit(extra, (box.x + 28, y + 5 * 26 + 4))
        else:
            s.blit(self.font_small.render("Semua parameter memenuhi baku mutu.", True, (28, 140, 68)),
                   (box.x + 28, y))
        self.next_btn.draw(s, self.font_small)

    # Loop ------------------------------------------------------------------
    def run(self):
        while True:
            dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()
                self.handle_event(event)
            self.update(dt)
            self.draw()


if __name__ == "__main__":
    LabGame().run()
