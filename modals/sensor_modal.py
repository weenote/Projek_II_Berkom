"""
sensor_modal.py
Modul minigame "Meja 3 Kiri - Sensor Digital" (Suhu, TDS, pH)
untuk pygame / pygame-ce.

Fitur utama:
  - Normalisasi sprite beaker (beaker_empty, beaker_water, beaker_odor) melalui
    load_dan_seragamkan_beaker(path, target_size) agar posisi dasar & mulut
    gelas sejajar 100% (0 px geser) saat sprite ditukar.
  - Skala probe otomatis mengikuti proporsi beaker_rect (tinggi ~85% tinggi
    beker, lebar maks 28% lebar mulut beker).
  - Area deteksi celup (rect_air) dihitung relatif dari beaker_rect
    (32%-88% tinggi, 15%-85% lebar).
  - Probe dapat di-drag bebas dengan mouse ke dalam gelas beker (atau dicelup
    otomatis lewat tombol "Celupkan Probe" / SPACE), dengan kabel kurva Bezier
    yang selalu tersambung dari puncak meter_rect ke titik tengah atas probe_rect.
  - Pembacaan sensor ("SUHU", "TDS", "pH", nilai live, status) dirender tepat
    di atas layar LCD meteran, serta Panduan dengan word-wrap rapi.
"""

import math
import os
import random

import pygame


SENSOR_PARAMS = [
    {
        "key": "suhu",
        "tab": "Suhu",
        "lcd_label": "SUHU",
        "name": "Suhu",
        "unit": "C",
        "unit_disp": "°C",
        "limit_txt": "22–30 °C",
        "color": (235, 130, 75),
        "noise": 2.4,
        "fmt": "{:.1f}",
    },
    {
        "key": "TDS",
        "tab": "TDS",
        "lcd_label": "TDS",
        "name": "Padatan Terlarut (TDS)",
        "unit": "mg/L",
        "unit_disp": "mg/L",
        "limit_txt": "maks 300 mg/L",
        "color": (85, 175, 225),
        "noise": 42.0,
        "fmt": "{:.0f}",
    },
    {
        "key": "pH",
        "tab": "pH",
        "lcd_label": "pH",
        "name": "pH",
        "unit": "",
        "unit_disp": "",
        "limit_txt": "6.5–8.5",
        "color": (125, 195, 115),
        "noise": 0.75,
        "fmt": "{:.2f}",
    },
]

# --- Pengaturan Ukuran & Proporsi Alat (relatif terhadap beaker_rect) -------
BEAKER_TARGET_W = 148
BEAKER_CANVAS_SIZE = (148, 302)   # lebar = lebar beker, tinggi memuat headroom uap odor
METER_TARGET_W = 142
PROBE_HEIGHT_RATIO = 0.80         # tinggi probe = ~80% tinggi gelas beker (muat proporsional)
PROBE_MAX_WIDTH_RATIO = 0.28      # lebar probe maks 28% lebar mulut beker

# Proporsi area air di dalam beaker_rect (32%-88% tinggi, 15%-85% lebar)
WATER_X_START = 0.15
WATER_X_END = 0.85
WATER_Y_START = 0.32
WATER_Y_END = 0.88

# Area layar LCD hijau pada digital_meter.png (normalisasi)
METER_LCD_NORM = (0.1969, 0.1635, 0.6218, 0.2308)

_SENSOR_ASSETS = {}


def load_dan_seragamkan_beaker(path, target_size):
    """Muat sprite beaker, potong ruang transparan kosong (get_bounding_rect),
    skalakan seragam berdasarkan lebar target, lalu tempel rata bawah-tengah
    (midbottom) pada kanvas transparan berukuran persis target_size.

    Dengan demikian dasar dan mulut gelas untuk beaker_empty, beaker_water, dan
    beaker_odor selalu berada di koordinat piksel yang sama persis.
    """
    if not os.path.exists(path):
        return None
    try:
        raw = pygame.image.load(path).convert_alpha()
    except pygame.error as exc:
        print("Gagal memuat aset beaker:", path, exc)
        return None

    bbox = raw.get_bounding_rect(min_alpha=1)
    if bbox.w <= 0 or bbox.h <= 0:
        return pygame.Surface(target_size, pygame.SRCALPHA)
    cropped = raw.subsurface(bbox).copy()

    tw, th = target_size
    cw, ch = cropped.get_size()
    # Skalakan menurut lebar target agar tubuh gelas dari ketiga variasi
    # (kosong, berisi air, dan beraroma) punya skala identik; jepit ke tinggi
    # kanvas hanya bila tinggi hasil melebihi target_size[1].
    scale = min(tw / cw, th / ch)
    sw = max(1, round(cw * scale))
    sh = max(1, round(ch * scale))
    scaled = pygame.transform.smoothscale(cropped, (sw, sh))

    canvas = pygame.Surface((tw, th), pygame.SRCALPHA)
    dst = scaled.get_rect(midbottom=(tw // 2, th))
    canvas.blit(scaled, dst)
    return canvas


def scale_probe_to_beaker(probe_raw, beaker_rect):
    """Skalakan probe otomatis menjadi ~85% tinggi beaker_rect dan lebar
    maksimal 28% lebar mulut beaker_rect agar muat proporsional ke dalam gelas."""
    bbox = probe_raw.get_bounding_rect(min_alpha=1)
    if bbox.w > 0 and bbox.h > 0:
        probe_raw = probe_raw.subsurface(bbox).copy()
    rw, rh = probe_raw.get_size()
    max_h = beaker_rect.h * PROBE_HEIGHT_RATIO
    max_w = beaker_rect.w * PROBE_MAX_WIDTH_RATIO
    scale = min(max_h / max(1, rh), max_w / max(1, rw))
    pw = max(8, round(rw * scale))
    ph = max(20, round(rh * scale))
    return pygame.transform.smoothscale(probe_raw, (pw, ph))


def compute_water_rect(beaker_rect):
    """Hitung area deteksi celup (rect_air) secara relatif dari proporsi beaker_rect."""
    return pygame.Rect(
        beaker_rect.x + round(beaker_rect.w * WATER_X_START),
        beaker_rect.y + round(beaker_rect.h * WATER_Y_START),
        round(beaker_rect.w * (WATER_X_END - WATER_X_START)),
        round(beaker_rect.h * (WATER_Y_END - WATER_Y_START)),
    )


def _build_beaker_front_overlay(beaker_canvas, body_bbox):
    """Ekstrak lapisan depan gelas beker (bibir depan buram, dinding kaca depan
    semi-transparan, garis meniskus depan, dan lapisan air depan) agar ketika
    probe masuk ke dalam beker, probe tampak benar-benar berada DI DALAM gelas
    dan tercelup di balik permukaan air."""
    cw, ch = beaker_canvas.get_size()
    front = pygame.Surface((cw, ch), pygame.SRCALPHA)
    bx0, by0, bw, bh = body_bbox.x, body_bbox.y, body_bbox.w, body_bbox.h
    bx1, by1 = bx0 + bw, by0 + bh

    scan_start = by0 + round(bh * 0.10)
    scan_end = by0 + round(bh * 0.26)
    default_lip = by0 + round(bh * 0.17)
    meniscus_y = by0 + round(bh * 0.43)

    for x in range(bx0, bx1):
        # Cari garis gelap atas dari bibir depan mulut gelas pada kolom x
        y_lip = default_lip
        for y in range(scan_start, scan_end):
            c = beaker_canvas.get_at((x, y))
            if c.a > 180 and c.r < 70 and c.g < 70 and c.b < 80:
                y_lip = y
                break

        for y in range(y_lip, by1):
            c = beaker_canvas.get_at((x, y))
            if c.a < 10:
                continue
            is_dark_border = c.r < 75 and c.g < 75 and c.b < 90
            is_side_or_bottom = (
                x <= bx0 + 11 or x >= bx1 - 12 or y >= by1 - 10
            )
            if y <= y_lip + 13 or is_dark_border or is_side_or_bottom:
                # Bibir depan mulut gelas + tepi kaca/dasar: penuh di depan probe
                a = c.a
            elif y < meniscus_y - 2:
                # Ruang udara di balik dinding kaca depan: sangat bening dengan kilau kaca
                is_glint = c.r > 220 and c.g > 235
                a = 115 if is_glint else 68
            elif y <= meniscus_y + 3:
                # Garis meniskus permukaan air depan memotong badan probe
                a = 215
            else:
                # Lapisan air biru + gelembung/pantulan di depan ujung probe yang tercelup
                is_bubble = c.r > 205 and c.g > 230
                a = 205 if is_bubble else 150
            front.set_at((x, y), (c.r, c.g, c.b, min(c.a, a)))

    return front


def load_sensor_assets(asset_folder):
    """Muat meteran digital, 3 variasi beaker ternormalisasi, overlay kaca depan, dan probe mentah."""
    if _SENSOR_ASSETS:
        return _SENSOR_ASSETS

    # 1. Normalisasi seluruh variasi beaker ke kanvas transparan berukuran sama persis
    for key, fname in (
        ("beaker_empty", "beaker_empty.png"),
        ("beaker_water", "beaker_water.png"),
        ("beaker_odor", "beaker_odor.png"),
    ):
        img = load_dan_seragamkan_beaker(os.path.join(asset_folder, fname), BEAKER_CANVAS_SIZE)
        if img is not None:
            _SENSOR_ASSETS[key] = img

    # Ukur bounding box aktual gelas beker (tanpa headroom uap) dari beaker_water / beaker_empty
    ref_beaker = _SENSOR_ASSETS.get("beaker_water") or _SENSOR_ASSETS.get("beaker_empty")
    if ref_beaker is not None:
        body_bb = ref_beaker.get_bounding_rect(min_alpha=1)
        _SENSOR_ASSETS["beaker_body_bbox"] = body_bb
        _SENSOR_ASSETS["beaker_front"] = _build_beaker_front_overlay(ref_beaker, body_bb)
    else:
        _SENSOR_ASSETS["beaker_body_bbox"] = pygame.Rect(0, BEAKER_CANVAS_SIZE[1] - 191, BEAKER_TARGET_W, 191)

    # 2. Meteran digital
    meter_path = os.path.join(asset_folder, "digital_meter.png")
    if os.path.exists(meter_path):
        try:
            raw_m = pygame.image.load(meter_path).convert_alpha()
            bb = raw_m.get_bounding_rect(min_alpha=1)
            if bb.w > 0 and bb.h > 0:
                raw_m = raw_m.subsurface(bb).copy()
            ms = METER_TARGET_W / raw_m.get_width()
            _SENSOR_ASSETS["meter"] = pygame.transform.smoothscale(
                raw_m, (METER_TARGET_W, max(1, round(raw_m.get_height() * ms)))
            )
        except pygame.error as exc:
            print("Gagal memuat digital_meter.png:", exc)

    # 3. Probe sensor mentah (diskalakan otomatis mengikuti beaker_rect saat init)
    probe_path = os.path.join(asset_folder, "sensor_probe.png")
    if os.path.exists(probe_path):
        try:
            raw_p = pygame.image.load(probe_path).convert_alpha()
            _SENSOR_ASSETS["probe_raw"] = raw_p
        except pygame.error as exc:
            print("Gagal memuat sensor_probe.png:", exc)

    return _SENSOR_ASSETS


def _fmt_sensor(param, val):
    if val is None:
        return "--"
    txt = param["fmt"].format(val)
    return f"{txt} {param['unit_disp']}".strip()


def _wrap_paragraph(font, text, max_width):
    """Word-wrap teks agar selalu muat dalam max_width (termasuk kata sangat panjang)."""
    words = text.split()
    if not words:
        return [""]
    lines = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if font.size(candidate)[0] <= max_width:
            cur = candidate
        else:
            if cur:
                lines.append(cur)
                cur = ""
            if font.size(word)[0] <= max_width:
                cur = word
            else:
                chunk = ""
                for ch in word:
                    if font.size(chunk + ch)[0] <= max_width or not chunk:
                        chunk += ch
                    else:
                        lines.append(chunk)
                        chunk = ch
                cur = chunk
    if cur:
        lines.append(cur)
    return lines


def make_sensor_modal_class(base_cls, button_cls, helpers):
    """Bangun kelas DigitalSensorModal yang mewarisi StationModal game utama."""
    is_in_standard = helpers["is_in_standard"]
    images_folder = helpers.get("images_folder", helpers["asset_folder"])
    cfg = helpers.get("config", {})
    c_ok = helpers["C_OK"]
    c_bad = helpers["C_BAD"]
    c_warn = helpers["C_WARN"]
    c_line = helpers["C_PANEL_LINE"]
    c_dark = helpers["C_DARK_TEXT"]
    c_accent = helpers["C_ACCENT"]

    class DigitalSensorModal(base_cls):
        title = "Sensor Digital (Suhu, TDS, pH)"
        STABILIZE_TIME = float(cfg.get("SENSOR_STABILIZE_TIME", 1.8))

        def __init__(self, game):
            super().__init__(game)
            self.assets = load_sensor_assets(images_folder)
            self.meter_img = self.assets.get("meter")
            self.beaker_sprites = {
                "empty": self.assets.get("beaker_empty"),
                "water": self.assets.get("beaker_water"),
                "odor": self.assets.get("beaker_odor"),
            }
            self.beaker_front_img = self.assets.get("beaker_front")

            # Font khusus layar LCD
            self.lcd_font_head = pygame.font.SysFont("consolas,dejavusansmono,arial", 11, bold=True)
            self.lcd_font_val = pygame.font.SysFont("consolas,dejavusansmono,arial", 15, bold=True)
            self.lcd_font_val_sm = pygame.font.SysFont("consolas,dejavusansmono,arial", 13, bold=True)
            self.lcd_font_status = pygame.font.SysFont("consolas,dejavusansmono,arial", 10, bold=True)

            # Pilih tab pertama yang belum tercatat
            self.active_idx = 0
            for idx, p in enumerate(SENSOR_PARAMS):
                if not self.measured(p["key"]):
                    self.active_idx = idx
                    break

            self.states = {p["key"]: self._fresh_state() for p in SENSOR_PARAMS}
            self.anim_time = 0.0

            # Geometri area visual kiri (alas meja sejajar di baseline_y = 568)
            baseline_y = 568
            mw, mh = self.meter_img.get_size() if self.meter_img is not None else (METER_TARGET_W, 230)
            self.meter_rect = pygame.Rect(156, baseline_y - mh, mw, mh)
            # Titik tetap sambungan kabel di puncak meteran
            self.cable_meter_anchor = (self.meter_rect.centerx, self.meter_rect.top + 3)

            # Kotak LCD tepat di atas layar hijau pada meter_rect
            lx, ly, lw, lh = METER_LCD_NORM
            self.lcd_rect = pygame.Rect(
                self.meter_rect.x + round(lx * mw),
                self.meter_rect.y + round(ly * mh),
                round(lw * mw),
                round(lh * mh),
            )

            # Kanvas beaker (rata bawah-tengah) & bounding box fisik gelas beaker_rect
            body_bb = self.assets["beaker_body_bbox"]
            bw, bh = BEAKER_CANVAS_SIZE
            self.beaker_canvas_pos = (324, baseline_y - bh)
            self.beaker_rect = pygame.Rect(
                self.beaker_canvas_pos[0] + body_bb.x,
                self.beaker_canvas_pos[1] + body_bb.y,
                body_bb.w,
                body_bb.h,
            )

            # Area deteksi celup relatif dari beaker_rect (32%-88% tinggi, 15%-85% lebar)
            self.rect_air = compute_water_rect(self.beaker_rect)

            # Skala probe otomatis mengikuti proporsi beaker_rect
            probe_raw = self.assets.get("probe_raw")
            if probe_raw is not None:
                self.probe_img = scale_probe_to_beaker(probe_raw, self.beaker_rect)
            else:
                pw = max(16, round(self.beaker_rect.w * 0.24))
                ph = max(60, round(self.beaker_rect.h * PROBE_HEIGHT_RATIO))
                self.probe_img = None
                self._probe_fallback_size = (pw, ph)

            pw, ph = self.probe_img.get_size() if self.probe_img is not None else self._probe_fallback_size
            # Posisi awal probe melayang rapi di atas mulut gelas beker dengan celah udara jelas
            self.probe_home_pos = (
                self.beaker_rect.centerx - pw // 2,
                max(216, self.beaker_rect.top - ph - 8),
            )
            # Posisi target celup otomatis (ujung sensor tercelup di dalam rect_air)
            self.probe_dipped_pos = (
                self.beaker_rect.centerx - pw // 2,
                self.rect_air.bottom - ph - 8,
            )
            self.probe_rect = pygame.Rect(self.probe_home_pos[0], self.probe_home_pos[1], pw, ph)
            self.probe_drag_bounds = pygame.Rect(148, 214, 336, 362)
            self.dragging_probe = False
            self.drag_offset = (0, 0)
            self.probe_inside_beaker = False
            self.auto_waypoints = []  # antrean titik gerak untuk tombol Celupkan / Ulangi

            # Batas fisik mulut & dinding bagian dalam gelas beker
            self.beaker_mouth_left = self.beaker_rect.left + 14
            self.beaker_mouth_right = self.beaker_rect.right - 14
            self.beaker_rim_entry_y = self.beaker_rect.top + round(self.beaker_rect.h * 0.14)
            self.beaker_inner_bottom_y = self.beaker_rect.bottom - 12

            # Area kolom tengah (tab + info + Panduan) di antara visual kiri & kartu hasil kanan
            self.card_rect = pygame.Rect(self.BOX.right - 294, self.BOX.y + 142, 268, 250)
            self.center_x = 496
            self.center_w = self.card_rect.x - self.center_x - 20

            tab_gap = 10
            tab_w = (self.center_w - tab_gap * (len(SENSOR_PARAMS) - 1)) // len(SENSOR_PARAMS)
            self.tab_rects = [
                pygame.Rect(self.center_x + i * (tab_w + tab_gap), 232, tab_w, 36)
                for i in range(len(SENSOR_PARAMS))
            ]

            # Baris bawah: 4 elemen sejajar gaya UI Titrasi (y = 612, h = 44)
            self.action_btn = button_cls((152, 612, 214, 44), "Celupkan Probe", color=c_accent)
            self.status_rect = pygame.Rect(378, 612, 422, 44)
            self.rec_btn = button_cls((812, 612, 210, 44), "Catat Hasil", enabled=False, color=c_ok)
            self.reset_btn = button_cls((1034, 612, 160, 44), "Ulangi", color=c_warn)

            self.msg = self._default_msg()
            self._sync_buttons()

        @staticmethod
        def _fresh_state():
            return {
                "phase": "idle",       # idle | measuring | stable
                "stab_t": 0.0,         # 0.0 .. STABILIZE_TIME
                "fluct_t": 0.0,        # timer update angka acak (~0.085 dtk)
                "display_val": None,   # angka live di LCD & kotak status
                "ripple_t": 0.0,       # animasi riak permukaan saat probe menyentuh air
            }

        @property
        def param(self):
            return SENSOR_PARAMS[self.active_idx]

        @property
        def st(self):
            return self.states[self.param["key"]]

        def _probe_tip_rect(self):
            """Area ujung bawah probe (24% terbawah) yang dicek terhadap rect_air."""
            tip_h = max(12, round(self.probe_rect.h * 0.24))
            return pygame.Rect(
                self.probe_rect.x + 4,
                self.probe_rect.bottom - tip_h,
                max(6, self.probe_rect.w - 8),
                tip_h,
            )

        def _probe_in_water(self):
            return self.probe_inside_beaker and self._probe_tip_rect().colliderect(self.rect_air)

        def _default_msg(self):
            p = self.param
            if self.measured(p["key"]):
                return f"{p['name']} sudah tercatat. Pilih mode lain atau geser/celup probe untuk latihan."
            return f"Mode {p['tab']}: geser probe ke dalam air di beker (atau klik Celupkan Probe) hingga stabil."

        def _sync_buttons(self):
            phase = self.st["phase"]
            if phase == "idle":
                self.action_btn.label = "Celupkan Probe"
                self.action_btn.enabled = True
            elif phase == "measuring":
                self.action_btn.label = "Mengukur..."
                self.action_btn.enabled = False
            else:
                self.action_btn.label = "Probe Tercelup"
                self.action_btn.enabled = False

            self.rec_btn.enabled = phase == "stable"
            self.reset_btn.enabled = phase in ("measuring", "stable") or self._probe_in_water()

        # ------------------------------------------------------------------
        # Actions
        # ------------------------------------------------------------------
        def _select_tab(self, idx):
            if idx == self.active_idx or not (0 <= idx < len(SENSOR_PARAMS)):
                return
            self.active_idx = idx
            # Jika probe sedang tercelup di air saat pindah mode, mulai pengukuran mode baru
            if self._probe_in_water() and self.st["phase"] == "idle":
                self._start_measuring()
            else:
                self.msg = self._default_msg()
            self._sync_buttons()

        def _start_measuring(self):
            s = self.st
            s["phase"] = "measuring"
            s["stab_t"] = 0.0
            s["fluct_t"] = 0.0
            s["ripple_t"] = 0.01
            self._sample_fluctuation()
            self.msg = f"Kalibrasi & stabilisasi sensor {self.param['tab']}... harap tunggu."
            self._sync_buttons()

        def _dip_probe(self):
            if self._probe_in_water():
                if self.st["phase"] == "idle":
                    self._start_measuring()
                return
            self.dragging_probe = False
            # Jika probe berada di luar mulut gelas, angkat ke atas mulut dulu baru turun ke dalam air
            if (not self.probe_inside_beaker and
                    (self.probe_rect.left < self.beaker_mouth_left or
                     self.probe_rect.right > self.beaker_mouth_right or
                     self.probe_rect.bottom > self.beaker_rim_entry_y)):
                self.auto_waypoints = [self.probe_home_pos, self.probe_dipped_pos]
            else:
                self.auto_waypoints = [self.probe_dipped_pos]
            self.msg = f"Mencelupkan probe sensor {self.param['tab']} ke dalam air sampel..."

        def _reset_active(self):
            s = self.st
            self.dragging_probe = False
            self.auto_waypoints = [self.probe_home_pos]
            s["phase"] = "idle"
            s["stab_t"] = 0.0
            s["fluct_t"] = 0.0
            s["display_val"] = None
            s["ripple_t"] = 0.0
            self.msg = self._default_msg()
            self._sync_buttons()

        def _record(self):
            s = self.st
            p = self.param
            if s["phase"] != "stable":
                return
            val = self.game.sample.true_values[p["key"]]
            self.game.record_station(p["key"], f"{p['name']} tercatat: {_fmt_sensor(p, val)}.")
            if all(self.measured(item["key"]) for item in SENSOR_PARAMS):
                self.done = True
                return
            for offset in range(1, len(SENSOR_PARAMS) + 1):
                nxt = (self.active_idx + offset) % len(SENSOR_PARAMS)
                if not self.measured(SENSOR_PARAMS[nxt]["key"]):
                    self._select_tab(nxt)
                    break

        def _clamp_probe_pos(self, x, y):
            b = self.probe_drag_bounds
            pw, ph = self.probe_rect.w, self.probe_rect.h
            cx = max(b.left, min(b.right - pw, int(round(x))))
            cy = max(b.top, min(b.bottom - ph, int(round(y))))

            prev_bottom = self.probe_rect.bottom
            new_bottom = cy + ph
            over_mouth = (
                cx >= self.beaker_mouth_left - 4
                and cx + pw <= self.beaker_mouth_right + 4
            )

            if self.probe_inside_beaker:
                if new_bottom <= self.beaker_rim_entry_y:
                    # Probe ditarik keluar melalui mulut atas gelas
                    self.probe_inside_beaker = False
                else:
                    # Tetap tertahan oleh dinding kaca kiri, kanan, dan dasar gelas
                    cx = max(self.beaker_mouth_left, min(self.beaker_mouth_right - pw, cx))
                    cy = min(cy, self.beaker_inner_bottom_y - ph)
            else:
                if over_mouth and new_bottom > self.beaker_rim_entry_y and prev_bottom <= self.beaker_rim_entry_y + 32:
                    # Masuk melalui mulut atas ke dalam gelas beker
                    self.probe_inside_beaker = True
                    cx = max(self.beaker_mouth_left, min(self.beaker_mouth_right - pw, cx))
                    cy = min(cy, self.beaker_inner_bottom_y - ph)
                elif new_bottom > self.beaker_rim_entry_y:
                    # Di luar gelas: cegah probe menembus dinding samping kaca dari luar
                    beaker_outer = self.beaker_rect.inflate(4, 0)
                    cand = pygame.Rect(cx, cy, pw, ph)
                    if cand.colliderect(beaker_outer):
                        if self.probe_rect.centerx <= self.beaker_rect.centerx:
                            cx = min(cx, beaker_outer.left - pw)
                        else:
                            cx = max(cx, beaker_outer.right)

            self.probe_rect.topleft = (cx, cy)

        # ------------------------------------------------------------------
        # Separated lifecycle methods: handle_event(), update(), draw()
        # ------------------------------------------------------------------
        def handle_event(self, event):
            if event.type == pygame.KEYDOWN:
                if pygame.K_1 <= event.key <= pygame.K_3:
                    self._select_tab(event.key - pygame.K_1)
                return

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos

                # 1) Mulai drag probe
                if self.probe_rect.inflate(16, 10).collidepoint(pos):
                    self.dragging_probe = True
                    self.auto_waypoints.clear()
                    self.drag_offset = (pos[0] - self.probe_rect.x, pos[1] - self.probe_rect.y)
                    return

                # 2) Klik tab mode sensor
                for idx, rect in enumerate(self.tab_rects):
                    if rect.collidepoint(pos):
                        self._select_tab(idx)
                        return

                # 3) Klik tombol baris bawah
                if self.action_btn.hit(pos):
                    self._dip_probe()
                elif self.rec_btn.hit(pos):
                    self._record()
                elif self.reset_btn.hit(pos):
                    self._reset_active()
                elif self.st["phase"] == "idle" and self.beaker_rect.collidepoint(pos):
                    self._dip_probe()

            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if self.dragging_probe:
                    self.dragging_probe = False

            elif event.type == pygame.MOUSEMOTION and self.dragging_probe:
                mx, my = event.pos
                self._clamp_probe_pos(mx - self.drag_offset[0], my - self.drag_offset[1])

        def key_action(self, key):
            if key == pygame.K_SPACE and self.st["phase"] == "idle":
                self._dip_probe()
                return True
            return False

        def update(self, dt):
            self.anim_time += dt
            s = self.st
            p = self.param

            # Animasi gerak probe bila tombol Celupkan / Ulangi ditekan
            if self.auto_waypoints and not self.dragging_probe:
                tx, ty = self.auto_waypoints[0]
                dx = tx - self.probe_rect.x
                dy = ty - self.probe_rect.y
                dist = math.hypot(dx, dy)
                step = 560.0 * dt
                if dist <= step:
                    self._clamp_probe_pos(tx, ty)
                    self.auto_waypoints.pop(0)
                else:
                    self._clamp_probe_pos(
                        self.probe_rect.x + dx / dist * step,
                        self.probe_rect.y + dy / dist * step,
                    )

            # Deteksi celup real-time berdasarkan rect_air
            in_water = self._probe_in_water()
            if in_water and s["phase"] == "idle":
                self._start_measuring()
            elif not in_water and s["phase"] in ("measuring", "stable"):
                s["phase"] = "idle"
                s["stab_t"] = 0.0
                s["fluct_t"] = 0.0
                s["display_val"] = None
                self.msg = self._default_msg()
                self._sync_buttons()

            if s["ripple_t"] > 0:
                s["ripple_t"] = min(1.0, s["ripple_t"] + dt / 0.65)
                if s["ripple_t"] >= 1.0:
                    s["ripple_t"] = 0.0

            if s["phase"] == "measuring":
                s["stab_t"] += dt
                s["fluct_t"] += dt
                if s["stab_t"] >= self.STABILIZE_TIME:
                    s["phase"] = "stable"
                    s["display_val"] = self.game.sample.true_values[p["key"]]
                    self.msg = (
                        f"Pembacaan {p['name']} stabil ({_fmt_sensor(p, s['display_val'])}). "
                        f"Klik Catat Hasil."
                    )
                    self._sync_buttons()
                elif s["fluct_t"] >= 0.085:
                    s["fluct_t"] = 0.0
                    self._sample_fluctuation()

        def _sample_fluctuation(self):
            """Hasilkan angka acak yang makin merapat ke nilai asli sampel selama stabilisasi."""
            s = self.st
            p = self.param
            true_val = float(self.game.sample.true_values[p["key"]])
            progress = min(1.0, s["stab_t"] / self.STABILIZE_TIME)
            amp = p["noise"] * ((1.0 - progress) ** 1.45)
            jitter = random.uniform(-amp, amp)
            s["display_val"] = max(0.0, true_val + jitter)

        # ------------------------------------------------------------------
        # Drawing helpers
        # ------------------------------------------------------------------
        def _draw_checklist(self, surf, box):
            """Kartu putih kanan: daftar 3 parameter sensor dengan dot abu-abu / hijau / merah."""
            card = self.card_rect
            pygame.draw.rect(surf, (238, 242, 246), card, border_radius=10)
            pygame.draw.rect(surf, (175, 184, 194), card, 1, border_radius=10)

            surf.blit(self.game.font_small.render("Hasil stasiun ini:", True, c_dark),
                      (card.x + 14, card.y + 12))
            pygame.draw.line(surf, (205, 212, 220),
                             (card.x + 12, card.y + 38), (card.right - 12, card.y + 38), 1)

            y = card.y + 50
            for idx, p in enumerate(SENSOR_PARAMS):
                row_rect = pygame.Rect(card.x + 8, y - 4, card.w - 16, 58)
                if idx == self.active_idx:
                    pygame.draw.rect(surf, (220, 232, 244), row_rect, border_radius=7)
                    pygame.draw.rect(surf, c_accent, row_rect, 1, border_radius=7)

                val = self.game.sample.measured[p["key"]]
                if val is None:
                    dot_col = (165, 172, 180)
                    val_col = (120, 128, 138)
                    val_txt = "-"
                elif is_in_standard(p["key"], val):
                    dot_col = (60, 175, 90)
                    val_col = (35, 130, 65)
                    val_txt = _fmt_sensor(p, val)
                else:
                    dot_col = c_bad
                    val_col = (195, 50, 45)
                    val_txt = _fmt_sensor(p, val)

                pygame.draw.circle(surf, dot_col, (card.x + 22, y + 11), 6)
                pygame.draw.circle(surf, (255, 255, 255), (card.x + 22, y + 11), 6, 1)

                surf.blit(self.game.font_tiny.render(p["name"], True, c_dark), (card.x + 36, y + 3))
                vt = self.game.font_tiny.render(val_txt, True, val_col)
                surf.blit(vt, (card.right - 14 - vt.get_width(), y + 3))

                pygame.draw.circle(surf, p["color"], (card.x + 41, y + 34), 4)
                surf.blit(self.game.font_tiny.render(f"Baku mutu: {p['limit_txt']}", True, (95, 105, 118)),
                          (card.x + 50, y + 25))
                y += 64

        def _draw_bezier_cable(self, surf):
            """Kurva Bezier kabel dari titik tetap di puncak meter_rect langsung ke
            titik tengah sisi atas probe_rect yang selalu diperbarui tiap frame."""
            p0 = self.cable_meter_anchor
            p3 = (self.probe_rect.centerx, self.probe_rect.top + 2)

            # Titik kontrol melengkung alami ke atas tanpa keluar dari batas header panel
            arch_y = max(214, min(p0[1], p3[1]) - 54)
            p1 = (p0[0], arch_y)
            p2 = (p3[0], arch_y)

            pts = []
            steps = 24
            for i in range(steps + 1):
                t = i / steps
                u = 1.0 - t
                x = (
                    (u ** 3) * p0[0]
                    + 3 * (u ** 2) * t * p1[0]
                    + 3 * u * (t ** 2) * p2[0]
                    + (t ** 3) * p3[0]
                )
                y = (
                    (u ** 3) * p0[1]
                    + 3 * (u ** 2) * t * p1[1]
                    + 3 * u * (t ** 2) * p2[1]
                    + (t ** 3) * p3[1]
                )
                pts.append((round(x), round(y)))

            pygame.draw.lines(surf, (24, 28, 36), False, pts, 6)
            pygame.draw.lines(surf, (76, 84, 96), False, pts, 2)
            # Konektor kecil di puncak meteran
            pygame.draw.rect(surf, (38, 44, 54), (p0[0] - 6, p0[1] - 4, 12, 8), border_radius=2)

        def _draw_equipment(self, surf):
            """Area kiri: meteran + LCD live, beaker ternormalisasi, probe draggable & kabel Bezier."""
            s = self.st

            # Alas bayangan lembut di bawah meteran & gelas beker
            pygame.draw.ellipse(surf, (186, 195, 206), pygame.Rect(150, 560, 326, 20))

            # 1. Kabel Bezier dinamis (di belakang meter & probe)
            self._draw_bezier_cable(surf)

            # 2. Meteran digital + layar LCD live
            if self.meter_img is not None:
                surf.blit(self.meter_img, self.meter_rect.topleft)
            else:
                pygame.draw.rect(surf, (150, 165, 180), self.meter_rect, border_radius=12)
                pygame.draw.rect(surf, (108, 128, 106), self.lcd_rect, border_radius=4)
            self._draw_meter_lcd(surf)

            # 3. Lapisan belakang gelas beker (bibir belakang + isi belakang)
            beaker_img = self.beaker_sprites.get("water") or self.beaker_sprites.get("empty")
            if beaker_img is not None:
                surf.blit(beaker_img, self.beaker_canvas_pos)
            else:
                pygame.draw.rect(surf, (185, 225, 248), self.beaker_rect, border_radius=8)

            # 4. Probe sensor (berada di belakang bibir/kaca depan saat masuk ke dalam gelas)
            if self.probe_img is not None:
                surf.blit(self.probe_img, self.probe_rect.topleft)
            else:
                pygame.draw.rect(surf, (38, 42, 50), self.probe_rect, border_radius=6)

            # 5. Lapisan depan gelas beker (bibir depan + dinding kaca + meniskus & air depan)
            #    Digambar DI ATAS probe saat probe berada di dalam mulut/tubuh gelas
            if self.probe_inside_beaker and self.beaker_front_img is not None:
                surf.blit(self.beaker_front_img, self.beaker_canvas_pos)

            # Efek riak permukaan air mengelilingi batang probe saat menyentuh air
            if s["ripple_t"] > 0:
                rr = round(10 + 34 * s["ripple_t"])
                rip = pygame.Surface((rr * 2 + 4, 24), pygame.SRCALPHA)
                alpha = round(200 * (1.0 - s["ripple_t"]))
                pygame.draw.ellipse(rip, (255, 255, 255, alpha), (2, 4, rr * 2, 14), 2)
                meniscus_y = self.beaker_rect.top + round(self.beaker_rect.h * 0.43)
                surf.blit(rip, (self.probe_rect.centerx - rr - 2, meniscus_y - 10))

            # Highlight halus saat hover/drag probe (hanya saat di luar gelas agar tidak merusak efek kaca)
            mx, my = pygame.mouse.get_pos()
            if not self.probe_inside_beaker and (
                self.dragging_probe or self.probe_rect.inflate(10, 6).collidepoint((mx, my))
            ):
                hcol = (255, 232, 110) if self.dragging_probe else (180, 225, 255)
                pygame.draw.rect(surf, hcol, self.probe_rect.inflate(6, 6), 2, border_radius=6)

            # Petunjuk atau progress bar stabilisasi di bawah beker
            if s["phase"] == "measuring":
                prog = min(1.0, s["stab_t"] / self.STABILIZE_TIME)
                bar = pygame.Rect(self.beaker_rect.x + 8, 584, self.beaker_rect.w - 16, 10)
                pygame.draw.rect(surf, (195, 204, 214), bar, border_radius=5)
                pygame.draw.rect(surf, (235, 175, 45), (bar.x, bar.y, max(6, round(bar.w * prog)), bar.h), border_radius=5)
            elif s["phase"] == "idle":
                ht = self.game.font_tiny.render("Geser probe ke air / klik tombol", True, (80, 92, 106))
                surf.blit(ht, ht.get_rect(midtop=((self.meter_rect.left + self.beaker_rect.right) // 2, 582)))

        def _draw_meter_lcd(self, surf):
            """Tampilkan mode ('SUHU'/'TDS'/'pH'), nilai fluktuasi/hasil, dan status di layar LCD."""
            s = self.st
            p = self.param
            lcd = self.lcd_rect

            mode_t = self.lcd_font_head.render(p["lcd_label"], True, (22, 42, 26))
            surf.blit(mode_t, (lcd.x + 5, lcd.y + 3))

            if s["phase"] == "stable":
                st_dot = (38, 210, 88)
                val_txt = _fmt_sensor(p, s["display_val"])
                val_col = (14, 36, 18)
                st_txt = "STABIL"
                st_col = (18, 54, 24)
            elif s["phase"] == "measuring":
                st_dot = (242, 185, 38)
                val_txt = _fmt_sensor(p, s["display_val"])
                val_col = (26, 48, 30)
                dots = "." * (1 + int(self.anim_time * 4) % 3)
                st_txt = f"UKUR{dots}"
                st_col = (38, 56, 36)
            else:
                st_dot = (78, 98, 82)
                val_txt = "---"
                val_col = (44, 66, 48)
                st_txt = "SIAP"
                st_col = (46, 68, 50)

            pygame.draw.circle(surf, st_dot, (lcd.right - 8, lcd.y + 8), 3)

            v_font = self.lcd_font_val
            if v_font.size(val_txt)[0] > lcd.w - 6:
                v_font = self.lcd_font_val_sm
            vt = v_font.render(val_txt, True, val_col)
            surf.blit(vt, vt.get_rect(center=(lcd.centerx, lcd.y + round(lcd.h * 0.54))))

            st_surf = self.lcd_font_status.render(st_txt, True, st_col)
            surf.blit(st_surf, st_surf.get_rect(midbottom=(lcd.centerx, lcd.bottom - 2)))

        def _draw_center_tabs_and_guide(self, surf):
            """Area tengah: 3 tab mode sensor (Suhu, TDS, pH) + Panduan 1-5 ber-word-wrap."""
            mx, my = pygame.mouse.get_pos()
            for idx, (p, rect) in enumerate(zip(SENSOR_PARAMS, self.tab_rects)):
                active = idx == self.active_idx
                hover = rect.collidepoint((mx, my))
                val = self.game.sample.measured[p["key"]]

                bg = (52, 74, 98) if active else ((74, 88, 104) if hover else (210, 218, 226))
                fg = (255, 255, 255) if (active or hover) else c_dark
                pygame.draw.rect(surf, bg, rect, border_radius=7)
                pygame.draw.rect(surf, (255, 230, 120) if active else c_line, rect, 2 if active else 1, border_radius=7)
                pygame.draw.rect(surf, p["color"], (rect.x + 12, rect.bottom - 5, rect.w - 24, 3), border_radius=2)

                if val is not None:
                    dc = (80, 210, 110) if is_in_standard(p["key"], val) else c_bad
                    pygame.draw.circle(surf, dc, (rect.right - 10, rect.y + 10), 4)

                lbl = self.game.font_small.render(p["tab"], True, fg)
                surf.blit(lbl, lbl.get_rect(center=(rect.centerx, rect.centery - 1)))

            # Strip informasi parameter aktif
            p = self.param
            info_rect = pygame.Rect(self.center_x, 278, self.center_w, 34)
            pygame.draw.rect(surf, (226, 232, 238), info_rect, border_radius=7)
            pygame.draw.rect(surf, (180, 188, 198), info_rect, 1, border_radius=7)
            pygame.draw.circle(surf, p["color"], (info_rect.x + 16, info_rect.centery), 7)
            info_txt = f"{p['name']}  |  Baku mutu: {p['limit_txt']}"
            surf.blit(self.game.font_tiny.render(info_txt, True, c_dark), (info_rect.x + 30, info_rect.y + 9))

            # Panduan bernomor 1-5 dengan word-wrap & hanging indent
            x, y = self.center_x, 326
            max_y = self.status_rect.y - 12
            surf.blit(self.game.font_mid.render("Panduan", True, c_dark), (x, y))
            y += 28

            guide_items = [
                ("1.", "Pilih mode sensor (Suhu, TDS, atau pH) pada tab di atas."),
                ("2.", "Geser probe langsung ke air di gelas beker, atau klik Celupkan Probe."),
                ("3.", "Tunggu 1,5–2 detik hingga angka kalibrasi berhenti berfluktuasi."),
                ("4.", "Setelah status berubah menjadi Stabil, klik Catat Hasil."),
                ("5.", "Klik Ulangi (atau tarik probe keluar air) untuk mengulang."),
            ]
            indent = 20
            wrap_w = max(80, self.center_w - indent - 4)
            guide_font = self.game.font_small
            line_h = 20

            for num, text in guide_items:
                wrapped = _wrap_paragraph(guide_font, text, wrap_w)
                if y + line_h > max_y:
                    break
                surf.blit(guide_font.render(num, True, c_dark), (x, y))
                for sub in wrapped:
                    if y + line_h > max_y:
                        break
                    surf.blit(guide_font.render(sub, True, (60, 68, 80)), (x + indent, y))
                    y += line_h
                y += 4

        def _draw_bottom_status_box(self, surf):
            """Kotak status putih tengah-kiri: mode, pembacaan live, status Stabil/Mengukur, dot."""
            rect = self.status_rect
            s = self.st
            p = self.param
            pygame.draw.rect(surf, (222, 228, 235), rect, border_radius=8)
            pygame.draw.rect(surf, c_line, rect, 2, border_radius=8)

            mode_lbl = self.game.font_small.render(f"Mode: {p['tab']}", True, c_dark)
            surf.blit(mode_lbl, (rect.x + 14, rect.y + 12))
            div_x = rect.x + 114
            pygame.draw.line(surf, (175, 184, 194), (div_x, rect.y + 6), (div_x, rect.bottom - 6), 1)

            tx = div_x + 12
            if s["phase"] == "stable":
                read_txt = f"Pembacaan: {_fmt_sensor(p, s['display_val'])}"
                st_txt = "Stabil — klik Catat Hasil"
                st_col = (35, 135, 65)
                dot_col = (60, 190, 95)
            elif s["phase"] == "measuring":
                read_txt = f"Pembacaan: {_fmt_sensor(p, s['display_val'])}"
                st_txt = "Mengukur... (menstabilkan sensor)"
                st_col = (175, 115, 20)
                pulse = 0.5 + 0.5 * math.sin(self.anim_time * 12.0)
                dot_col = (240, round(155 + 65 * pulse), 45)
            else:
                read_txt = "Pembacaan: --"
                st_txt = "Siap — geser/celup probe ke air"
                st_col = (85, 95, 108)
                dot_col = (165, 172, 180)

            surf.blit(self.game.font_small.render(read_txt, True, c_dark), (tx, rect.y + 3))
            surf.blit(self.game.font_tiny.render(st_txt, True, st_col), (tx, rect.y + 23))

            pygame.draw.circle(surf, dot_col, (rect.right - 20, rect.centery), 9)
            pygame.draw.circle(surf, (55, 64, 74), (rect.right - 20, rect.centery), 9, 2)

        def draw(self, surf):
            self._base_panel(surf, self.title, self.msg)
            self._draw_equipment(surf)
            self._draw_center_tabs_and_guide(surf)
            self._draw_bottom_status_box(surf)
            self.action_btn.draw(surf, self.game.font_small)
            self.rec_btn.draw(surf, self.game.font_small)
            self.reset_btn.draw(surf, self.game.font_small)

    return DigitalSensorModal
