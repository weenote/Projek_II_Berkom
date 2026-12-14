"""
microbio_modal.py
Modul minigame "Mikrobiologi" (Table 2 Kanan) dengan mekanisme
Buka - Sebar (L-spreader) - Tutup - Inkubasi 37°C - Periksa & Catat
untuk pygame / pygame-ce.

State machine:
  1. PREP        : Buka tutup cawan E. coli / Coliform, gosok sampel air dengan
                   L-spreader hingga sebaran 100%, lalu tutup kembali.
                   Membuka "Kontrol steril" langsung memicu kontaminasi udara.
  2. INCUBATING  : Inkubator 37°C berjalan 0 -> 24 jam (~3.5 detik). Koloni tumbuh
                   gradual tepat di sepanjang jalur gosokan pemain.
  3. INSPECT     : Klik "Periksa Koloni" untuk menampilkan angka CFU/100 mL dan
                   mengaktifkan "Catat E. coli" serta "Catat Coliform".
"""

import math
import os
import random

import pygame


DISH_SPECS = [
    {
        "key": "ecoli",
        "label": "E. coli (agar kromogenik)",
        "short": "E. coli",
        "colony_col": (52, 56, 178),     # biru tua / ungu
        "colony_hi": (120, 128, 235),
        "sterile": False,
    },
    {
        "key": "coliform",
        "label": "Total Coliform",
        "short": "Coliform",
        "colony_col": (218, 52, 148),    # merah muda / magenta
        "colony_hi": (250, 145, 205),
        "sterile": False,
    },
    {
        "key": None,
        "label": "Kontrol steril",
        "short": "Kontrol",
        "colony_col": None,
        "colony_hi": None,
        "sterile": True,
    },
]

_MICRO_ASSETS = {}


def load_microbio_assets(asset_folder, dish_size=154):
    """Muat PNG transparan cawan terbuka, tutup kaca semi-transparan, L-spreader,
    tetesan sampel, kaca pembesar, dan bercak jamur."""
    if _MICRO_ASSETS:
        return _MICRO_ASSETS

    def _load_scaled(filename, target_w):
        path = os.path.join(asset_folder, filename)
        if not os.path.exists(path):
            return None
        try:
            raw = pygame.image.load(path).convert_alpha()
        except pygame.error as exc:
            print("Gagal memuat aset mikrobiologi:", filename, exc)
            return None
        s = target_w / raw.get_width()
        size = (round(target_w), max(1, round(raw.get_height() * s)))
        return pygame.transform.smoothscale(raw, size)

    for key, fname, tw in (
        ("petri_open", "petri_open.png", dish_size),
        ("petri_lid", "petri_lid.png", dish_size + 4),
        ("spreader", "l_spreader.png", 64),
        ("drop", "micro_drop.png", 28),
        ("magnifier", "micro_magnifier.png", 40),
        ("mold", "micro_mold.png", 36),
    ):
        img = _load_scaled(fname, tw)
        if img is not None:
            _MICRO_ASSETS[key] = img
    return _MICRO_ASSETS


def make_microbio_modal_class(base_cls, button_cls, helpers):
    """Bangun kelas MicrobioSpreadModal yang mewarisi StationModal game utama."""
    is_in_standard = helpers["is_in_standard"]
    images_folder = helpers.get("images_folder", helpers["asset_folder"])
    cfg = helpers.get("config", {})
    c_ok = helpers["C_OK"]
    c_bad = helpers["C_BAD"]
    c_warn = helpers["C_WARN"]
    c_line = helpers["C_PANEL_LINE"]
    c_dark = helpers["C_DARK_TEXT"]
    c_accent = helpers["C_ACCENT"]

    class MicrobioSpreadModal(base_cls):
        title = "Mikrobiologi"
        DISH_SIZE = 142
        DISH_R = 70
        AGAR_R = 54
        INCUBATE_SECONDS = float(cfg.get("MICROBIO_INCUBATE_TIME", 3.5))
        MAX_DRAWN_COLONIES = int(cfg.get("MICROBIO_MAX_COLONIES", 85))
        SPREAD_CELL_PX = 15       # ukuran grid sel sebaran di dalam agar
        SPREAD_TARGET_CELLS = int(cfg.get("MICROBIO_SPREAD_TARGET_CELLS", 20))

        def __init__(self, game):
            super().__init__(game)
            self.assets = load_microbio_assets(images_folder, self.DISH_SIZE)

            # Posisi pusat 3 cawan petri sejajar di tengah kiri (BOX = (120, 90, 1126, 588))
            self.dish_centers = [(248, 414), (478, 414), (708, 414)]

            # State machine: "PREP" | "INCUBATING" | "INSPECT"
            self.state = "PREP"
            self.inc_progress = 0.0
            self.inspected = False
            self.sterile_contaminated = False
            self.scrub_dish_idx = None
            self.last_scrub_pt = None
            self.cursor_hidden = False
            self.anim_time = 0.0

            # Tombol baris bawah (2 baris rapi mengikuti layar Mikrobiologi)
            self.ecoli_btn = button_cls((156, 550, 224, 40), "Catat E. coli", enabled=False, color=c_ok)
            self.col_btn = button_cls((396, 550, 224, 40), "Catat Coliform", enabled=False, color=c_ok)
            self.main_btn = button_cls((156, 606, 240, 44), "Mulai Inkubasi", color=c_accent)
            self.inspect_btn = button_cls((412, 606, 240, 44), "Periksa Koloni", enabled=False, color=c_accent)
            self.reset_btn = button_cls((668, 606, 152, 44), "Ulangi", color=c_warn)

            self.dishes = [self._new_dish(spec, center)
                           for spec, center in zip(DISH_SPECS, self.dish_centers)]

            # Jika stasiun sebelumnya sudah tercatat sebagian, langsung lanjutkan ke fase catat
            if self.measured("ecoli") or self.measured("coliform"):
                self.state = "INSPECT"
                self.inc_progress = 1.0
                self.inspected = True
                for i in (0, 1):
                    self.dishes[i]["spread"] = 1.0
                    self._seed_fallback_trails(self.dishes[i])
                    self._spawn_colonies(self.dishes[i])
                self.msg = "Lanjutkan: catat hasil koloni yang belum tercatat."
            else:
                self.msg = "Klik cawan E. coli atau Total Coliform untuk membuka tutup, lalu sebar sampel 100%."
            self._sync_buttons()

        def _new_dish(self, spec, center):
            trail = pygame.Surface((self.DISH_SIZE, self.DISH_SIZE), pygame.SRCALPHA)
            return {
                "spec": spec,
                "center": center,
                "lid_open": False,
                "lid_t": 0.0,            # 0.0 (tertutup) .. 1.0 (terbuka bergeser ke atas/samping)
                "spread": 0.0,           # 0.0 .. 1.0
                "cells": set(),          # sel grid (gx, gy) yang sudah digosok
                "dist_px": 0.0,          # total jarak gosokan
                "trail_pts": [],         # daftar (dx, dy) koordinat bekas gosokan pemain
                "trail_surf": trail,     # lapisan jejak goresan semi-transparan di atas agar
                "colonies": [],          # [(dx, dy, target_r, delay)]
                "molds": [],             # bercak jamur putih jika kontrol steril dibuka
            }

        def _lid_center_and_scale(self, dish):
            cx, cy = dish["center"]
            t = dish["lid_t"]
            u = t * t * (3.0 - 2.0 * t)
            # Tutup bergeser rapi ke atas-kanan & mengecil agar tidak menutupi agar maupun bar inkubator
            return (round(cx + 34 * u), round(cy - 102 * u)), 1.0 - 0.36 * u

        def _lid_center(self, dish):
            return self._lid_center_and_scale(dish)[0]

        def _point_in_circle(self, pos, center, radius):
            return (pos[0] - center[0]) ** 2 + (pos[1] - center[1]) ** 2 <= radius * radius

        def _sync_buttons(self):
            if self.sterile_contaminated:
                self.main_btn.label = "Terkontaminasi"
                self.main_btn.color = c_bad
                self.main_btn.enabled = False
                self.inspect_btn.enabled = False
                self.ecoli_btn.enabled = False
                self.col_btn.enabled = False
                self.reset_btn.enabled = True
                return

            self.main_btn.color = c_accent
            if self.state == "PREP":
                self.main_btn.label = "Mulai Inkubasi"
                self.main_btn.enabled = True
                self.inspect_btn.enabled = False
                self.ecoli_btn.enabled = False
                self.col_btn.enabled = False
                self.reset_btn.enabled = True
            elif self.state == "INCUBATING":
                self.main_btn.label = "Menginkubasi..."
                self.main_btn.enabled = False
                self.inspect_btn.enabled = False
                self.ecoli_btn.enabled = False
                self.col_btn.enabled = False
                self.reset_btn.enabled = False
            else:  # INSPECT
                self.main_btn.label = "Inkubasi Selesai"
                self.main_btn.enabled = False
                self.inspect_btn.enabled = not self.inspected
                self.ecoli_btn.enabled = self.inspected and not self.measured("ecoli")
                self.col_btn.enabled = self.inspected and not self.measured("coliform")
                self.reset_btn.enabled = True

        def _restore_cursor(self):
            if self.cursor_hidden:
                pygame.mouse.set_visible(True)
                self.cursor_hidden = False

        # ------------------------------------------------------------------
        # Actions & State Transitions
        # ------------------------------------------------------------------
        def _reset_all(self):
            self._restore_cursor()
            self.state = "PREP"
            self.inc_progress = 0.0
            self.inspected = False
            self.sterile_contaminated = False
            self.scrub_dish_idx = None
            self.last_scrub_pt = None
            self.dishes = [self._new_dish(spec, center)
                           for spec, center in zip(DISH_SPECS, self.dish_centers)]
            self.msg = "Cawan baru disiapkan. Buka cawan E. coli & Total Coliform, sebar 100%, lalu tutup kembali."
            self._sync_buttons()

        def _contaminate_sterile(self, dish):
            dish["lid_open"] = True
            self.sterile_contaminated = True
            self.scrub_dish_idx = None
            # Buat beberapa bercak jamur putih di dalam agar kontrol steril
            dish["molds"] = []
            for _ in range(5):
                ang = random.uniform(0, math.tau)
                rad = random.uniform(8, self.AGAR_R - 14)
                dish["molds"].append((
                    round(math.cos(ang) * rad),
                    round(math.sin(ang) * rad),
                    random.uniform(0.75, 1.15),
                ))
            self.msg = "Kontrol steril terkontaminasi! Klik Ulangi untuk mengganti cawan steril."
            self._sync_buttons()

        def _record_scrub_point(self, dish, pos):
            """Rekam titik gosokan L-spreader di dalam lingkaran agar & perbarui progres 0-100%."""
            cx, cy = dish["center"]
            dx, dy = pos[0] - cx, pos[1] - cy
            dist = math.hypot(dx, dy)
            if dist > self.AGAR_R - 3:
                return
            pt = (dx, dy)
            half = self.DISH_SIZE // 2
            prev = self.last_scrub_pt

            # Gambar jejak goresan semi-transparan di permukaan agar
            if prev is not None:
                step_d = math.hypot(pt[0] - prev[0], pt[1] - prev[1])
                if step_d < 2.0:
                    return
                dish["dist_px"] += step_d
                p0 = (round(half + prev[0]), round(half + prev[1]))
                p1 = (round(half + pt[0]), round(half + pt[1]))
                pygame.draw.line(dish["trail_surf"], (180, 225, 245, 78), p0, p1, 7)
                pygame.draw.line(dish["trail_surf"], (255, 255, 255, 65), p0, p1, 2)
                # Interpolasi titik di sepanjang segmen agar sebaran koloni rapat mengikuti goresan
                n_sub = max(1, int(step_d // 8))
                for k in range(1, n_sub + 1):
                    u = k / n_sub
                    ix = prev[0] + (pt[0] - prev[0]) * u
                    iy = prev[1] + (pt[1] - prev[1]) * u
                    dish["trail_pts"].append((ix, iy))
                    dish["cells"].add((int(ix // self.SPREAD_CELL_PX), int(iy // self.SPREAD_CELL_PX)))
            else:
                dish["trail_pts"].append(pt)
                dish["cells"].add((int(dx // self.SPREAD_CELL_PX), int(dy // self.SPREAD_CELL_PX)))
                pygame.draw.circle(dish["trail_surf"], (180, 225, 245, 72),
                                   (round(half + dx), round(half + dy)), 4)

            self.last_scrub_pt = pt
            # Hitung persentase sebaran dari kombinasi sel area tergosok + jarak tempuh gosokan
            cell_ratio = len(dish["cells"]) / self.SPREAD_TARGET_CELLS
            dist_ratio = dish["dist_px"] / 520.0
            dish["spread"] = min(1.0, max(dish["spread"], min(1.0, 0.72 * cell_ratio + 0.28 * dist_ratio)))
            if dish["spread"] >= 1.0:
                self.scrub_dish_idx = None
                self.last_scrub_pt = None
                self.msg = f"Sebaran {dish['spec']['short']} mencapai 100%! Klik cawan atau tutup kacanya untuk menutup."

        def _seed_fallback_trails(self, dish):
            if dish["trail_pts"]:
                return
            for i in range(40):
                ang = i * 0.45
                rad = (self.AGAR_R - 10) * (i / 40.0)
                dish["trail_pts"].append((math.cos(ang) * rad, math.sin(ang) * rad))

        def _spawn_colonies(self, dish):
            """Tempatkan koloni bakteri tepat pada koordinat acak bekas jalur gosokan pemain."""
            key = dish["spec"]["key"]
            if key is None:
                return
            count = min(int(self.game.sample.true_values[key]), self.MAX_DRAWN_COLONIES)
            pts = dish["trail_pts"]
            if not pts:
                self._seed_fallback_trails(dish)
                pts = dish["trail_pts"]
            colonies = []
            for _ in range(count):
                bx, by = random.choice(pts)
                ox = bx + random.uniform(-4.5, 4.5)
                oy = by + random.uniform(-4.5, 4.5)
                d = math.hypot(ox, oy)
                max_r = self.AGAR_R - 7
                if d > max_r and d > 0:
                    ox *= max_r / d
                    oy *= max_r / d
                colonies.append((
                    round(ox),
                    round(oy),
                    random.choice((3, 3, 4, 4, 5)),
                    random.uniform(0.08, 0.72),  # waktu mulai tumbuh selama inkubasi
                ))
            dish["colonies"] = colonies

        def _try_start_incubation(self):
            if self.sterile_contaminated:
                self._reset_all()
                return
            if self.state != "PREP":
                return
            # Validasi cawan E. coli & Total Coliform sudah 100% tersebar dan tertutup rapat
            for d in self.dishes[:2]:
                name = d["spec"]["short"]
                if d["spread"] < 1.0:
                    pct = round(d["spread"] * 100)
                    self.msg = f"Belum siap! Sebar sampel {name} hingga 100% dulu (saat ini {pct}%)."
                    return
                if d["lid_open"]:
                    self.msg = f"Tutup kembali cawan {name} terlebih dahulu sebelum memulai inkubasi!"
                    return
            # Siap inkubasi!
            self._restore_cursor()
            self.state = "INCUBATING"
            self.inc_progress = 0.0
            for d in self.dishes[:2]:
                self._spawn_colonies(d)
            self.msg = "Inkubasi 37°C sedang berlangsung (0 -> 24 jam)..."
            self._sync_buttons()

        def _inspect_colonies(self):
            if self.state != "INSPECT" or self.inspected or self.sterile_contaminated:
                return
            self.inspected = True
            ec = int(self.game.sample.true_values["ecoli"])
            tc = int(self.game.sample.true_values["coliform"])
            self.msg = f"Terdeteksi: E. coli = {ec} CFU/100 mL, Total Coliform = {tc} CFU/100 mL. Catat keduanya."
            self._sync_buttons()

        def _record_param(self, key, label):
            if not self.inspected or self.sterile_contaminated or self.measured(key):
                return
            val = int(self.game.sample.true_values[key])
            self.game.record_station(key, f"{label} tercatat: {val} CFU/100 mL.")
            self._sync_buttons()
            if self.measured("ecoli") and self.measured("coliform"):
                self._restore_cursor()
                self.done = True

        # ------------------------------------------------------------------
        # Separated lifecycle methods: handle_event(), update(), draw()
        # ------------------------------------------------------------------
        def handle_event(self, event):
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.scrub_dish_idx = None
                self.last_scrub_pt = None
                return

            if event.type == pygame.MOUSEMOTION:
                if self.state == "PREP" and self.scrub_dish_idx is not None:
                    d = self.dishes[self.scrub_dish_idx]
                    if d["lid_open"] and d["spread"] < 1.0:
                        self._record_scrub_point(d, event.pos)
                return

            if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
                return
            pos = event.pos

            # 1) Cek tombol aksi baris bawah
            if self.main_btn.hit(pos):
                self._try_start_incubation()
                return
            if self.inspect_btn.hit(pos):
                self._inspect_colonies()
                return
            if self.ecoli_btn.hit(pos):
                self._record_param("ecoli", "E. coli")
                return
            if self.col_btn.hit(pos):
                self._record_param("coliform", "Total Coliform")
                return
            if self.reset_btn.hit(pos):
                self._reset_all()
                return

            # 2) Interaksi dengan 3 cawan petri saat STATE PREP
            if self.state != "PREP":
                return

            for idx, dish in enumerate(self.dishes):
                cx, cy = dish["center"]
                lid_c = self._lid_center(dish)
                hit_dish = self._point_in_circle(pos, (cx, cy), self.DISH_R)
                hit_lid = dish["lid_open"] and self._point_in_circle(pos, lid_c, self.DISH_R - 4)

                # Kontrol steril disentuh -> langsung kontaminasi udara!
                if dish["spec"]["sterile"]:
                    if hit_dish and not self.sterile_contaminated:
                        self._contaminate_sterile(dish)
                        return
                    continue

                if self.sterile_contaminated:
                    continue

                # Cawan tertutup -> klik untuk membuka tutupnya (jika belum 100%)
                if not dish["lid_open"] and hit_dish:
                    if dish["spread"] < 1.0:
                        dish["lid_open"] = True
                        self.msg = f"Cawan {dish['spec']['short']} terbuka. Tahan klik & gosok di atas agar hingga 100%."
                    else:
                        self.msg = f"Cawan {dish['spec']['short']} sudah 100% tersebar dan tertutup rapat."
                    return

                # Cawan terbuka ->
                if dish["lid_open"]:
                    # Jika sebaran sudah 100%, klik cawan ATAU klik tutup kaca -> tutup kembali!
                    if dish["spread"] >= 1.0 and (hit_dish or hit_lid):
                        dish["lid_open"] = False
                        self._restore_cursor()
                        ready_all = all((d["spread"] >= 1.0 and not d["lid_open"]) for d in self.dishes[:2])
                        if ready_all:
                            self.msg = "Semua cawan siap! Klik Mulai Inkubasi untuk menjalankan Inkubator 37°C."
                        else:
                            self.msg = f"Cawan {dish['spec']['short']} ditutup. Lanjutkan cawan lainnya."
                        return
                    # Jika klik tutup kaca saat belum 100%, beri info atau tutup sementara
                    if hit_lid and not hit_dish:
                        dish["lid_open"] = False
                        self._restore_cursor()
                        self.msg = f"Cawan {dish['spec']['short']} ditutup sementara (sebaran {round(dish['spread']*100)}%)."
                        return
                    # Jika klik di dalam area agar saat belum 100% -> mulai menggosok dengan L-spreader!
                    if self._point_in_circle(pos, (cx, cy), self.AGAR_R):
                        self.scrub_dish_idx = idx
                        self.last_scrub_pt = None
                        self._record_scrub_point(dish, pos)
                        return

        def update(self, dt):
            self.anim_time += dt
            # Animasi buka/tutup tutup kaca secara halus
            for dish in self.dishes:
                target = 1.0 if dish["lid_open"] else 0.0
                if dish["lid_t"] < target:
                    dish["lid_t"] = min(1.0, dish["lid_t"] + dt / 0.25)
                elif dish["lid_t"] > target:
                    dish["lid_t"] = max(0.0, dish["lid_t"] - dt / 0.25)

            # Update status kursor (sembunyikan kursor OS hanya saat L-spreader aktif di atas agar terbuka)
            show_spreader = self._hovering_open_agar(pygame.mouse.get_pos()) is not None
            if show_spreader and not self.cursor_hidden:
                pygame.mouse.set_visible(False)
                self.cursor_hidden = True
            elif not show_spreader and self.cursor_hidden:
                pygame.mouse.set_visible(True)
                self.cursor_hidden = False

            # Animasi Inkubator 37°C (0 -> 24 jam)
            if self.state == "INCUBATING":
                self.inc_progress += dt / self.INCUBATE_SECONDS
                if self.inc_progress >= 1.0:
                    self.inc_progress = 1.0
                    self.state = "INSPECT"
                    self.msg = "Inkubasi 24 jam selesai! Klik Periksa Koloni untuk menghitung CFU."
                    self._sync_buttons()

        def _hovering_open_agar(self, pos):
            if self.state != "PREP" or self.sterile_contaminated:
                return None
            for idx, d in enumerate(self.dishes[:2]):
                if d["lid_open"] and d["spread"] < 1.0 and self._point_in_circle(pos, d["center"], self.AGAR_R):
                    return idx
            return None

        # ------------------------------------------------------------------
        # Drawing helpers
        # ------------------------------------------------------------------
        def _draw_checklist(self, surf, box):
            """Kartu putih kanan: Hasil stasiun ini + legenda warna koloni."""
            card = pygame.Rect(box.right - 294, box.y + 142, 268, 354)
            pygame.draw.rect(surf, (238, 242, 246), card, border_radius=10)
            pygame.draw.rect(surf, (175, 184, 194), card, 1, border_radius=10)

            surf.blit(self.game.font_small.render("Hasil stasiun ini:", True, c_dark),
                      (card.x + 14, card.y + 12))
            pygame.draw.line(surf, (205, 212, 220),
                             (card.x + 12, card.y + 38), (card.right - 12, card.y + 38), 1)

            y = card.y + 50
            for key, name in (("ecoli", "Escherichia coli"), ("coliform", "Total Coliform")):
                val = self.game.sample.measured[key]
                if val is None:
                    dot_col = (165, 172, 180)
                    val_col = (120, 128, 138)
                    val_txt = "-"
                elif is_in_standard(key, val):
                    dot_col = (60, 175, 90)
                    val_col = (35, 130, 65)
                    val_txt = f"{int(val)} CFU"
                else:
                    dot_col = c_bad
                    val_col = (195, 50, 45)
                    val_txt = f"{int(val)} CFU"

                pygame.draw.circle(surf, dot_col, (card.x + 22, y + 10), 6)
                pygame.draw.circle(surf, (255, 255, 255), (card.x + 22, y + 10), 6, 1)
                surf.blit(self.game.font_tiny.render(name, True, c_dark), (card.x + 36, y + 2))
                vt = self.game.font_tiny.render(val_txt, True, val_col)
                surf.blit(vt, (card.right - 14 - vt.get_width(), y + 2))
                surf.blit(self.game.font_tiny.render("Baku mutu: 0 CFU/100 mL", True, (95, 105, 118)),
                          (card.x + 36, y + 22))
                y += 56

            # Pemisah + Legenda warna koloni
            pygame.draw.line(surf, (205, 212, 220), (card.x + 12, y + 6), (card.right - 12, y + 6), 1)
            y += 16
            surf.blit(self.game.font_small.render("Legenda Koloni:", True, c_dark), (card.x + 14, y))
            y += 28
            legend = [
                ((52, 56, 178),   "Biru tua = E. coli"),
                ((218, 52, 148),  "Merah muda = Coliform"),
                ((244, 234, 194), "Bersih = Steril (0 CFU)"),
                ((235, 232, 224), "Bercak putih = Kontaminasi"),
            ]
            for col, text in legend:
                pygame.draw.circle(surf, col, (card.x + 22, y + 8), 6)
                pygame.draw.circle(surf, (90, 98, 108), (card.x + 22, y + 8), 6, 1)
                surf.blit(self.game.font_tiny.render(text, True, (65, 74, 86)), (card.x + 36, y))
                y += 24

            # Tips singkat di bagian bawah kartu
            y += 6
            tip = "Jangan buka Kontrol steril!"
            tcol = c_bad if self.sterile_contaminated else (95, 105, 118)
            surf.blit(self.game.font_tiny.render(tip, True, tcol), (card.x + 14, y))

        def _draw_incubator_bar(self, surf, box):
            bx, by, bw = box.x + 40, box.y + 158, 700
            surf.blit(self.game.font_small.render("Inkubator 37°C", True, c_dark), (bx, by - 24))
            hours = int(round(24 * self.inc_progress))
            ht = self.game.font_small.render(f"{hours} / 24 jam", True, c_dark)
            surf.blit(ht, (bx + bw - ht.get_width(), by - 24))
            pygame.draw.rect(surf, (198, 206, 214), (bx, by, bw, 18), border_radius=8)
            if self.inc_progress > 0:
                fill_col = (70, 195, 115) if self.inc_progress >= 1.0 else (95, 185, 230)
                pygame.draw.rect(surf, fill_col, (bx, by, max(12, round(bw * self.inc_progress)), 18), border_radius=8)
            pygame.draw.rect(surf, c_line, (bx, by, bw, 18), 1, border_radius=8)

        def _draw_dish(self, surf, idx, dish):
            cx, cy = dish["center"]
            spec = dish["spec"]
            petri = self.assets.get("petri_open")
            lid = self.assets.get("petri_lid")

            # Bayangan lembut di bawah cawan
            pygame.draw.ellipse(surf, (186, 194, 204), (cx - 72, cy + 56, 144, 24))

            # 1) Cawan petri terbuka + agar grid
            if petri is not None:
                surf.blit(petri, petri.get_rect(center=(cx, cy)))
            else:
                pygame.draw.circle(surf, (145, 155, 165), (cx, cy), self.DISH_R)
                pygame.draw.circle(surf, (246, 236, 196), (cx, cy), self.AGAR_R)
                pygame.draw.circle(surf, (50, 58, 68), (cx, cy), self.DISH_R, 3)

            # 2) Jejak goresan L-spreader semi-transparan di atas agar
            if dish["trail_pts"]:
                surf.blit(dish["trail_surf"], dish["trail_surf"].get_rect(center=(cx, cy)))

            # 3) Tetesan sampel air di tengah agar (saat terbuka dan belum tersebar 100%)
            if not spec["sterile"] and dish["lid_open"] and dish["spread"] < 1.0:
                drop = self.assets.get("drop")
                scale = max(0.25, 1.0 - dish["spread"] * 0.85)
                alpha = max(40, round(255 * (1.0 - dish["spread"] * 0.9)))
                if drop is not None:
                    dw = max(6, round(drop.get_width() * scale))
                    dh = max(6, round(drop.get_height() * scale))
                    ds = pygame.transform.smoothscale(drop, (dw, dh))
                    ds.set_alpha(alpha)
                    surf.blit(ds, ds.get_rect(center=(cx, cy)))
                else:
                    pygame.draw.circle(surf, (130, 195, 245), (cx, cy), max(4, round(10 * scale)))

            # 4) Koloni bakteri tumbuh bertahap di jalur gosokan selama & setelah inkubasi
            if self.state in ("INCUBATING", "INSPECT") and dish["colonies"]:
                col = spec["colony_col"]
                hi = spec["colony_hi"]
                for dx, dy, tr, delay in dish["colonies"]:
                    if self.inc_progress <= delay:
                        continue
                    growth = min(1.0, (self.inc_progress - delay) / max(0.15, 1.0 - delay))
                    r = max(1, round(tr * growth))
                    pygame.draw.circle(surf, col, (cx + dx, cy + dy), r)
                    if r >= 3:
                        pygame.draw.circle(surf, hi, (cx + dx - 1, cy + dy - 1), max(1, r // 3))

            # 5) Bercak jamur putih jika Kontrol steril dibuka
            if spec["sterile"] and dish["molds"]:
                mold = self.assets.get("mold")
                for dx, dy, sc in dish["molds"]:
                    if mold is not None:
                        mw = max(10, round(mold.get_width() * sc))
                        mh = max(10, round(mold.get_height() * sc))
                        ms = pygame.transform.smoothscale(mold, (mw, mh))
                        surf.blit(ms, ms.get_rect(center=(cx + dx, cy + dy)))
                    else:
                        pygame.draw.circle(surf, (238, 236, 226), (cx + dx, cy + dy), round(12 * sc))
                        pygame.draw.circle(surf, (185, 182, 170), (cx + dx, cy + dy), round(12 * sc), 1)

            # 6) Tutup kaca semi-transparan (di atas cawan saat tertutup, atau bergeser rapi saat terbuka)
            (lx, ly), lscale = self._lid_center_and_scale(dish)
            if lid is not None:
                if abs(lscale - 1.0) > 0.01:
                    lw = max(8, round(lid.get_width() * lscale))
                    lh = max(8, round(lid.get_height() * lscale))
                    lid_draw = pygame.transform.smoothscale(lid, (lw, lh))
                else:
                    lid_draw = lid
                surf.blit(lid_draw, lid_draw.get_rect(center=(lx, ly)))
            else:
                lr = max(8, round(self.DISH_R * lscale))
                ls = pygame.Surface((lr * 2 + 2, lr * 2 + 2), pygame.SRCALPHA)
                pygame.draw.circle(ls, (195, 230, 248, 110), (lr + 1, lr + 1), lr)
                pygame.draw.circle(ls, (70, 95, 115, 220), (lr + 1, lr + 1), lr, 3)
                surf.blit(ls, ls.get_rect(center=(lx, ly)))

            # Cincin highlight tipis saat cawan dapat diklik (buka / tutup)
            mp = pygame.mouse.get_pos()
            if self.state == "PREP" and not self.sterile_contaminated and not spec["sterile"]:
                if (not dish["lid_open"] and dish["spread"] < 1.0 and self._point_in_circle(mp, (cx, cy), self.DISH_R)) or \
                   (dish["lid_open"] and dish["spread"] >= 1.0 and
                    (self._point_in_circle(mp, (cx, cy), self.DISH_R) or self._point_in_circle(mp, (lx, ly), self.DISH_R))):
                    pygame.draw.circle(surf, (255, 230, 110), (cx, cy), self.DISH_R + 3, 2)

            # 7) Label nama cawan & sub-status di bawahnya
            lt = self.game.font_tiny.render(spec["label"], True, c_dark)
            surf.blit(lt, lt.get_rect(midtop=(cx, cy + self.DISH_R + 8)))

            sub_y = cy + self.DISH_R + 28
            if spec["sterile"]:
                if self.sterile_contaminated:
                    st_txt, st_col = "Terkontaminasi!", c_bad
                elif self.inspected:
                    st_txt, st_col = "Steril (0 CFU)", (35, 135, 65)
                else:
                    st_txt, st_col = "Tertutup (jangan dibuka)", (95, 105, 118)
            elif self.inspected:
                val = int(self.game.sample.true_values[spec["key"]])
                st_txt = f"{val} CFU/100 mL"
                st_col = (35, 135, 65) if val == 0 else c_bad
            elif self.state == "INCUBATING":
                st_txt, st_col = "Menginkubasi...", (65, 115, 165)
            elif self.state == "INSPECT":
                st_txt, st_col = "Klik Periksa Koloni", (45, 110, 160)
            else:
                pct = round(dish["spread"] * 100)
                if dish["lid_open"] and dish["spread"] < 1.0:
                    st_txt, st_col = f"Sebaran: {pct}%", (45, 115, 175)
                elif dish["lid_open"] and dish["spread"] >= 1.0:
                    st_txt, st_col = "100% — klik untuk tutup", (35, 145, 70)
                elif dish["spread"] >= 1.0:
                    st_txt, st_col = "Siap inkubasi (100%)", (35, 135, 65)
                else:
                    st_txt, st_col = "Tertutup (klik buka)", (95, 105, 118)

            st_surf = self.game.font_tiny.render(st_txt, True, st_col)
            surf.blit(st_surf, st_surf.get_rect(midtop=(cx, sub_y)))

        def _draw_spreader_cursor(self, surf):
            """Gambar sprite L-spreader mengikuti kursor saat berada di atas agar cawan terbuka."""
            mp = pygame.mouse.get_pos()
            if self._hovering_open_agar(mp) is None:
                return
            sp = self.assets.get("spreader")
            if sp is not None:
                # Ujung bawah-kiri L-spreader tepat di titik kursor
                surf.blit(sp, (mp[0] - 10, mp[1] - sp.get_height() + 12))
            else:
                pygame.draw.lines(surf, (70, 95, 120), False,
                                  [(mp[0], mp[1]), (mp[0] + 22, mp[1] - 26), (mp[0] + 6, mp[1] - 32)], 4)

        def draw(self, surf):
            box = self._base_panel(surf, self.title, self.msg)
            self._draw_incubator_bar(surf, box)
            for idx, dish in enumerate(self.dishes):
                self._draw_dish(surf, idx, dish)

            # Ikon kaca pembesar dekoratif kecil di dekat tombol Periksa Koloni saat siap diperiksa
            if self.inspect_btn.enabled and "magnifier" in self.assets:
                mag = self.assets["magnifier"]
                bob = round(math.sin(self.anim_time * 5.0) * 3)
                surf.blit(mag, (self.inspect_btn.rect.centerx - mag.get_width() // 2,
                                self.inspect_btn.rect.y - mag.get_height() - 6 + bob))

            self.ecoli_btn.draw(surf, self.game.font_small)
            self.col_btn.draw(surf, self.game.font_small)
            self.main_btn.draw(surf, self.game.font_small)
            self.inspect_btn.draw(surf, self.game.font_small)
            self.reset_btn.draw(surf, self.game.font_small)
            self._draw_spreader_cursor(surf)

    return MicrobioSpreadModal
