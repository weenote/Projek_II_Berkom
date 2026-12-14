"""
spectro_modal.py
Modul minigame Spektrofotometer UV-Vis (Table 2 Kiri - Logam & Kimia)
untuk pygame / pygame-ce.

Mengikuti tata letak dan gaya visual UI "Titrasi Zat Organik":
  - Header atas: Judul, tombol Back to Lab [ESC], dan sub-instruksi 1 baris
  - Area kiri: Sprite mesin Spektrofotometer (tutup buka/tutup) + kuvet interaktif
  - Area tengah: 5 tab parameter (NO3, NO2, Cr6+, Fe, Mn) + Panduan 1-5
  - Area kanan: Kartu "Hasil stasiun ini:" dengan dot status (abu-abu / hijau / merah)
  - Baris bawah: 4 elemen sejajar (Tombol Aksi, Kotak Status + kontrol λ, Record Result, Ulangi)
"""

import math
import os

import pygame


# Spesifikasi 5 parameter UV-Vis (urut sesuai spesifikasi)
SPECTRO_PARAMS = [
    {
        "key": "nitrat",
        "tab": "NO3",
        "name": "Nitrat (NO3)",
        "limit": 20.0,
        "limit_txt": "maks 20 mg/L",
        "target_nm": 410,
        "color_name": "kuning keemasan",
        "color": (235, 198, 40),
        "cuvette_file": "cuvette_nitrat.png",
    },
    {
        "key": "nitrit",
        "tab": "NO2",
        "name": "Nitrit (NO2)",
        "limit": 3.0,
        "limit_txt": "maks 3 mg/L",
        "target_nm": 520,
        "color_name": "magenta/pink",
        "color": (225, 65, 200),
        "cuvette_file": "cuvette_nitrit.png",
    },
    {
        "key": "kromium6",
        "tab": "Cr6+",
        "name": "Kromium VI (Cr6+)",
        "limit": 0.01,
        "limit_txt": "maks 0.01 mg/L",
        "target_nm": 540,
        "color_name": "ungu kemerahan",
        "color": (165, 62, 110),
        "cuvette_file": "cuvette_kromium6.png",
    },
    {
        "key": "besi",
        "tab": "Fe",
        "name": "Besi Terlarut (Fe)",
        "limit": 0.2,
        "limit_txt": "maks 0.2 mg/L",
        "target_nm": 510,
        "color_name": "jingga kemerahan",
        "color": (230, 92, 42),
        "cuvette_file": "cuvette_besi.png",
    },
    {
        "key": "mangan",
        "tab": "Mn",
        "name": "Mangan Terlarut (Mn)",
        "limit": 0.1,
        "limit_txt": "maks 0.1 mg/L",
        "target_nm": 525,
        "color_name": "ungu kecokelatan",
        "color": (138, 86, 82),
        "cuvette_file": "cuvette_mangan.png",
    },
]

# --- Pengaturan Default (bisa di-override dari bagian atas water_lab_game.py) ---
WL_MIN = 400
WL_MAX = 600
WL_STEP = 5
INSERT_TIME = 0.45   # durasi animasi memasukkan kuvet (detik)
SCAN_TIME = 0.65     # durasi pemindaian UV-Vis (detik)
CLEAR_COLOR = (182, 224, 248)

_SPECTRO_ASSETS = {}


def load_spectro_assets(asset_folder):
    """Muat & skalakan sprite transparan spektrofotometer dan kuvet (sekali)."""
    if _SPECTRO_ASSETS:
        return _SPECTRO_ASSETS

    def _load_scaled(filename, target_w):
        path = os.path.join(asset_folder, filename)
        if not os.path.exists(path):
            return None
        try:
            raw = pygame.image.load(path).convert_alpha()
        except pygame.error as exc:
            print("Gagal memuat aset spektro:", filename, exc)
            return None
        s = target_w / raw.get_width()
        size = (round(target_w), max(1, round(raw.get_height() * s)))
        return pygame.transform.smoothscale(raw, size)

    for key, fname, tw in (
        ("spectro_open", "spectro_open.png", 248),
        ("spectro_closed", "spectro_closed.png", 248),
        ("cuvette_clear", "cuvette_clear.png", 56),
    ):
        img = _load_scaled(fname, tw)
        if img is not None:
            _SPECTRO_ASSETS[key] = img

    for p in SPECTRO_PARAMS:
        img = _load_scaled(p["cuvette_file"], 56)
        if img is not None:
            _SPECTRO_ASSETS[p["key"]] = img

    return _SPECTRO_ASSETS


def _lerp_color(c0, c1, t):
    t = max(0.0, min(1.0, t))
    return tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))


def _format_mg(key, val):
    if key == "kromium6":
        return f"{val:.3f}"
    return f"{val:.2f}"


def make_spectro_modal_class(base_cls, button_cls, helpers):
    """Bangun kelas UVVisSpectroModal yang mewarisi StationModal game utama."""
    wrap_text = helpers["wrap_text"]
    is_in_standard = helpers["is_in_standard"]
    images_folder = helpers.get("images_folder", helpers["asset_folder"])
    cfg = helpers.get("config", {})
    wl_min = cfg.get("SPECTRO_WL_MIN", WL_MIN)
    wl_max = cfg.get("SPECTRO_WL_MAX", WL_MAX)
    wl_step = cfg.get("SPECTRO_WL_STEP", WL_STEP)
    insert_time = max(0.05, float(cfg.get("SPECTRO_INSERT_TIME", INSERT_TIME)))
    scan_time = max(0.05, float(cfg.get("SPECTRO_SCAN_TIME", SCAN_TIME)))
    c_ok = helpers["C_OK"]
    c_bad = helpers["C_BAD"]
    c_warn = helpers["C_WARN"]
    c_line = helpers["C_PANEL_LINE"]
    c_dark = helpers["C_DARK_TEXT"]
    c_accent = helpers["C_ACCENT"]

    class UVVisSpectroModal(base_cls):
        title = "Analisis Logam & Kimia"

        # Tahap per parameter:
        #   0 = kosong (kuvet jernih, siap ditetesi reagen)
        #   1 = reagen diteteskan (kuvet berwarna, siap dimasukkan)
        #   2 = kuvet di dalam & tutup tertutup (siap atur λ dan scan)
        #   3 = selesai scan (valid jika λ == target_nm)
        def __init__(self, game):
            super().__init__(game)
            self.assets = load_spectro_assets(images_folder)

            # Pilih tab pertama yang belum terukur (atau NO3 jika semua sudah terukur)
            self.active_idx = 0
            for idx, p in enumerate(SPECTRO_PARAMS):
                if not self.measured(p["key"]):
                    self.active_idx = idx
                    break

            # State terpisah per parameter supaya pindah tab tidak menghilangkan progres
            self.states = {}
            for p in SPECTRO_PARAMS:
                self.states[p["key"]] = self._fresh_state()

            # Animasi visual untuk parameter aktif
            self.drops = []         # tetesan reagen jatuh ke kuvet (0..1)
            self.anim_time = 0.0

            # Geometri area visual kiri (selaras dengan BOX = (120, 90, 1126, 588))
            self.machine_x = 152
            self.machine_bottom_y = 556
            self.cuvette_rest_pos = (420, 372)  # (x, y) kuvet berdiri di samping mesin
            self.cuvette_rect = pygame.Rect(420, 372, 56, 184)

            # 5 tombol tab parameter di area tengah atas
            self.tab_rects = [
                pygame.Rect(512 + i * 84, 232, 78, 34) for i in range(len(SPECTRO_PARAMS))
            ]

            # Baris bawah: 4 elemen sejajar persis gaya UI Titrasi (y = 612, h = 44)
            self.action_btn = button_cls((152, 612, 214, 44), "Tetes Reagen", color=c_accent)
            self.status_rect = pygame.Rect(378, 612, 422, 44)
            self.wl_minus_rect = pygame.Rect(386, 619, 26, 30)
            self.wl_plus_rect = pygame.Rect(482, 619, 26, 30)
            self.rec_btn = button_cls((812, 612, 210, 44), "Catat Hasil", enabled=False, color=c_ok)
            self.reset_btn = button_cls((1034, 612, 160, 44), "Ulangi", color=c_warn)

            self.msg = self._default_msg()
            self._sync_buttons()

        @staticmethod
        def _fresh_state():
            return {
                "step": 0,            # 0=clear, 1=reagent, 2=inserted, 3=scanned
                "wavelength": 450,    # default di rentang 400..600 nm (step 5)
                "reagent_t": 0.0,     # animasi transisi warna kuvet (0..1)
                "insert_t": 0.0,      # animasi memasukkan kuvet (0..1)
                "inserting": False,
                "scanning": False,
                "scan_t": 0.0,
                "scanned_val": None,
                "scan_valid": False,
                "scan_note": "",
            }

        @property
        def param(self):
            return SPECTRO_PARAMS[self.active_idx]

        @property
        def st(self):
            return self.states[self.param["key"]]

        def _default_msg(self):
            p = self.param
            if self.measured(p["key"]):
                return f"{p['name']} sudah tercatat. Pilih parameter lain atau ulangi untuk latihan."
            return f"Uji {p['name']}: teteskan reagen, masukkan kuvet, atur ke {p['target_nm']} nm, lalu Ukur."

        def _sync_buttons(self):
            s = self.st
            if s["inserting"]:
                self.action_btn.label = "Memasukkan..."
                self.action_btn.enabled = False
            elif s["scanning"]:
                self.action_btn.label = "Memindai..."
                self.action_btn.enabled = False
            elif s["step"] == 0:
                self.action_btn.label = "Tetes Reagen"
                self.action_btn.enabled = True
            elif s["step"] == 1:
                self.action_btn.label = "Masukkan Kuvet"
                self.action_btn.enabled = True
            else:
                self.action_btn.label = "Ukur Sampel"
                self.action_btn.enabled = True

            self.rec_btn.enabled = (
                s["step"] == 3
                and s["scan_valid"]
                and not s["scanning"]
                and not s["inserting"]
            )
            self.reset_btn.enabled = not s["inserting"] and not s["scanning"]

        # ------------------------------------------------------------------
        # Actions
        # ------------------------------------------------------------------
        def _select_tab(self, idx):
            if idx == self.active_idx or not (0 <= idx < len(SPECTRO_PARAMS)):
                return
            self.active_idx = idx
            self.drops.clear()
            self.msg = self._default_msg()
            self._sync_buttons()

        def _step_action(self):
            s = self.st
            p = self.param
            if s["inserting"] or s["scanning"]:
                return
            if s["step"] == 0:
                s["step"] = 1
                self.drops.append((0.0, p["color"]))
                self.msg = f"Reagen {p['tab']} diteteskan ({p['color_name']}). Masukkan kuvet ke alat."
            elif s["step"] == 1:
                s["inserting"] = True
                s["insert_t"] = 0.0
                self.msg = "Memasukkan kuvet ke kompartemen Spektrofotometer..."
            else:
                s["scanning"] = True
                s["scan_t"] = 0.0
                s["scan_valid"] = False
                s["scanned_val"] = None
                self.msg = f"Mengukur sampel {p['tab']} pada {s['wavelength']} nm..."
            self._sync_buttons()

        def _adjust_wavelength(self, delta):
            s = self.st
            if s["scanning"]:
                return
            new_wl = max(wl_min, min(wl_max, s["wavelength"] + delta))
            if new_wl != s["wavelength"]:
                s["wavelength"] = new_wl
                # Jika sebelumnya sudah scan, ubah λ mengharuskan scan ulang
                if s["step"] == 3:
                    s["step"] = 2
                    s["scan_valid"] = False
                    s["scanned_val"] = None
                    s["scan_note"] = "Panjang gelombang diubah: klik Ukur."
                self._sync_buttons()

        def _finish_scan(self):
            s = self.st
            p = self.param
            s["scanning"] = False
            s["step"] = 3
            diff = abs(s["wavelength"] - p["target_nm"])
            if diff == 0:
                val = self.game.sample.true_values[p["key"]]
                s["scanned_val"] = val
                s["scan_valid"] = True
                s["scan_note"] = "Valid! Klik Catat Hasil."
                self.msg = f"Hasil {p['name']}: {_format_mg(p['key'], val)} mg/L pada {p['target_nm']} nm. Klik Catat Hasil."
            else:
                # Bacaan lemah/tidak valid karena di luar puncak serapan target
                true_val = self.game.sample.true_values[p["key"]]
                attenuation = math.exp(-((diff / 35.0) ** 2))
                s["scanned_val"] = round(true_val * attenuation, 3)
                s["scan_valid"] = False
                s["scan_note"] = f"Salah! Target {p['target_nm']} nm."
                self.msg = f"Panjang gelombang {s['wavelength']} nm tidak tepat! Atur ke {p['target_nm']} nm lalu Ukur ulang."
            self._sync_buttons()

        def _record(self):
            s = self.st
            p = self.param
            if not (s["step"] == 3 and s["scan_valid"]):
                return
            val = self.game.sample.true_values[p["key"]]
            self.game.record_station(p["key"], f"{p['name']} tercatat: {_format_mg(p['key'], val)} mg/L.")
            # Cek apakah seluruh 5 parameter sudah tercatat
            if all(self.measured(item["key"]) for item in SPECTRO_PARAMS):
                self.done = True
                return
            # Pindah otomatis ke parameter berikutnya yang belum diuji
            for offset in range(1, len(SPECTRO_PARAMS) + 1):
                nxt = (self.active_idx + offset) % len(SPECTRO_PARAMS)
                if not self.measured(SPECTRO_PARAMS[nxt]["key"]):
                    self._select_tab(nxt)
                    break

        def _reset_active(self):
            key = self.param["key"]
            self.states[key] = self._fresh_state()
            self.drops.clear()
            self.msg = f"Kuvet {self.param['tab']} dikosongkan. Siap diuji ulang."
            self._sync_buttons()

        # ------------------------------------------------------------------
        # Separated lifecycle methods: handle_event(), update(), draw()
        # ------------------------------------------------------------------
        def handle_event(self, event):
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_LEFT, pygame.K_MINUS, pygame.K_KP_MINUS):
                    self._adjust_wavelength(-wl_step)
                    return
                if event.key in (pygame.K_RIGHT, pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                    self._adjust_wavelength(wl_step)
                    return
                if pygame.K_1 <= event.key <= pygame.K_5:
                    self._select_tab(event.key - pygame.K_1)
                    return
                return

            if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                return
            pos = event.pos

            # 1) Klik tab parameter (NO3, NO2, Cr6+, Fe, Mn)
            for idx, rect in enumerate(self.tab_rects):
                if rect.collidepoint(pos):
                    self._select_tab(idx)
                    return

            # 2) Klik kontrol panjang gelombang "-" dan "+"
            if self.wl_minus_rect.collidepoint(pos):
                self._adjust_wavelength(-wl_step)
                return
            if self.wl_plus_rect.collidepoint(pos):
                self._adjust_wavelength(wl_step)
                return

            # 3) Klik kuvet langsung di area kiri (tetes reagen / masukkan kuvet)
            if self.st["step"] in (0, 1) and not self.st["inserting"] and self.cuvette_rect.collidepoint(pos):
                self._step_action()
                return

            # 4) Klik 3 tombol utama baris bawah
            if self.action_btn.hit(pos):
                self._step_action()
            elif self.rec_btn.hit(pos):
                self._record()
            elif self.reset_btn.hit(pos):
                self._reset_active()

        def key_action(self, key):
            if key == pygame.K_SPACE:
                self._step_action()
                return True
            return False

        def update(self, dt):
            self.anim_time += dt
            if self.drops:
                self.drops = [(t + dt / 0.22, col) for t, col in self.drops if t + dt / 0.22 < 1.0]

            s = self.st
            # Transisi warna kuvet halus saat reagen diteteskan
            target_reag = 1.0 if s["step"] >= 1 else 0.0
            if s["reagent_t"] < target_reag:
                s["reagent_t"] = min(1.0, s["reagent_t"] + dt / 0.45)
            elif s["reagent_t"] > target_reag:
                s["reagent_t"] = max(0.0, s["reagent_t"] - dt / 0.25)

            # Animasi memasukkan kuvet ke dalam slot spektrofotometer
            if s["inserting"]:
                s["insert_t"] += dt / insert_time
                if s["insert_t"] >= 1.0:
                    s["insert_t"] = 1.0
                    s["inserting"] = False
                    s["step"] = 2
                    s["scan_note"] = f"Atur ke {self.param['target_nm']} nm lalu Ukur."
                    self.msg = f"Kuvet masuk & tutup tertutup. Atur ke {self.param['target_nm']} nm lalu klik Ukur Sampel."
                    self._sync_buttons()

            # Animasi proses pemindaian UV-Vis
            if s["scanning"]:
                s["scan_t"] += dt / scan_time
                if s["scan_t"] >= 1.0:
                    s["scan_t"] = 1.0
                    self._finish_scan()

        # ------------------------------------------------------------------
        # Drawing helpers
        # ------------------------------------------------------------------
        def _draw_checklist(self, surf, box):
            """Kartu putih kanan: daftar 5 parameter dengan dot status abu-abu / hijau / merah."""
            card = pygame.Rect(box.right - 294, box.y + 142, 268, 356)
            pygame.draw.rect(surf, (238, 242, 246), card, border_radius=10)
            pygame.draw.rect(surf, (175, 184, 194), card, 1, border_radius=10)

            surf.blit(self.game.font_small.render("Hasil stasiun ini:", True, c_dark),
                      (card.x + 14, card.y + 12))
            pygame.draw.line(surf, (205, 212, 220),
                             (card.x + 12, card.y + 38), (card.right - 12, card.y + 38), 1)

            y = card.y + 48
            for idx, p in enumerate(SPECTRO_PARAMS):
                row_rect = pygame.Rect(card.x + 8, y - 4, card.w - 16, 56)
                if idx == self.active_idx:
                    pygame.draw.rect(surf, (220, 232, 244), row_rect, border_radius=7)
                    pygame.draw.rect(surf, c_accent, row_rect, 1, border_radius=7)

                val = self.game.sample.measured[p["key"]]
                if val is None:
                    dot_col = (165, 172, 180)  # abu-abu = belum diuji
                    val_col = (120, 128, 138)
                    val_txt = "-"
                elif is_in_standard(p["key"], val):
                    dot_col = (60, 175, 90)    # hijau = aman
                    val_col = (35, 130, 65)
                    val_txt = f"{_format_mg(p['key'], val)} mg/L"
                else:
                    dot_col = c_bad            # merah = melebihi batas
                    val_col = (195, 50, 45)
                    val_txt = f"{_format_mg(p['key'], val)} mg/L"

                # Dot indikator status
                pygame.draw.circle(surf, dot_col, (card.x + 22, y + 10), 6)
                pygame.draw.circle(surf, (255, 255, 255), (card.x + 22, y + 10), 6, 1)

                # Nama parameter & nilai kanan
                surf.blit(self.game.font_tiny.render(p["name"], True, c_dark), (card.x + 36, y + 2))
                vt = self.game.font_tiny.render(val_txt, True, val_col)
                surf.blit(vt, (card.right - 14 - vt.get_width(), y + 2))

                # Sub-info baku mutu + target nm + swatch warna
                pygame.draw.circle(surf, p["color"], (card.x + 41, y + 32), 4)
                sub = f"{p['limit_txt']}  |  {p['target_nm']} nm"
                surf.blit(self.game.font_tiny.render(sub, True, (95, 105, 118)), (card.x + 50, y + 23))
                y += 60

        def _draw_equipment(self, surf):
            """Area kiri: sprite mesin Spektrofotometer (open/closed) + kuvet interaktif."""
            s = self.st
            p = self.param
            lid_closed = s["step"] >= 2 and not s["inserting"]
            key_img = "spectro_closed" if lid_closed else "spectro_open"
            machine = self.assets.get(key_img)

            # Alas meja halus di bawah alat
            base_rect = pygame.Rect(148, self.machine_bottom_y - 10, 344, 20)
            pygame.draw.ellipse(surf, (182, 192, 204), base_rect)

            if machine is not None:
                my = self.machine_bottom_y - machine.get_height()
                surf.blit(machine, (self.machine_x, my))
                # Layar kecil live di LCD spektrofotometer
                self._draw_lcd_overlay(surf)
            else:
                # Fallback prosedural jika PNG tidak ditemukan
                r = pygame.Rect(self.machine_x, self.machine_bottom_y - 200, 240, 200)
                pygame.draw.rect(surf, (130, 145, 160), r, border_radius=12)
                pygame.draw.rect(surf, (45, 52, 62), r, 2, border_radius=12)

            # Indikator bar scan di atas mesin saat memindai
            if s["scanning"]:
                bar_bg = pygame.Rect(self.machine_x + 24, self.machine_bottom_y - 254, 200, 14)
                pygame.draw.rect(surf, (40, 48, 58), bar_bg, border_radius=7)
                fill_w = max(8, round((bar_bg.w - 4) * s["scan_t"]))
                pygame.draw.rect(surf, (90, 225, 130), (bar_bg.x + 2, bar_bg.y + 2, fill_w, bar_bg.h - 4), border_radius=5)
                lbl = self.game.font_tiny.render(f"UV-Vis {s['wavelength']} nm...", True, c_dark)
                surf.blit(lbl, lbl.get_rect(midbottom=(bar_bg.centerx, bar_bg.y - 4)))

            # Gambar kuvet (saat di luar alat atau sedang animasi dimasukkan)
            if s["step"] < 2 or s["inserting"]:
                self._draw_cuvette(surf)
            else:
                # Keterangan kecil di posisi dudukan kuvet kosong
                lbl = self.game.font_tiny.render("Kuvet di dalam", True, (95, 105, 118))
                surf.blit(lbl, lbl.get_rect(midbottom=(self.cuvette_rect.centerx, self.machine_bottom_y + 16)))

            # Tetesan reagen jatuh ke mulut kuvet
            for prog, col in self.drops:
                dx = self.cuvette_rect.centerx
                y0 = self.cuvette_rect.y - 36
                y1 = self.cuvette_rect.y + 24
                dy = round(y0 + (y1 - y0) * (prog * prog))
                pygame.draw.circle(surf, col, (dx, dy), 5)
                pygame.draw.circle(surf, (255, 255, 255), (dx - 1, dy - 1), 2)

        def _draw_lcd_overlay(self, surf):
            """Tampilan panjang gelombang & status tepat di tengah layar LCD datar mesin."""
            s = self.st
            lcd = pygame.Rect(self.machine_x + 131, self.machine_bottom_y - 118, 88, 36)
            wl_txt = self.game.font_tiny.render(f"{s['wavelength']} nm", True, (22, 46, 26))
            surf.blit(wl_txt, wl_txt.get_rect(midtop=(lcd.centerx, lcd.y + 3)))
            if s["scanning"]:
                dots = "." * (1 + int(self.anim_time * 6) % 3)
                st_txt = self.game.font_tiny.render(f"UKUR{dots}", True, (45, 58, 22))
            elif s["step"] == 3 and s["scanned_val"] is not None:
                val_s = _format_mg(self.param["key"], s["scanned_val"])
                col = (18, 52, 24) if s["scan_valid"] else (120, 32, 24)
                st_txt = self.game.font_tiny.render(val_s, True, col)
            elif s["step"] == 2:
                st_txt = self.game.font_tiny.render("SIAP", True, (22, 52, 28))
            else:
                st_txt = self.game.font_tiny.render("BUKA", True, (42, 62, 40))
            surf.blit(st_txt, st_txt.get_rect(midbottom=(lcd.centerx, lcd.bottom - 3)))

        def _draw_cuvette(self, surf):
            s = self.st
            p = self.param
            clear_img = self.assets.get("cuvette_clear")
            color_img = self.assets.get(p["key"])

            # Hitung posisi & skala saat animasi masuk ke kompartemen
            cx, cy = self.cuvette_rest_pos
            scale = 1.0
            clip_h = None
            if s["inserting"]:
                t = s["insert_t"]
                # Fase 1 (0..0.55): melengkung ke atas slot; Fase 2 (0.55..1.0): turun lurus ke slot
                slot_x, slot_top_y = self.machine_x + 46, self.machine_bottom_y - 266
                if t < 0.55:
                    u = t / 0.55
                    u_smooth = u * u * (3 - 2 * u)
                    cx = round(cx + (slot_x - cx) * u_smooth)
                    arc = math.sin(u * math.pi) * 38
                    cy = round(cy + (slot_top_y - cy) * u_smooth - arc)
                    scale = 1.0 - 0.28 * u_smooth
                else:
                    u = (t - 0.55) / 0.45
                    cx = slot_x
                    cy = round(slot_top_y + 92 * u)
                    scale = 0.72
                    clip_h = max(1, round(184 * scale * (1.0 - 0.78 * u)))

            # Hover highlight lembut saat kuvet bisa diklik
            hover = (not s["inserting"]) and self.cuvette_rect.collidepoint(pygame.mouse.get_pos())
            if hover:
                hl = self.cuvette_rect.inflate(10, 10)
                pygame.draw.rect(surf, (255, 232, 120), hl, 2, border_radius=8)

            if clear_img is not None:
                w = max(1, round(clear_img.get_width() * scale))
                h = max(1, round(clear_img.get_height() * scale))
                base = pygame.transform.smoothscale(clear_img, (w, h)) if scale != 1.0 else clear_img
                area = pygame.Rect(0, 0, w, min(h, clip_h)) if clip_h is not None else None
                surf.blit(base, (cx, cy), area)
                if color_img is not None and s["reagent_t"] > 0.01:
                    col_surf = pygame.transform.smoothscale(color_img, (w, h)) if scale != 1.0 else color_img.copy()
                    col_surf.set_alpha(round(s["reagent_t"] * 255))
                    surf.blit(col_surf, (cx, cy), area)
            else:
                col = _lerp_color(CLEAR_COLOR, p["color"], s["reagent_t"])
                r = pygame.Rect(cx, cy + 40, round(52 * scale), round(140 * scale))
                pygame.draw.rect(surf, col, r, border_radius=6)
                pygame.draw.rect(surf, (50, 58, 68), r, 2, border_radius=6)

            if not s["inserting"]:
                hint = "Klik: tetes" if s["step"] == 0 else "Klik: masukkan"
                ht = self.game.font_tiny.render(hint, True, (80, 92, 106))
                surf.blit(ht, ht.get_rect(midtop=(self.cuvette_rect.centerx, self.machine_bottom_y + 4)))

        def _draw_center_tabs_and_guide(self, surf):
            """Area tengah: 5 tab parameter (NO3, NO2, Cr6+, Fe, Mn) + Panduan 1-5."""
            mx, my = pygame.mouse.get_pos()
            for idx, (p, rect) in enumerate(zip(SPECTRO_PARAMS, self.tab_rects)):
                active = idx == self.active_idx
                hover = rect.collidepoint((mx, my))
                val = self.game.sample.measured[p["key"]]

                bg = (52, 74, 98) if active else ((74, 88, 104) if hover else (210, 218, 226))
                fg = (255, 255, 255) if (active or hover) else c_dark
                pygame.draw.rect(surf, bg, rect, border_radius=7)
                border_col = (255, 230, 120) if active else c_line
                pygame.draw.rect(surf, border_col, rect, 2 if active else 1, border_radius=7)

                # Garis aksen warna larutan di bagian bawah tab
                pygame.draw.rect(surf, p["color"], (rect.x + 8, rect.bottom - 5, rect.w - 16, 3), border_radius=2)

                # Dot status mini di pojok kanan atas tab jika sudah tercatat
                if val is not None:
                    dc = (80, 210, 110) if is_in_standard(p["key"], val) else c_bad
                    pygame.draw.circle(surf, dc, (rect.right - 9, rect.y + 9), 4)

                lbl = self.game.font_small.render(p["tab"], True, fg)
                surf.blit(lbl, lbl.get_rect(center=(rect.centerx, rect.centery - 1)))

            # Strip info singkat parameter aktif
            p = self.param
            info_rect = pygame.Rect(512, 276, 414, 34)
            pygame.draw.rect(surf, (226, 232, 238), info_rect, border_radius=7)
            pygame.draw.rect(surf, (180, 188, 198), info_rect, 1, border_radius=7)
            pygame.draw.circle(surf, p["color"], (info_rect.x + 16, info_rect.centery), 7)
            pygame.draw.circle(surf, (60, 68, 78), (info_rect.x + 16, info_rect.centery), 7, 1)
            info_txt = f"{p['name']}  |  Target {p['target_nm']} nm ({p['color_name']})"
            surf.blit(self.game.font_tiny.render(info_txt, True, c_dark), (info_rect.x + 30, info_rect.y + 9))

            # Panduan bernomor 1-5 (gaya sama persis dengan Titrasi)
            x, y = 512, 326
            surf.blit(self.game.font_mid.render("Panduan", True, c_dark), (x, y))
            y += 30
            lines = [
                "1. Pilih tab parameter uji (NO3, NO2, Cr6+, Fe, atau Mn) di atas.",
                "2. Klik Tetes Reagen (atau klik kuvet) untuk memberi pereaksi warna.",
                "3. Klik Masukkan Kuvet agar kuvet masuk ke slot dan tutup tertutup.",
                "4. Atur panjang gelombang (- / +) sesuai target, lalu klik Ukur Sampel.",
                "5. Klik Catat Hasil jika valid, atau Ulangi untuk mengosongkan kuvet.",
            ]
            for line in lines:
                for sub in wrap_text(self.game.font_small, line, 414):
                    surf.blit(self.game.font_small.render(sub, True, (60, 68, 80)), (x, y))
                    y += 21
                y += 5

        def _draw_bottom_status_box(self, surf):
            """Kotak status putih tengah-kiri: kontrol λ (-/+), hasil (mg/L), dan bulatan warna."""
            rect = self.status_rect
            s = self.st
            p = self.param
            pygame.draw.rect(surf, (222, 228, 235), rect, border_radius=8)
            pygame.draw.rect(surf, c_line, rect, 2, border_radius=8)

            # Tombol kecil "-" dan "+" untuk panjang gelombang (400-600 nm, step 5 nm)
            mx, my = pygame.mouse.get_pos()
            for btn_r, sym, active in (
                (self.wl_minus_rect, "-", s["wavelength"] > wl_min and not s["scanning"]),
                (self.wl_plus_rect, "+", s["wavelength"] < wl_max and not s["scanning"]),
            ):
                hov = active and btn_r.collidepoint((mx, my))
                bg = (78, 125, 165) if hov else ((58, 96, 132) if active else (150, 158, 168))
                pygame.draw.rect(surf, bg, btn_r, border_radius=5)
                pygame.draw.rect(surf, c_line, btn_r, 1, border_radius=5)
                t = self.game.font_small.render(sym, True, (255, 255, 255))
                surf.blit(t, t.get_rect(center=btn_r.center))

            # Teks panjang gelombang aktif
            wl_col = (30, 130, 65) if s["wavelength"] == p["target_nm"] else c_dark
            wl_lbl = self.game.font_small.render(f"{s['wavelength']} nm", True, wl_col)
            wl_cx = (self.wl_minus_rect.right + self.wl_plus_rect.left) // 2
            surf.blit(wl_lbl, wl_lbl.get_rect(center=(wl_cx, rect.centery)))

            # Garis pemisah vertikal
            div_x = self.wl_plus_rect.right + 10
            pygame.draw.line(surf, (175, 184, 194), (div_x, rect.y + 6), (div_x, rect.bottom - 6), 1)

            # Teks hasil bacaan (mg/L) + status singkat
            tx = div_x + 10
            if s["step"] == 3 and s["scanned_val"] is not None:
                val_str = f"Hasil: {_format_mg(p['key'], s['scanned_val'])} mg/L"
                note = s["scan_note"]
                note_col = (35, 135, 65) if s["scan_valid"] else (195, 50, 45)
            elif s["scanning"]:
                val_str = "Hasil: Memindai..."
                note = f"Mengukur absorbansi {s['wavelength']} nm"
                note_col = (165, 115, 20)
            elif s["step"] == 2:
                val_str = "Hasil: -- mg/L"
                note = s["scan_note"] or f"Atur {p['target_nm']} nm lalu Ukur"
                note_col = (70, 82, 96)
            elif s["step"] == 1:
                val_str = "Hasil: -- mg/L"
                note = "Kuvet siap dimasukkan"
                note_col = (70, 82, 96)
            else:
                val_str = "Hasil: -- mg/L"
                note = "Siap ditetesi reagen"
                note_col = (85, 95, 108)

            surf.blit(self.game.font_small.render(val_str, True, c_dark), (tx, rect.y + 3))
            surf.blit(self.game.font_tiny.render(note, True, note_col), (tx, rect.y + 23))

            # Bulatan indikator warna sampel di kanan kotak status
            sample_col = _lerp_color(CLEAR_COLOR, p["color"], s["reagent_t"])
            dot_center = (rect.right - 20, rect.centery)
            pygame.draw.circle(surf, sample_col, dot_center, 10)
            pygame.draw.circle(surf, (55, 64, 74), dot_center, 10, 2)

        def draw(self, surf):
            self._base_panel(surf, self.title, self.msg)
            self._draw_equipment(surf)
            self._draw_center_tabs_and_guide(surf)
            self._draw_bottom_status_box(surf)
            self.action_btn.draw(surf, self.game.font_small)
            self.rec_btn.draw(surf, self.game.font_small)
            self.reset_btn.draw(surf, self.game.font_small)

    return UVVisSpectroModal
