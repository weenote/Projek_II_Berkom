"""
titration_modal.py
Modul minigame "Meja 1 - Titrasi Zat Organik (KMnO4)"
untuk pygame / pygame-ce.

Mengikuti pola yang sama dengan modul stasiun lainnya:
  - Memuat sprite transparan buret & labu Erlenmeyer dari assets/images/minigames/
  - Membangun mask cairan labu agar perubahan warna larutan halus tanpa merubah kaca
  - Memisahkan lifecycle method handle_event(), update(), dan draw()
"""

import os
import random

import pygame


# --- Pengaturan Default (bisa di-override dari bagian atas water_lab_game.py) ---
BURETTE_SCALE = 0.32
TITRANT_MAX_ML = 14.0
TITRATION_DRIP_ML = 0.2
TITRATION_TARGET_RANGE = (8.2, 8.8)
TITRATION_HOLD_DELAY = 0.45
TITRATION_POUR_STEP = 0.15
TITRATION_ENDPOINT_LOW = 0.25
TITRATION_ENDPOINT_HIGH = 0.35
TUBE_OFFSET_X = 126
FLASK_TOP_Y = 795
TUBE_LIQ_TOP = 48
TUBE_LIQ_BOTTOM = 648
FLASK_MENISCUS_Y = 238

_TITRATION_ASSETS = {}


def _build_flask_liquid_mask(flask, meniscus_y=FLASK_MENISCUS_Y, burette_scale=BURETTE_SCALE):
    """Buat mask grayscale khusus area cairan di labu agar pewarnaan halus tanpa mengubah kaca."""
    w, h = flask.get_size()
    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    top_y = round(meniscus_y * burette_scale)
    for y in range(top_y, h):
        for x in range(w):
            c = flask.get_at((x, y))
            if c.a < 180:
                continue
            # Lewati garis tepi gelap labu.
            if c.r < 110 and c.g < 120 and c.b < 140:
                continue
            # Pertahankan kilau putih kaca agar tetap terlihat bening.
            if c.r >= 235 and c.g >= 244 and c.b >= 250:
                mask.set_at((x, y), (255, 255, 255, 65))
                continue
            # Pertahankan gradasi meniskus dan bayangan pinggir.
            lum = min(1.0, (0.3 * c.r + 0.59 * c.g + 0.11 * c.b) / 232.0)
            v = max(165, min(255, round(255 * lum)))
            mask.set_at((x, y), (v, v, v, 255))
    return mask


def load_titration_assets(asset_folder, burette_scale=BURETTE_SCALE, meniscus_y=FLASK_MENISCUS_Y):
    """Muat & skalakan sprite transparan buret dan labu Erlenmeyer (sekali per skala)."""
    cache_key = (asset_folder, burette_scale, meniscus_y)
    if _TITRATION_ASSETS.get("_key") == cache_key:
        return _TITRATION_ASSETS

    _TITRATION_ASSETS.clear()
    _TITRATION_ASSETS["_key"] = cache_key

    parts = [
        ("flask_water", "water_flask.png"),
        ("tube_empty", "tube_empty.png"),
        ("tube_full", "tube_full.png"),
    ]
    for key, filename in parts:
        path = os.path.join(asset_folder, filename)
        if not os.path.exists(path):
            continue
        try:
            img = pygame.image.load(path).convert_alpha()
        except pygame.error as exc:
            print("Gagal memuat aset titrasi:", filename, exc)
            continue
        size = (
            max(1, round(img.get_width() * burette_scale)),
            max(1, round(img.get_height() * burette_scale)),
        )
        _TITRATION_ASSETS[key] = pygame.transform.smoothscale(img, size)

    if "flask_water" in _TITRATION_ASSETS:
        _TITRATION_ASSETS["flask_liquid_mask"] = _build_flask_liquid_mask(
            _TITRATION_ASSETS["flask_water"], meniscus_y, burette_scale
        )

    return _TITRATION_ASSETS


def make_titration_modal_class(base_cls, button_cls, helpers):
    """Bangun kelas TitrationModal yang mewarisi StationModal game utama."""
    wrap_text = helpers["wrap_text"]
    is_in_standard = helpers["is_in_standard"]
    images_folder = helpers.get("images_folder", helpers["asset_folder"])
    cfg = helpers.get("config", {})

    burette_scale = float(cfg.get("BURETTE_SCALE", BURETTE_SCALE))
    titrant_max_ml = float(cfg.get("TITRANT_MAX_ML", TITRANT_MAX_ML))
    drip_ml = float(cfg.get("TITRATION_DRIP_ML", TITRATION_DRIP_ML))
    target_range = tuple(cfg.get("TITRATION_TARGET_RANGE", TITRATION_TARGET_RANGE))
    hold_delay = float(cfg.get("TITRATION_HOLD_DELAY", TITRATION_HOLD_DELAY))
    pour_step = float(cfg.get("TITRATION_POUR_STEP", TITRATION_POUR_STEP))
    endpoint_low = float(cfg.get("TITRATION_ENDPOINT_LOW", TITRATION_ENDPOINT_LOW))
    endpoint_high = float(cfg.get("TITRATION_ENDPOINT_HIGH", TITRATION_ENDPOINT_HIGH))
    tube_offset_x = float(cfg.get("TUBE_OFFSET_X", TUBE_OFFSET_X))
    flask_top_y = float(cfg.get("FLASK_TOP_Y", FLASK_TOP_Y))
    tube_liq_top = float(cfg.get("TUBE_LIQ_TOP", TUBE_LIQ_TOP))
    tube_liq_bottom = float(cfg.get("TUBE_LIQ_BOTTOM", TUBE_LIQ_BOTTOM))
    flask_meniscus_y = float(cfg.get("FLASK_MENISCUS_Y", FLASK_MENISCUS_Y))

    c_ok = helpers["C_OK"]
    c_bad = helpers["C_BAD"]
    c_warn = helpers["C_WARN"]
    c_line = helpers["C_PANEL_LINE"]
    c_dark = helpers["C_DARK_TEXT"]
    c_accent = helpers["C_ACCENT"]

    class TitrationModal(base_cls):
        title = "Titrasi Zat Organik"

        HOLD_DELAY = hold_delay
        POUR_STEP = pour_step
        COLOR_STOPS = [
            # (volume - target, (r, g, b), intensitas campuran 0..1)
            (-1.40, (204, 237, 253), 0.00),  # jernih
            (-0.60, (226, 224, 246), 0.25),  # mulai sangat samar
            (-0.20, (238, 198, 234), 0.62),  # pink pucat mendekati titik akhir
            (0.05,  (238, 146, 218), 0.90),  # pink titik akhir
            (0.30,  (226, 108, 200), 0.97),  # mulai pekat
            (0.80,  (198, 56, 174),  1.00),  # magenta
            (1.80,  (145, 24, 134),  1.00),  # magenta gelap
            (3.20,  (112, 14, 108),  1.00),  # ungu tua pekat
        ]

        def __init__(self, game):
            super().__init__(game)
            self.assets = load_titration_assets(images_folder, burette_scale, flask_meniscus_y)
            self.volume = 0.0
            self.visual_volume = 0.0
            self.drops = []  # progres tetesan jatuh (0.0 .. 1.0)
            self._tint_cache = (None, None)
            self.target = random.uniform(*target_range)
            self.msg = "Tambahkan titran sampai warna merah muda muncul dan bertahan."
            if self.measured("zat_organik"):
                self.msg = "Sudah dicatat. Kamu boleh mengulang titrasi untuk latihan."
            self.drip_btn = button_cls((160, 612, 220, 44), f"Tetes Titran (+{drip_ml:g} mL)", color=(120, 190, 235))
            self.rec_btn = button_cls((740, 612, 200, 44), "Catat Titik Akhir", color=c_ok)
            self.reset_btn = button_cls((955, 612, 150, 44), "Ulangi", color=c_warn)
            # Tahan tombol mouse untuk menuang terus (setelah jeda singkat).
            self.pressing = False
            self.press_t = 0.0
            self.pour_t = 0.0

        def state(self):
            """(kode state, teks status) berdasarkan volume dibanding titik akhir."""
            if self.volume < self.target - 0.6:
                return "clear", "Jernih"
            if self.volume < self.target - endpoint_low:
                return "titrant", "Titran masuk, mendekati titik akhir"
            if self.volume <= self.target + endpoint_high:
                return "endpoint", "Merah muda muncul: catat sekarang!"
            return "over", "Terlewati: warna terlalu pekat. Klik Ulangi."

        def _solution_color(self):
            """Interpolasi halus warna larutan ((r, g, b), mix) berdasarkan visual_volume."""
            delta = self.visual_volume - self.target
            stops = self.COLOR_STOPS
            if delta <= stops[0][0]:
                return stops[0][1], stops[0][2]
            if delta >= stops[-1][0]:
                return stops[-1][1], stops[-1][2]
            for (d0, c0, m0), (d1, c1, m1) in zip(stops, stops[1:]):
                if d0 <= delta <= d1:
                    u = (delta - d0) / (d1 - d0)
                    u = u * u * (3.0 - 2.0 * u)  # smoothstep agar transisi lembut
                    col = tuple(round(a + (b - a) * u) for a, b in zip(c0, c1))
                    return col, m0 + (m1 - m0) * u
            return stops[-1][1], stops[-1][2]

        def update(self, dt):
            # Animasi transisi halus untuk level cairan buret & warna larutan.
            diff = self.volume - self.visual_volume
            if abs(diff) < 0.005:
                self.visual_volume = self.volume
            else:
                self.visual_volume += diff * min(1.0, dt * 7.5)
            if self.drops:
                self.drops = [p + dt / 0.18 for p in self.drops if p + dt / 0.18 < 1.0]

            if not self.pressing:
                return
            if not self.drip_btn.rect.collidepoint(pygame.mouse.get_pos()):
                self.pressing = False
                return
            self.press_t += dt
            if self.press_t >= self.HOLD_DELAY:
                self.pour_t += dt
                while self.pour_t >= self.POUR_STEP:
                    self.pour_t -= self.POUR_STEP
                    self._drip()

        def handle_event(self, event):
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.drip_btn.hit(event.pos):
                    self._drip()
                    self.pressing = True
                    self.press_t = self.pour_t = 0.0
                elif self.rec_btn.hit(event.pos):
                    self._record()
                elif self.reset_btn.hit(event.pos):
                    self._reset()
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.pressing = False

        def key_action(self, key):
            if key == pygame.K_SPACE:
                self._drip()
                return True
            return False

        def _drip(self):
            if self.volume < titrant_max_ml:
                self.volume = min(round(self.volume + drip_ml, 2), titrant_max_ml)
                self.drops.append(0.0)

        def _reset(self):
            self.volume = 0.0
            self.visual_volume = 0.0
            self.drops.clear()
            self.pressing = False
            self.target = random.uniform(*target_range)
            self.msg = "Labu baru disiapkan. Titrasi dari awal."

        def _record(self):
            code, _ = self.state()
            if code == "endpoint":
                self.game.record_station("zat_organik", f"Titik akhir dicatat pada {self.volume:.1f} mL.")
                self.done = True
            elif code in ("clear", "titrant"):
                self.msg = "Belum mencapai titik akhir. Tambah titran lagi."
            else:
                self.msg = "Titik akhir terlewati. Klik Ulangi untuk titrasi ulang."

        def _draw_checklist(self, surf, box):
            """Kartu putih kanan seragam dengan stasiun lain."""
            card = pygame.Rect(box.right - 294, box.y + 142, 268, 128)
            pygame.draw.rect(surf, (238, 242, 246), card, border_radius=10)
            pygame.draw.rect(surf, (175, 184, 194), card, 1, border_radius=10)
            surf.blit(self.game.font_small.render("Hasil stasiun ini:", True, c_dark),
                      (card.x + 14, card.y + 12))
            pygame.draw.line(surf, (205, 212, 220),
                             (card.x + 12, card.y + 38), (card.right - 12, card.y + 38), 1)
            y = card.y + 52
            row_rect = pygame.Rect(card.x + 8, y - 4, card.w - 16, 58)
            pygame.draw.rect(surf, (220, 232, 244), row_rect, border_radius=7)
            pygame.draw.rect(surf, c_accent, row_rect, 1, border_radius=7)

            val = self.game.sample.measured["zat_organik"]
            if val is None:
                dot_col, val_col, val_txt = (165, 172, 180), (120, 128, 138), "-"
            elif is_in_standard("zat_organik", val):
                dot_col, val_col, val_txt = (60, 175, 90), (35, 130, 65), f"{val:.2f} mg/L"
            else:
                dot_col, val_col, val_txt = c_bad, (195, 50, 45), f"{val:.2f} mg/L"

            pygame.draw.circle(surf, dot_col, (card.x + 22, y + 11), 6)
            pygame.draw.circle(surf, (255, 255, 255), (card.x + 22, y + 11), 6, 1)
            surf.blit(self.game.font_tiny.render("Zat Organik (KMnO4)", True, c_dark), (card.x + 36, y + 3))
            vt = self.game.font_tiny.render(val_txt, True, val_col)
            surf.blit(vt, (card.right - 14 - vt.get_width(), y + 3))
            pygame.draw.circle(surf, (218, 120, 210), (card.x + 41, y + 34), 4)
            surf.blit(self.game.font_tiny.render("Baku mutu: maks 10 mg/L", True, (95, 105, 118)),
                      (card.x + 50, y + 25))

        def _get_tinted_liquid(self, color, mix):
            key = (color, round(mix * 255))
            if self._tint_cache[0] != key:
                tinted = self.assets["flask_liquid_mask"].copy()
                tinted.fill((*color, key[1]), special_flags=pygame.BLEND_RGBA_MULT)
                self._tint_cache = (key, tinted)
            return self._tint_cache[1]

        def _draw_burette(self, surf, box):
            needed = ("flask_water", "tube_empty", "tube_full")
            if not all(k in self.assets for k in needed):
                self._draw_burette_fallback(surf, box)
                return
            s = burette_scale
            ox, oy = box.x + 124, box.y + 128
            tx = ox + round(tube_offset_x * s)
            fy = oy + round(flask_top_y * s)

            # Labu di bawah: gambar dasar kaca + overlay warna larutan yang halus.
            surf.blit(self.assets["flask_water"], (ox, fy))
            col, mix = self._solution_color()
            if mix > 0.01 and "flask_liquid_mask" in self.assets:
                surf.blit(self._get_tinted_liquid(col, mix), (ox, fy))

            # Tetesan titran jatuh dari ujung buret ke permukaan larutan.
            if self.drops:
                dx = tx + round(47.5 * s)
                y_start = oy + round(744 * s)
                y_end = fy + round((flask_meniscus_y + 8) * s)
                for p in self.drops:
                    dy = round(y_start + (y_end - y_start) * (p * p))
                    pygame.draw.circle(surf, (218, 120, 218), (dx, dy), 3)

            # Tabung buret: cairan berkurang dari atas ke bawah (sisa tetap di bawah).
            surf.blit(self.assets["tube_empty"], (tx, oy))
            used = max(0.0, min(self.visual_volume / titrant_max_ml, 1.0))
            if used < 0.999:
                top_y = tube_liq_top + used * (tube_liq_bottom - tube_liq_top)
                full = self.assets["tube_full"]
                y0 = max(0, min(full.get_height(), round(top_y * s)))
                if y0 < full.get_height():
                    surf.blit(full, (tx, oy + y0),
                              pygame.Rect(0, y0, full.get_width(), full.get_height() - y0))

        def _draw_burette_fallback(self, surf, box):
            cx, cy = box.x + 300, box.y + 330
            pygame.draw.polygon(surf, (200, 210, 220), [(cx - 30, cy - 90), (cx + 30, cy - 90), (cx + 80, cy + 70), (cx - 80, cy + 70)], 2)
            liquid, _ = self._solution_color()
            pygame.draw.polygon(surf, liquid, [(cx - 70, cy + 10), (cx + 70, cy + 10), (cx + 78, cy + 68), (cx - 78, cy + 68)])
            bx = box.x + 300
            pygame.draw.rect(surf, (220, 230, 240), (bx - 8, box.y + 80, 16, 200), 2)
            used = max(0.0, min(self.visual_volume / titrant_max_ml, 1.0))
            top = box.y + 90 + round(used * 190)
            if top < box.y + 280:
                pygame.draw.rect(surf, (215, 130, 220), (bx - 6, top, 12, box.y + 280 - top))

        def _draw_guide(self, surf, box):
            """Panduan di bagian tengah box."""
            x = box.x + 420
            y = box.y + 150
            surf.blit(self.game.font_mid.render("Panduan", True, c_dark), (x, y))
            y += 32
            lines = [
                f"1. Klik Tetes Titran atau SPASI untuk menambah {drip_ml:g} mL. Tahan klik untuk menuang terus.",
                "2. Perhatikan warna labu: jernih, lalu merah muda, lalu magenta.",
                "3. Klik Catat Titik Akhir saat warna merah muda pertama muncul dan bertahan.",
                "4. Jika titik akhir terlewati, klik Ulangi.",
                "5. Tekan ESC untuk kembali ke lab tanpa mencatat.",
            ]
            for line in lines:
                for sub in wrap_text(self.game.font_small, line, 410):
                    surf.blit(self.game.font_small.render(sub, True, (60, 68, 80)), (x, y))
                    y += 22
                y += 6

        def _draw_menu(self, surf):
            """Panel volume + status di antara tombol."""
            rect = pygame.Rect(395, 612, 330, 44)
            pygame.draw.rect(surf, (215, 222, 230), rect, border_radius=8)
            pygame.draw.rect(surf, c_line, rect, 2, border_radius=8)
            code, status = self.state()
            col = {"clear": (80, 90, 100), "titrant": (170, 120, 20),
                   "endpoint": (200, 60, 150), "over": c_bad}[code]
            pygame.draw.circle(surf, col, (rect.right - 18, rect.centery), 8)
            surf.blit(self.game.font_small.render(f"Volume: {self.volume:.1f} / {titrant_max_ml:.0f} mL", True, c_dark),
                      (rect.x + 14, rect.y + 2))
            surf.blit(self.game.font_tiny.render(status, True, col),
                      (rect.x + 14, rect.y + 24))

        def draw(self, surf):
            box = self._base_panel(surf, self.title, self.msg)
            self._draw_burette(surf, box)
            self._draw_guide(surf, box)
            self._draw_menu(surf)
            self.drip_btn.draw(surf, self.game.font_small)
            self.rec_btn.draw(surf, self.game.font_small)
            self.reset_btn.draw(surf, self.game.font_small)

    return TitrationModal
