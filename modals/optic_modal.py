"""
optic_modal.py
Modul minigame "Meja 3 Kanan - Optik & Organoleptik" (Kekeruhan, Warna, Bau)
untuk pygame / pygame-ce.

Mengikuti tata letak dan gaya visual UI "Titrasi Zat Organik":
  - Header atas: Judul, tombol Back to Lab [ESC], dan sub-instruksi 1 baris
  - Area kiri: Visual alat sesuai tab aktif (Turbidimeter + Vial / Tabung Nessler / Beker Uji Wafting)
  - Area tengah: 3 tab parameter (Kekeruhan, Warna, Bau) + Panduan 1-5 sesuai tab aktif
  - Area kanan: Kartu putih "Hasil stasiun ini:" dengan dot status (abu-abu / hijau / merah)
  - Baris bawah: 4 elemen sejajar (Tombol Aksi, Kotak Status/Slider, "Record Result", "Ulangi")
"""

import math
import os

import pygame


OPTIC_PARAMS = [
    {
        "key": "kekeruhan",
        "tab": "Kekeruhan",
        "name": "Kekeruhan",
        "limit_txt": "maks 3 NTU",
        "method": "Turbidimeter",
        "color": (120, 180, 215),
    },
    {
        "key": "warna",
        "tab": "Warna",
        "name": "Warna",
        "limit_txt": "maks 10 TCU",
        "method": "Komparator Nessler",
        "color": (225, 185, 75),
    },
    {
        "key": "bau",
        "tab": "Bau",
        "name": "Bau",
        "limit_txt": "tdk bau",
        "method": "Uji Aroma",
        "color": (135, 190, 155),
    },
]

# --- Pengaturan Default (bisa di-override dari bagian atas water_lab_game.py) ---
TCU_MIN = 0
TCU_MAX = 30
TCU_TOLERANCE = 2
INSERT_TIME = 0.45       # durasi animasi memasukkan vial turbidimeter (detik)
SCAN_TIME = 0.65         # durasi scan turbidimeter (detik)
WAFT_STEP = 0.26         # tambahan progres deteksi bau per 1x klik kibas (0..1)
WAFT_HOLD_RATE = 0.65    # kecepatan progres deteksi bau saat tombol ditahan (/detik)

_OPTIC_ASSETS = {}


def tcu_to_color(tcu):
    """Gradasi warna realistis 0-30 TCU (jernih kebiruan -> kuning jerami -> kuning kecokelatan)."""
    stops = [
        (0,  (184, 224, 248)),
        (5,  (214, 232, 222)),
        (10, (236, 226, 168)),
        (20, (222, 184, 96)),
        (30, (176, 126, 56)),
    ]
    v = max(TCU_MIN, min(TCU_MAX, float(tcu)))
    for (x0, c0), (x1, c1) in zip(stops, stops[1:]):
        if x0 <= v <= x1:
            u = (v - x0) / (x1 - x0)
            return tuple(round(a + (b - a) * u) for a, b in zip(c0, c1))
    return stops[-1][1]


def _build_nessler_masks(surf):
    """Ekstrak mask cairan tabung kiri (sampel) & tabung kanan (standar) dari nessler_rack.png."""
    w, h = surf.get_size()
    mid_x = w // 2
    liq_top = round(h * 0.34)
    left_mask = pygame.Surface((w, h), pygame.SRCALPHA)
    right_mask = pygame.Surface((w, h), pygame.SRCALPHA)
    for y in range(liq_top, h - 6):
        # Lewati palang rak horizontal (sekitar 57%-67% tinggi)
        if round(h * 0.56) <= y <= round(h * 0.67):
            continue
        for x in range(w):
            c = surf.get_at((x, y))
            if c.a < 180:
                continue
            # Lewati garis tepi gelap & kaki rak
            if c.r < 120 and c.g < 125 and c.b < 140:
                continue
            # Pertahankan highlight putih kaca
            if c.r >= 242 and c.g >= 244 and c.b >= 244:
                val = (255, 255, 255, 70)
            else:
                lum = min(1.0, (0.3 * c.r + 0.59 * c.g + 0.11 * c.b) / 225.0)
                g = max(175, min(255, round(255 * lum)))
                val = (g, g, g, 235)
            if x < mid_x:
                left_mask.set_at((x, y), val)
            else:
                right_mask.set_at((x, y), val)
    return left_mask, right_mask


def load_optic_assets(asset_folder):
    """Muat & skalakan seluruh sprite transparan untuk Meja 3 Kanan."""
    if _OPTIC_ASSETS:
        return _OPTIC_ASSETS

    def _load_scaled(filename, target_w):
        path = os.path.join(asset_folder, filename)
        if not os.path.exists(path):
            return None
        try:
            raw = pygame.image.load(path).convert_alpha()
        except pygame.error as exc:
            print("Gagal memuat aset optik:", filename, exc)
            return None
        s = target_w / raw.get_width()
        size = (round(target_w), max(1, round(raw.get_height() * s)))
        return pygame.transform.smoothscale(raw, size)

    for key, fname, tw in (
        ("turbidimeter", "turbidimeter.png", 236),
        ("vial", "sample_vial.png", 52),
        ("nessler", "nessler_rack.png", 218),
    ):
        img = _load_scaled(fname, tw)
        if img is not None:
            _OPTIC_ASSETS[key] = img

    if "nessler" in _OPTIC_ASSETS:
        lm, rm = _build_nessler_masks(_OPTIC_ASSETS["nessler"])
        _OPTIC_ASSETS["nessler_left_mask"] = lm
        _OPTIC_ASSETS["nessler_right_mask"] = rm

    # Muat gelas beker air & garis aroma untuk animasi wafting (pakai aset baru terpisah bila ada)
    water_path = os.path.join(asset_folder, "beaker_water.png")
    waves_path = os.path.join(asset_folder, "odor_waves.png")
    odor_path = os.path.join(asset_folder, "beaker_odor.png")
    if os.path.exists(water_path) and os.path.exists(waves_path):
        try:
            b_raw = pygame.image.load(water_path).convert_alpha()
            w_raw = pygame.image.load(waves_path).convert_alpha()
            bb_b = b_raw.get_bounding_rect(min_alpha=1)
            bb_w = w_raw.get_bounding_rect(min_alpha=1)
            if bb_b.w > 0:
                b_raw = b_raw.subsurface(bb_b).copy()
            if bb_w.w > 0:
                w_raw = w_raw.subsurface(bb_w).copy()
            scale = 148 / max(1, b_raw.get_width())
            _OPTIC_ASSETS["odor_beaker"] = pygame.transform.smoothscale(
                b_raw, (148, max(1, round(b_raw.get_height() * scale))))
            _OPTIC_ASSETS["odor_waves"] = pygame.transform.smoothscale(
                w_raw, (max(1, round(w_raw.get_width() * scale)), max(1, round(w_raw.get_height() * scale))))
        except pygame.error as exc:
            print("Gagal memuat beaker_water/odor_waves:", exc)
    elif os.path.exists(odor_path):
        try:
            raw = pygame.image.load(odor_path).convert_alpha()
            rw, rh = raw.get_size()
            split_y = round(rh * 0.36)
            waves_raw = raw.subsurface((0, 0, rw, split_y)).copy()
            beaker_raw = raw.subsurface((0, split_y, rw, rh - split_y)).copy()
            bb_w = waves_raw.get_bounding_rect(min_alpha=1)
            bb_b = beaker_raw.get_bounding_rect(min_alpha=1)
            if bb_w.w > 0:
                waves_raw = waves_raw.subsurface(bb_w).copy()
            if bb_b.w > 0:
                beaker_raw = beaker_raw.subsurface(bb_b).copy()
            scale = 148 / max(1, beaker_raw.get_width())
            _OPTIC_ASSETS["odor_beaker"] = pygame.transform.smoothscale(
                beaker_raw, (148, max(1, round(beaker_raw.get_height() * scale))))
            _OPTIC_ASSETS["odor_waves"] = pygame.transform.smoothscale(
                waves_raw, (max(1, round(waves_raw.get_width() * scale)), max(1, round(waves_raw.get_height() * scale))))
        except pygame.error as exc:
            print("Gagal memuat beaker_odor.png:", exc)

    return _OPTIC_ASSETS


def make_optic_modal_class(base_cls, button_cls, helpers):
    """Bangun kelas OpticOrganolepticModal yang mewarisi StationModal game utama."""
    wrap_text = helpers["wrap_text"]
    is_in_standard = helpers["is_in_standard"]
    images_folder = helpers.get("images_folder", helpers["asset_folder"])
    cfg = helpers.get("config", {})
    tcu_tol = int(cfg.get("OPTIC_TCU_TOLERANCE", TCU_TOLERANCE))
    insert_time = max(0.05, float(cfg.get("OPTIC_INSERT_TIME", INSERT_TIME)))
    scan_time = max(0.05, float(cfg.get("OPTIC_SCAN_TIME", SCAN_TIME)))
    waft_step = float(cfg.get("OPTIC_WAFT_STEP", WAFT_STEP))
    waft_hold_rate = float(cfg.get("OPTIC_WAFT_HOLD_RATE", WAFT_HOLD_RATE))
    c_ok = helpers["C_OK"]
    c_bad = helpers["C_BAD"]
    c_warn = helpers["C_WARN"]
    c_line = helpers["C_PANEL_LINE"]
    c_dark = helpers["C_DARK_TEXT"]
    c_accent = helpers["C_ACCENT"]

    class OpticOrganolepticModal(base_cls):
        title = "Optik & Organoleptik"

        def __init__(self, game):
            super().__init__(game)
            self.assets = load_optic_assets(images_folder)

            # Pilih tab pertama yang belum tercatat
            self.active_idx = 0
            for idx, p in enumerate(OPTIC_PARAMS):
                if not self.measured(p["key"]):
                    self.active_idx = idx
                    break

            self.anim_time = 0.0
            self.dragging_slider = False
            self.holding_waft = False
            self._nessler_cache = {}  # (side, color) -> tinted mask Surface

            # State terpisah untuk masing-masing tab
            self.turb = {
                "step": 0,         # 0=vial luar, 1=vial di dalam, 2=scanned
                "inserting": False,
                "insert_t": 0.0,
                "scanning": False,
                "scan_t": 0.0,
                "val": None,
            }
            self.color_st = {
                "std_tcu": 15,     # posisi awal standar di tengah (0..30)
            }
            self.odor_st = {
                "progress": 0.0,   # 0.0 .. 1.0 (terungkap saat >= 1.0)
                "wafts": [],       # animasi kibasan tangan / garis aroma [(t, offset_x)]
                "detected": False,
            }

            # Geometri area visual kiri
            self.turb_pos = (154, 370)
            self.vial_rest_pos = (416, 434)
            self.vial_rect = pygame.Rect(416, 434, 52, 120)
            self.nessler_pos = (204, 290)
            self.odor_beaker_rect = pygame.Rect(242, 366, 148, 191)

            # 3 tab parameter di area tengah atas
            self.tab_rects = [
                pygame.Rect(512 + i * 140, 232, 132, 36) for i in range(len(OPTIC_PARAMS))
            ]

            # Baris bawah: 4 elemen sejajar persis gaya UI Titrasi (y = 612, h = 44)
            self.action_btn = button_cls((152, 612, 214, 44), "Masukkan Vial", color=c_accent)
            self.status_rect = pygame.Rect(378, 612, 422, 44)
            # Kontrol khusus Tab Warna di dalam kotak status
            self.tcu_minus_rect = pygame.Rect(386, 619, 26, 30)
            self.tcu_slider_rect = pygame.Rect(420, 628, 124, 12)
            self.tcu_plus_rect = pygame.Rect(552, 619, 26, 30)

            self.rec_btn = button_cls((812, 612, 210, 44), "Catat Hasil", enabled=False, color=c_ok)
            self.reset_btn = button_cls((1034, 612, 160, 44), "Ulangi", color=c_warn)

            self.msg = self._default_msg()
            self._sync_buttons()

        @property
        def param(self):
            return OPTIC_PARAMS[self.active_idx]

        def _true_warna(self):
            return int(round(self.game.sample.true_values["warna"]))

        def _color_matched(self):
            return abs(self.color_st["std_tcu"] - self._true_warna()) <= tcu_tol

        def _odor_label(self):
            raw = self.game.sample.true_values["bau"]
            return "Tidak Berbau" if raw == "Tidak berbau" else "Berbau Kimia/Busuk"

        def _default_msg(self):
            key = self.param["key"]
            if self.measured(key):
                return f"{self.param['name']} sudah tercatat. Pilih tab lain atau klik Ulangi untuk latihan."
            if key == "kekeruhan":
                return "Kekeruhan: masukkan vial ke turbidimeter lalu klik Ukur NTU."
            if key == "warna":
                return "Warna: geser penggeser / klik - + (0–30 TCU) hingga warna tabung kanan cocok dengan sampel."
            return "Bau: klik/tahan Kibaskan Aroma beberapa kali untuk mendeteksi bau sampel."

        def _sync_buttons(self):
            key = self.param["key"]
            if key == "kekeruhan":
                t = self.turb
                if t["inserting"]:
                    self.action_btn.label = "Memasukkan..."
                    self.action_btn.enabled = False
                elif t["scanning"]:
                    self.action_btn.label = "Mengukur..."
                    self.action_btn.enabled = False
                elif t["step"] == 0:
                    self.action_btn.label = "Masukkan Vial"
                    self.action_btn.enabled = True
                else:
                    self.action_btn.label = "Ukur NTU"
                    self.action_btn.enabled = True
                self.rec_btn.enabled = t["step"] == 2 and not t["scanning"]
                self.reset_btn.enabled = not t["inserting"] and not t["scanning"]

            elif key == "warna":
                self.action_btn.label = "Cek Kecocokan"
                self.action_btn.enabled = True
                self.rec_btn.enabled = self._color_matched()
                self.reset_btn.enabled = True

            else:  # bau
                o = self.odor_st
                self.action_btn.label = "Aroma Terdeteksi" if o["detected"] else "Kibaskan Aroma"
                self.action_btn.enabled = not o["detected"]
                self.rec_btn.enabled = o["detected"]
                self.reset_btn.enabled = True

        # ------------------------------------------------------------------
        # Actions
        # ------------------------------------------------------------------
        def _select_tab(self, idx):
            if idx == self.active_idx or not (0 <= idx < len(OPTIC_PARAMS)):
                return
            self.active_idx = idx
            self.dragging_slider = False
            self.holding_waft = False
            self.msg = self._default_msg()
            self._sync_buttons()

        def _do_action(self):
            key = self.param["key"]
            if key == "kekeruhan":
                t = self.turb
                if t["inserting"] or t["scanning"]:
                    return
                if t["step"] == 0:
                    t["inserting"] = True
                    t["insert_t"] = 0.0
                    self.msg = "Memasukkan vial sampel ke ruang baca turbidimeter..."
                else:
                    t["scanning"] = True
                    t["scan_t"] = 0.0
                    self.msg = "Memindai hamburan cahaya turbidimeter (NTU)..."
                self._sync_buttons()

            elif key == "warna":
                diff = self.color_st["std_tcu"] - self._true_warna()
                if abs(diff) <= tcu_tol:
                    self.msg = f"Warna cocok pada {self.color_st['std_tcu']} TCU! Klik Catat Hasil."
                elif diff < 0:
                    self.msg = "Tabung standar masih terlalu terang. Naikkan nilai TCU (+)."
                else:
                    self.msg = "Tabung standar masih terlalu pekat. Turunkan nilai TCU (-)."
                self._sync_buttons()

            else:  # bau
                self._waft_once()

        def _waft_once(self):
            o = self.odor_st
            if o["detected"]:
                return
            o["progress"] = min(1.0, o["progress"] + waft_step)
            o["wafts"].append(0.0)
            if o["progress"] >= 1.0:
                o["detected"] = True
                self.holding_waft = False
                self.msg = f"Deteksi bau selesai: {self._odor_label()}. Klik Catat Hasil."
            else:
                pct = round(o["progress"] * 100)
                self.msg = f"Mengibaskan aroma ke arah hidung... ({pct}%)"
            self._sync_buttons()

        def _set_tcu(self, val):
            nv = max(TCU_MIN, min(TCU_MAX, int(round(val))))
            if nv != self.color_st["std_tcu"]:
                self.color_st["std_tcu"] = nv
                if self._color_matched():
                    self.msg = f"Warna cocok ({nv} TCU, toleransi ±{tcu_tol})! Klik Catat Hasil."
                else:
                    self.msg = f"Standar warna diatur ke {nv} TCU. Bandingkan dengan tabung sampel di kiri."
                self._sync_buttons()

        def _tcu_from_mouse_x(self, mx):
            r = self.tcu_slider_rect
            u = max(0.0, min(1.0, (mx - r.x) / max(1, r.w)))
            self._set_tcu(TCU_MIN + u * (TCU_MAX - TCU_MIN))

        def _record(self):
            key = self.param["key"]
            if not self.rec_btn.enabled:
                return
            val = self.game.sample.true_values[key]
            if key == "kekeruhan":
                msg = f"Kekeruhan tercatat: {val:.2f} NTU."
            elif key == "warna":
                msg = f"Warna tercatat: {int(val)} TCU."
            else:
                msg = f"Bau tercatat: {self._odor_label()}."
            self.game.record_station(key, msg)
            if all(self.measured(p["key"]) for p in OPTIC_PARAMS):
                self.done = True
                return
            for offset in range(1, len(OPTIC_PARAMS) + 1):
                nxt = (self.active_idx + offset) % len(OPTIC_PARAMS)
                if not self.measured(OPTIC_PARAMS[nxt]["key"]):
                    self._select_tab(nxt)
                    break

        def _reset_active(self):
            key = self.param["key"]
            if key == "kekeruhan":
                self.turb = {"step": 0, "inserting": False, "insert_t": 0.0,
                             "scanning": False, "scan_t": 0.0, "val": None}
                self.msg = "Vial dikeluarkan. Siap diuji ulang."
            elif key == "warna":
                self.color_st["std_tcu"] = 15
                self.msg = "Standar warna direset ke 15 TCU."
            else:
                self.odor_st = {"progress": 0.0, "wafts": [], "detected": False}
                self.holding_waft = False
                self.msg = "Pengujian bau direset. Klik Kibaskan Aroma."
            self._sync_buttons()

        # ------------------------------------------------------------------
        # Separated lifecycle methods: handle_event(), update(), draw()
        # ------------------------------------------------------------------
        def handle_event(self, event):
            if event.type == pygame.KEYDOWN:
                if pygame.K_1 <= event.key <= pygame.K_3:
                    self._select_tab(event.key - pygame.K_1)
                    return
                if self.param["key"] == "warna":
                    if event.key in (pygame.K_LEFT, pygame.K_MINUS, pygame.K_KP_MINUS):
                        self._set_tcu(self.color_st["std_tcu"] - 1)
                    elif event.key in (pygame.K_RIGHT, pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                        self._set_tcu(self.color_st["std_tcu"] + 1)
                return

            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.dragging_slider = False
                self.holding_waft = False
                return

            if event.type == pygame.MOUSEMOTION and self.dragging_slider and self.param["key"] == "warna":
                self._tcu_from_mouse_x(event.pos[0])
                return

            if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                return
            pos = event.pos

            # Tab parameter
            for idx, rect in enumerate(self.tab_rects):
                if rect.collidepoint(pos):
                    self._select_tab(idx)
                    return

            # Kontrol khusus tab Warna (-, slider, +)
            if self.param["key"] == "warna":
                if self.tcu_minus_rect.collidepoint(pos):
                    self._set_tcu(self.color_st["std_tcu"] - 1)
                    return
                if self.tcu_plus_rect.collidepoint(pos):
                    self._set_tcu(self.color_st["std_tcu"] + 1)
                    return
                if self.tcu_slider_rect.inflate(10, 18).collidepoint(pos):
                    self.dragging_slider = True
                    self._tcu_from_mouse_x(pos[0])
                    return

            # Klik langsung pada vial (Kekeruhan) atau beker (Bau)
            if self.param["key"] == "kekeruhan" and self.turb["step"] == 0 and self.vial_rect.collidepoint(pos):
                self._do_action()
                return
            if self.param["key"] == "bau" and not self.odor_st["detected"] and self.odor_beaker_rect.collidepoint(pos):
                self._waft_once()
                self.holding_waft = True
                return

            # Tombol baris bawah
            if self.action_btn.hit(pos):
                self._do_action()
                if self.param["key"] == "bau" and not self.odor_st["detected"]:
                    self.holding_waft = True
            elif self.rec_btn.hit(pos):
                self._record()
            elif self.reset_btn.hit(pos):
                self._reset_active()

        def key_action(self, key):
            if key == pygame.K_SPACE:
                self._do_action()
                return True
            return False

        def update(self, dt):
            self.anim_time += dt

            # 1) Animasi Turbidimeter
            t = self.turb
            if t["inserting"]:
                t["insert_t"] += dt / insert_time
                if t["insert_t"] >= 1.0:
                    t["insert_t"] = 1.0
                    t["inserting"] = False
                    t["step"] = 1
                    self.msg = "Vial terpasang di turbidimeter. Klik Ukur NTU untuk membaca nilai."
                    self._sync_buttons()
            if t["scanning"]:
                t["scan_t"] += dt / scan_time
                if t["scan_t"] >= 1.0:
                    t["scan_t"] = 1.0
                    t["scanning"] = False
                    t["step"] = 2
                    t["val"] = self.game.sample.true_values["kekeruhan"]
                    self.msg = f"Kekeruhan terukur: {t['val']:.2f} NTU. Klik Catat Hasil."
                    self._sync_buttons()

            # 2) Animasi Wafting Bau
            o = self.odor_st
            if o["wafts"]:
                o["wafts"] = [w + dt / 0.65 for w in o["wafts"] if w + dt / 0.65 < 1.0]
            if self.holding_waft and self.param["key"] == "bau" and not o["detected"]:
                o["progress"] = min(1.0, o["progress"] + dt * waft_hold_rate)
                if not o["wafts"] or o["wafts"][-1] > 0.35:
                    o["wafts"].append(0.0)
                if o["progress"] >= 1.0:
                    o["detected"] = True
                    self.holding_waft = False
                    self.msg = f"Deteksi bau selesai: {self._odor_label()}. Klik Catat Hasil."
                    self._sync_buttons()

        # ------------------------------------------------------------------
        # Drawing helpers
        # ------------------------------------------------------------------
        def _draw_checklist(self, surf, box):
            """Kartu putih kanan: daftar 3 parameter optik/organoleptik + dot status."""
            card = pygame.Rect(box.right - 294, box.y + 142, 268, 250)
            pygame.draw.rect(surf, (238, 242, 246), card, border_radius=10)
            pygame.draw.rect(surf, (175, 184, 194), card, 1, border_radius=10)

            surf.blit(self.game.font_small.render("Hasil stasiun ini:", True, c_dark),
                      (card.x + 14, card.y + 12))
            pygame.draw.line(surf, (205, 212, 220),
                             (card.x + 12, card.y + 38), (card.right - 12, card.y + 38), 1)

            y = card.y + 50
            for idx, p in enumerate(OPTIC_PARAMS):
                row_rect = pygame.Rect(card.x + 8, y - 4, card.w - 16, 58)
                if idx == self.active_idx:
                    pygame.draw.rect(surf, (220, 232, 244), row_rect, border_radius=7)
                    pygame.draw.rect(surf, c_accent, row_rect, 1, border_radius=7)

                val = self.game.sample.measured[p["key"]]
                if val is None:
                    dot_col = (165, 172, 180)
                    val_col = (120, 128, 138)
                    val_txt = "-"
                else:
                    ok = is_in_standard(p["key"], val)
                    dot_col = (60, 175, 90) if ok else c_bad
                    val_col = (35, 130, 65) if ok else (195, 50, 45)
                    if p["key"] == "kekeruhan":
                        val_txt = f"{val:.2f} NTU"
                    elif p["key"] == "warna":
                        val_txt = f"{int(val)} TCU"
                    else:
                        val_txt = "Tdk Bau" if val == "Tidak berbau" else "Berbau"

                pygame.draw.circle(surf, dot_col, (card.x + 22, y + 11), 6)
                pygame.draw.circle(surf, (255, 255, 255), (card.x + 22, y + 11), 6, 1)

                surf.blit(self.game.font_tiny.render(p["name"], True, c_dark), (card.x + 36, y + 3))
                vt = self.game.font_tiny.render(val_txt, True, val_col)
                surf.blit(vt, (card.right - 14 - vt.get_width(), y + 3))

                pygame.draw.circle(surf, p["color"], (card.x + 41, y + 34), 4)
                surf.blit(self.game.font_tiny.render(f"Baku mutu: {p['limit_txt']}", True, (95, 105, 118)),
                          (card.x + 50, y + 25))
                y += 64

        def _draw_equipment(self, surf):
            """Area kiri: berubah sesuai tab aktif (Turbidimeter / Nessler / Wafting)."""
            pygame.draw.ellipse(surf, (182, 192, 204), pygame.Rect(148, 546, 336, 20))
            key = self.param["key"]
            if key == "kekeruhan":
                self._draw_turbidimeter_view(surf)
            elif key == "warna":
                self._draw_nessler_view(surf)
            else:
                self._draw_odor_view(surf)

        def _draw_turbidimeter_view(self, surf):
            t = self.turb
            mach = self.assets.get("turbidimeter")
            vial = self.assets.get("vial")

            if mach is not None:
                surf.blit(mach, self.turb_pos)
            else:
                pygame.draw.rect(surf, (150, 165, 180), (*self.turb_pos, 236, 186), border_radius=12)

            # LCD pembacaan NTU di layar gelap turbidimeter
            lcd = pygame.Rect(self.turb_pos[0] + 38, self.turb_pos[1] + 54, 62, 24)
            if t["scanning"]:
                txt, col = "UKUR", (255, 230, 120)
            elif t["step"] == 2 and t["val"] is not None:
                txt = f"{t['val']:.2f}"
                col = (120, 255, 150) if t["val"] <= 3.0 else (255, 130, 120)
            elif t["step"] == 1:
                txt, col = "RDY", (150, 235, 190)
            else:
                txt, col = "---", (120, 140, 155)
            lt = self.game.font_tiny.render(txt, True, col)
            surf.blit(lt, lt.get_rect(center=lcd.center))

            # Bar progres pemindaian di atas turbidimeter
            if t["scanning"]:
                bar = pygame.Rect(self.turb_pos[0] + 24, self.turb_pos[1] - 28, 188, 12)
                pygame.draw.rect(surf, (45, 52, 62), bar, border_radius=6)
                fw = max(6, round((bar.w - 4) * t["scan_t"]))
                pygame.draw.rect(surf, (95, 220, 140), (bar.x + 2, bar.y + 2, fw, bar.h - 4), border_radius=4)
                sl = self.game.font_tiny.render("Mengukur NTU...", True, c_dark)
                surf.blit(sl, sl.get_rect(midbottom=(bar.centerx, bar.y - 4)))

            # Gambar vial (di luar atau sedang meluncur masuk ke ruang baca)
            if t["step"] == 0 or t["inserting"]:
                vx, vy = self.vial_rest_pos
                clip_h = None
                if t["inserting"]:
                    p = t["insert_t"]
                    well_x, well_top_y = self.turb_pos[0] + 150, self.turb_pos[1] - 48
                    if p < 0.6:
                        u = p / 0.6
                        u = u * u * (3 - 2 * u)
                        vx = round(vx + (well_x - vx) * u)
                        vy = round(vy + (well_top_y - vy) * u - math.sin((p / 0.6) * math.pi) * 34)
                    else:
                        u = (p - 0.6) / 0.4
                        vx = well_x
                        vy = round(well_top_y + 52 * u)
                        clip_h = max(1, round(120 * (1.0 - 0.45 * u)))
                else:
                    if self.vial_rect.collidepoint(pygame.mouse.get_pos()):
                        pygame.draw.rect(surf, (255, 232, 120), self.vial_rect.inflate(8, 8), 2, border_radius=8)
                    ht = self.game.font_tiny.render("Klik vial", True, (80, 92, 106))
                    surf.blit(ht, ht.get_rect(midtop=(self.vial_rect.centerx, 560)))

                if vial is not None:
                    area = pygame.Rect(0, 0, vial.get_width(), min(vial.get_height(), clip_h)) if clip_h else None
                    surf.blit(vial, (vx, vy), area)
                else:
                    pygame.draw.rect(surf, (200, 228, 245), (vx, vy, 48, 110), border_radius=6)
            else:
                ht = self.game.font_tiny.render("Vial terpasang", True, (80, 95, 110))
                surf.blit(ht, ht.get_rect(midtop=(self.vial_rect.centerx, 560)))

        def _get_tinted_tube(self, side, color):
            key = (side, color)
            if key not in self._nessler_cache:
                mask_key = "nessler_left_mask" if side == "left" else "nessler_right_mask"
                m = self.assets.get(mask_key)
                if m is None:
                    return None
                tinted = m.copy()
                tinted.fill((*color, 255), special_flags=pygame.BLEND_RGBA_MULT)
                if len(self._nessler_cache) > 64:
                    self._nessler_cache.clear()
                self._nessler_cache[key] = tinted
            return self._nessler_cache[key]

        def _draw_nessler_view(self, surf):
            nessler = self.assets.get("nessler")
            nx, ny = self.nessler_pos
            samp_col = tcu_to_color(self._true_warna())
            std_col = tcu_to_color(self.color_st["std_tcu"])

            if nessler is not None:
                surf.blit(nessler, (nx, ny))
                lm = self._get_tinted_tube("left", samp_col)
                rm = self._get_tinted_tube("right", std_col)
                if lm is not None:
                    surf.blit(lm, (nx, ny))
                if rm is not None:
                    surf.blit(rm, (nx, ny))
                nw = nessler.get_width()
            else:
                nw = 218
                pygame.draw.rect(surf, samp_col, (nx + 24, ny + 80, 64, 170), border_radius=8)
                pygame.draw.rect(surf, std_col, (nx + 130, ny + 80, 64, 170), border_radius=8)

            # Label di atas masing-masing tabung
            l1 = self.game.font_small.render("Sampel", True, c_dark)
            l2 = self.game.font_small.render(f"Standar ({self.color_st['std_tcu']})", True, c_dark)
            surf.blit(l1, l1.get_rect(midbottom=(nx + nw // 4 + 4, ny - 8)))
            surf.blit(l2, l2.get_rect(midbottom=(nx + (3 * nw) // 4 - 4, ny - 8)))

            # Indikator kecocokan di bawah rak
            if self._color_matched():
                bt = self.game.font_small.render("Warna cocok!", True, (35, 140, 68))
            else:
                bt = self.game.font_tiny.render("Bandingkan & geser skala TCU", True, (85, 95, 108))
            surf.blit(bt, bt.get_rect(midtop=(nx + nw // 2, 560)))

        def _draw_odor_view(self, surf):
            o = self.odor_st
            beaker = self.assets.get("odor_beaker")
            waves = self.assets.get("odor_waves")
            bx, by = self.odor_beaker_rect.topleft

            if beaker is not None:
                surf.blit(beaker, (bx, by))
            else:
                pygame.draw.rect(surf, (185, 224, 248), self.odor_beaker_rect, border_radius=10)

            if not o["detected"] and self.odor_beaker_rect.collidepoint(pygame.mouse.get_pos()):
                pygame.draw.rect(surf, (255, 232, 120), self.odor_beaker_rect.inflate(8, 8), 2, border_radius=8)

            # Warna garis aroma: hijau-kuning bila berbau, biru muda bersih bila tidak berbau
            smelly = self.game.sample.true_values["bau"] != "Tidak berbau"
            wave_tint = (155, 195, 80) if smelly else (175, 215, 235)

            # Gambar garis aroma naik saat mengibaskan atau setelah terdeteksi
            show_strength = 0.85 if o["detected"] else (0.95 if o["wafts"] else o["progress"] * 0.5)
            if show_strength > 0.05:
                float_y = math.sin(self.anim_time * 4.5) * 6.0
                if waves is not None:
                    tinted = waves.copy()
                    tinted.fill((*wave_tint, 255), special_flags=pygame.BLEND_RGBA_MULT)
                    tinted.set_alpha(round(255 * min(1.0, show_strength)))
                    wx = bx + (self.odor_beaker_rect.w - tinted.get_width()) // 2
                    wy = by - tinted.get_height() - 10 + round(float_y)
                    surf.blit(tinted, (wx, wy))
                else:
                    for j in range(3):
                        x0 = bx + 42 + j * 34
                        pts = [(x0 + math.sin(self.anim_time * 5 + j + s * 0.7) * 7,
                                by - 14 - s * 11 + float_y) for s in range(7)]
                        pygame.draw.lines(surf, wave_tint, False, pts, 3)

            # Animasi garis kibasan tangan (wafting arc) melengkung di atas mulut gelas
            for wt in o["wafts"]:
                alpha = round(220 * (1.0 - wt))
                arc_surf = pygame.Surface((160, 70), pygame.SRCALPHA)
                shift = round(wt * 36)
                pts = [(20 + shift + i * 16, 46 - round(math.sin(i * 0.65) * 20) - round(wt * 14))
                       for i in range(6)]
                pygame.draw.lines(arc_surf, (90, 155, 215, alpha), False, pts, 3)
                surf.blit(arc_surf, (bx - 4, by - 78))

            # Bar progres deteksi bau di bawah beker (bersih, tidak menimpa dasar gelas)
            bar = pygame.Rect(bx + 8, 574, 132, 10)
            pygame.draw.rect(surf, (195, 204, 214), bar, border_radius=5)
            if o["progress"] > 0:
                bcol = (60, 185, 95) if o["detected"] else (105, 175, 225)
                pygame.draw.rect(surf, bcol, (bar.x, bar.y, max(6, round(bar.w * o["progress"])), bar.h), border_radius=5)

        def _draw_center_tabs_and_guide(self, surf):
            """Area tengah: 3 tab (Kekeruhan, Warna, Bau) + Panduan 1-5 dinamis sesuai tab."""
            mx, my = pygame.mouse.get_pos()
            for idx, (p, rect) in enumerate(zip(OPTIC_PARAMS, self.tab_rects)):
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

            p = self.param
            info_rect = pygame.Rect(512, 278, 412, 34)
            pygame.draw.rect(surf, (226, 232, 238), info_rect, border_radius=7)
            pygame.draw.rect(surf, (180, 188, 198), info_rect, 1, border_radius=7)
            pygame.draw.circle(surf, p["color"], (info_rect.x + 16, info_rect.centery), 7)
            info_txt = f"{p['name']} ({p['method']})  |  Baku mutu: {p['limit_txt']}"
            surf.blit(self.game.font_tiny.render(info_txt, True, c_dark), (info_rect.x + 30, info_rect.y + 9))

            x, y = 512, 328
            surf.blit(self.game.font_mid.render("Panduan", True, c_dark), (x, y))
            y += 30
            if p["key"] == "kekeruhan":
                lines = [
                    "1. Pastikan tab Kekeruhan (Turbidimeter) sedang aktif.",
                    "2. Klik Masukkan Vial (atau klik langsung vial sampel di kiri).",
                    "3. Setelah vial masuk, klik Ukur NTU untuk membaca kekeruhan.",
                    "4. Periksa nilai NTU yang muncul di layar alat & kotak status.",
                    "5. Klik Catat Hasil untuk mencatat, atau Ulangi untuk mengulang.",
                ]
            elif p["key"] == "warna":
                lines = [
                    "1. Bandingkan tabung Sampel (kiri) dengan tabung Standar (kanan).",
                    "2. Geser penggeser atau klik - / + (0–30 TCU) di kotak status bawah.",
                    "3. Samakan warna tabung kanan hingga masuk toleransi ±2 TCU.",
                    "4. Kamu bisa klik Cek Kecocokan untuk petunjuk naik/turun TCU.",
                    "5. Saat warna cocok, klik Catat Hasil untuk menyimpan hasil.",
                ]
            else:
                lines = [
                    "1. Pilih tab Bau untuk melakukan uji aroma (kibas udara).",
                    "2. Klik/tahan Kibaskan Aroma (atau klik beker / tekan SPASI).",
                    "3. Amati animasi garis aroma yang naik di atas permukaan gelas.",
                    "4. Tunggu hingga progres 100% dan kategori bau terdeteksi.",
                    "5. Klik Catat Hasil untuk mencatat, atau Ulangi untuk mengulang.",
                ]
            for line in lines:
                for sub in wrap_text(self.game.font_small, line, 412):
                    surf.blit(self.game.font_small.render(sub, True, (60, 68, 80)), (x, y))
                    y += 21
                y += 5

        def _draw_bottom_status_box(self, surf):
            """Kotak status putih tengah-kiri menyesuaikan tab (NTU / Slider TCU / Wafting Bau)."""
            rect = self.status_rect
            pygame.draw.rect(surf, (222, 228, 235), rect, border_radius=8)
            pygame.draw.rect(surf, c_line, rect, 2, border_radius=8)
            key = self.param["key"]

            if key == "kekeruhan":
                t = self.turb
                if t["step"] == 2 and t["val"] is not None:
                    top_txt = f"Kekeruhan: {t['val']:.2f} NTU"
                    ok = t["val"] <= 3.0
                    bot_txt = "Valid — klik Catat Hasil" + (" (Aman)" if ok else " (> 3 NTU)")
                    bot_col = (35, 135, 65) if ok else (195, 50, 45)
                    dot_col = (60, 190, 95) if ok else c_bad
                elif t["scanning"]:
                    top_txt = "Kekeruhan: Mengukur..."
                    bot_txt = "Membaca hamburan cahaya (NTU)"
                    bot_col = (165, 115, 20)
                    dot_col = (240, 185, 45)
                elif t["step"] == 1:
                    top_txt = "Kekeruhan: -- NTU"
                    bot_txt = "Vial terpasang — klik Ukur NTU"
                    bot_col = (70, 82, 96)
                    dot_col = (120, 175, 220)
                else:
                    top_txt = "Kekeruhan: -- NTU"
                    bot_txt = "Masukkan vial ke turbidimeter"
                    bot_col = (85, 95, 108)
                    dot_col = (165, 172, 180)
                surf.blit(self.game.font_small.render(top_txt, True, c_dark), (rect.x + 14, rect.y + 3))
                surf.blit(self.game.font_tiny.render(bot_txt, True, bot_col), (rect.x + 14, rect.y + 23))
                pygame.draw.circle(surf, dot_col, (rect.right - 20, rect.centery), 9)
                pygame.draw.circle(surf, (55, 64, 74), (rect.right - 20, rect.centery), 9, 2)

            elif key == "warna":
                mx, my = pygame.mouse.get_pos()
                val = self.color_st["std_tcu"]
                # Tombol "-" dan "+"
                for br, sym, active in (
                    (self.tcu_minus_rect, "-", val > TCU_MIN),
                    (self.tcu_plus_rect, "+", val < TCU_MAX),
                ):
                    hov = active and br.collidepoint((mx, my))
                    bg = (78, 125, 165) if hov else ((58, 96, 132) if active else (150, 158, 168))
                    pygame.draw.rect(surf, bg, br, border_radius=5)
                    pygame.draw.rect(surf, c_line, br, 1, border_radius=5)
                    st = self.game.font_small.render(sym, True, (255, 255, 255))
                    surf.blit(st, st.get_rect(center=br.center))

                # Slider 0-30 TCU
                sr = self.tcu_slider_rect
                pygame.draw.rect(surf, (185, 194, 204), sr, border_radius=6)
                u = (val - TCU_MIN) / (TCU_MAX - TCU_MIN)
                fill_w = max(6, round(sr.w * u))
                pygame.draw.rect(surf, tcu_to_color(val), (sr.x, sr.y, fill_w, sr.h), border_radius=6)
                pygame.draw.rect(surf, c_line, sr, 1, border_radius=6)
                knob_x = sr.x + round(sr.w * u)
                pygame.draw.circle(surf, (250, 252, 255), (knob_x, sr.centery), 8)
                pygame.draw.circle(surf, (45, 55, 68), (knob_x, sr.centery), 8, 2)

                # Teks TCU & status cocok
                tx = self.tcu_plus_rect.right + 10
                matched = self._color_matched()
                surf.blit(self.game.font_small.render(f"Standar: {val} TCU", True, c_dark), (tx, rect.y + 3))
                st_txt = "Cocok! Klik Catat" if matched else "Sesuaikan warna"
                st_col = (35, 135, 65) if matched else (90, 100, 112)
                surf.blit(self.game.font_tiny.render(st_txt, True, st_col), (tx, rect.y + 23))

                # Dua bulatan perbandingan warna (Sampel kiri vs Standar kanan)
                pygame.draw.circle(surf, tcu_to_color(self._true_warna()), (rect.right - 40, rect.centery), 8)
                pygame.draw.circle(surf, (55, 64, 74), (rect.right - 40, rect.centery), 8, 1)
                pygame.draw.circle(surf, tcu_to_color(val), (rect.right - 18, rect.centery), 8)
                pygame.draw.circle(surf, (35, 150, 70) if matched else (55, 64, 74),
                                   (rect.right - 18, rect.centery), 8, 2)

            else:  # bau
                o = self.odor_st
                if o["detected"]:
                    smelly = self.game.sample.true_values["bau"] != "Tidak berbau"
                    top_txt = f"Hasil: {self._odor_label()}"
                    bot_txt = "Deteksi selesai — klik Catat Hasil"
                    bot_col = (195, 50, 45) if smelly else (35, 135, 65)
                    dot_col = c_bad if smelly else (60, 190, 95)
                else:
                    pct = round(o["progress"] * 100)
                    top_txt = f"Uji Aroma: {pct}%"
                    bot_txt = "Klik/tahan Kibaskan Aroma untuk mendeteksi"
                    bot_col = (80, 92, 106)
                    dot_col = (120, 175, 220) if pct > 0 else (165, 172, 180)
                surf.blit(self.game.font_small.render(top_txt, True, c_dark), (rect.x + 14, rect.y + 3))
                surf.blit(self.game.font_tiny.render(bot_txt, True, bot_col), (rect.x + 14, rect.y + 23))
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

    return OpticOrganolepticModal
