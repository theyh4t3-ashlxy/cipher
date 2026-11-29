import sys
import time
import os
import threading
import secrets
import random
import colorsys
import json
from typing import List, Tuple, Dict, Any, Optional
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Adw, Gdk, GLib, Gio, Pango

try:
    from .constants import APP_NAME, APP_VERSION, get_css, ENGINES, TYPE_FILTERS, AUTO_LOCK_POLL_SECONDS, DEFAULT_VAULT, PALETTES
    from .engines import ENGINE_FUNCS, estimate_crack_time
    from .crypto import wipe_string, format_relative_time, HAS_CRYPTO, CRYPTO_ERR, VaultManager
except (ImportError, ValueError):
    from constants import APP_NAME, APP_VERSION, get_css, ENGINES, TYPE_FILTERS, AUTO_LOCK_POLL_SECONDS, DEFAULT_VAULT, PALETTES
    from engines import ENGINE_FUNCS, estimate_crack_time
    from crypto import wipe_string, format_relative_time, HAS_CRYPTO, CRYPTO_ERR, VaultManager

class VaultForgeUI(Adw.Application):
    def __init__(self, **kwargs) -> None:
        super().__init__(application_id="com.vaultforge.app", flags=Gio.ApplicationFlags.NON_UNIQUE, **kwargs)
        self.vault = VaultManager() if HAS_CRYPTO else None
        self.is_animating = False
        self._anim_timer = self._auto_lock_tmr = None
        self._anim_target = self._current_type = ""
        self._anim_frame = 0
        self._last_activity = time.time()
        self.bad_auth_count = 0
        self._live_accent = None
        self._history: List[Tuple[str, str, float]] = []
        self._history_idx: int = -1
        self._batch_results: List[str] = []
        self._clipboard_tmr: Optional[int] = None
        self._rgb_tmr: Optional[int] = None
        self._drunk_tmr: Optional[int] = None
        self._last_toast: Optional[Adw.Toast] = None
        self._theme_handler_id: Optional[int] = None
        self._style_mgr: Optional[Adw.StyleManager] = None
        self._updating_palette: bool = False

    def _toast(self, msg: str) -> None:
        if self._last_toast is not None:
            self._last_toast.dismiss()
        toast = Adw.Toast(title=msg)
        self._last_toast = toast
        self.toast_overlay.add_toast(toast)

    def _icon_btn(self, label: str, icon_name: str, css_classes: Optional[List[str]] = None, tooltip: Optional[str] = None) -> Gtk.Button:
        btn = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=css_classes or [])
        btn.set_child(Adw.ButtonContent(icon_name=icon_name, label=label))
        if tooltip:
            btn.set_tooltip_text(tooltip)
        return btn

    def _sync_lock_ui(self) -> None:
        if not hasattr(self, "btn_lock"):
            return
        unlocked = bool(getattr(self, "vault", None) and self.vault.is_unlocked)
        self.btn_lock.set_sensitive(unlocked)
        self.btn_lock.set_tooltip_text("lock vault (ctrl+l)" if unlocked else "vault already locked")

    def _badge(self, text: str, css: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text, valign=Gtk.Align.CENTER)
        lbl.add_css_class("badge")
        lbl.add_css_class(css)
        return lbl

    def do_activate(self) -> None:
        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._style_mgr = Adw.StyleManager.get_default()
        if self._theme_handler_id is None:
            self._theme_handler_id = self._style_mgr.connect("notify::dark", lambda *_: self._apply_theme())
        self._apply_theme()
        if getattr(self, 'vault', None) and self.vault.state.get("rgb_mode", False):
            self._on_rgb_toggled(None, True)

        self.win = Adw.ApplicationWindow(application=self, title=APP_NAME, default_width=680, default_height=720)
        self.win.connect("close-request", self._on_shutdown)
        self.win.set_opacity(self.vault.state.get("ui_opacity", 1.0) if getattr(self, "vault", None) else 1.0)

        # track user activity for afk auto-lock
        for ctrl in [Gtk.EventControllerMotion.new(), Gtk.GestureClick.new()]:
            ctrl.connect("motion" if isinstance(ctrl, Gtk.EventControllerMotion) else "pressed",
                         lambda *_: setattr(self, "_last_activity", time.time()))
            self.win.add_controller(ctrl)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.connect("key-pressed", self._on_window_key_pressed)
        self.win.add_controller(key_ctrl)

        self.toast_overlay = Adw.ToastOverlay()
        self.win.set_content(self.toast_overlay)

        if not HAS_CRYPTO:
            stat = Adw.StatusPage(title="no crypto module? really?", description="run pip install cryptography you absolute melon", icon_name="dialog-error-symbolic")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            box.append(Gtk.Label(label=CRYPTO_ERR, css_classes=["danger-label"]))
            stat.set_child(box)
            self.toast_overlay.set_child(stat)
            self.win.present()
            return

        toolbar_view = Adw.ToolbarView()
        self.app_stack = Adw.ViewStack()

        for method, tag, title, icon in [
            (self._tab_generator, "gen", "forge", "system-run-symbolic"),
            (self._tab_vault, "vault", "stash", "folder-symbolic"),
            (self._tab_settings, "settings", "config", "preferences-system-symbolic")
        ]:
            self.app_stack.add_titled_with_icon(method(), tag, title, icon)

        self.header = Adw.HeaderBar()
        self.header.set_title_widget(Adw.ViewSwitcher(stack=self.app_stack, policy=Adw.ViewSwitcherPolicy.WIDE))

        self.app_stack.connect("notify::visible-child", self._on_stack_page_changed)

        self.btn_lock = Gtk.Button(icon_name="system-lock-screen-symbolic", css_classes=["flat"])
        self.btn_lock.connect("clicked", self._action_lock)
        self.header.pack_start(self.btn_lock)
        self._sync_lock_ui()

        toolbar_view.add_top_bar(self.header)
        toolbar_view.set_content(self.app_stack)
        self.toast_overlay.set_child(toolbar_view)

        if getattr(self, 'vault', None) and self.vault.state.get("drunk_mode", False):
            self._on_drunk_toggled(None, True)

        self.win.present()
        self._on_generate(None)
        self.btn_gen.grab_focus()


    def _on_stack_page_changed(self, stack, param) -> None:
        if stack.get_visible_child_name() == "vault":
            if not getattr(self, "vault", None) or not self.vault.is_unlocked:
                if hasattr(self, "vault_unlock_entry"):
                    self.vault_unlock_entry.grab_focus()

    def _on_window_key_pressed(self, ctrl, keyval, keycode, state) -> bool:
        self._last_activity = time.time()
        is_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        name = Gdk.keyval_name(keyval)
        if is_ctrl and name:
            if name.lower() == "r":
                self._on_generate(None)
                return True
            elif name.lower() == "c":
                if self.app_stack.get_visible_child_name() == "gen":
                    focus = self.win.get_focus()
                    has_lbl_sel = isinstance(focus, Gtk.Label) and bool(focus.get_selection_bounds()[0])
                    if not isinstance(focus, (Gtk.Editable, Gtk.TextView)) and not has_lbl_sel:
                        self._copy_val(self.lbl_output.get_label())
                        return True
            elif name.lower() == "s":
                self._on_save(None)
                return True
            elif name.lower() == "l":
                if self.vault and self.vault.is_unlocked:
                    self._action_lock(None)
                return True
            elif name == "1":
                self.app_stack.set_visible_child_name("gen")
                return True
            elif name == "2":
                self.app_stack.set_visible_child_name("vault")
                return True
            elif name == "3":
                self.app_stack.set_visible_child_name("settings")
                return True
        return False

    def _on_history_prev(self, _btn) -> None:
        if self._history and self._history_idx > 0:
            self._history_idx -= 1
            res, t, ent = self._history[self._history_idx]
            self._display_result(res, t, ent, animate=False)
            self._update_history_buttons()

    def _on_history_next(self, _btn) -> None:
        if self._history and self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            res, t, ent = self._history[self._history_idx]
            self._display_result(res, t, ent, animate=False)
            self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        if hasattr(self, "btn_hist_prev") and hasattr(self, "btn_hist_next"):
            can_prev = self._history_idx > 0
            can_next = 0 <= self._history_idx < len(self._history) - 1
            self.btn_hist_prev.set_sensitive(can_prev)
            self.btn_hist_next.set_sensitive(can_next)
            self.btn_hist_clear.set_sensitive(len(self._history) > 0)

    def _on_history_clear(self, _btn) -> None:
        self._history.clear()
        self._history_idx = -1
        self._update_history_buttons()
        self.lbl_output.set_label("...")
        self.entropy_bar.set_value(0)
        self.entropy_lbl.set_label("strength: literally nothing")
        self.crack_lbl.set_label("crack time: 0s")
        for c in ["error", "warning", "success"]:
            self.entropy_lbl.remove_css_class(c)
        for c in ["ent-weak", "ent-mid", "ent-strong"]:
            self.entropy_bar.remove_css_class(c)

    def _on_roll_batch(self, _btn) -> None:
        count = self.vault.state.get("bulk_count", 10) if self.vault else 10
        mode = self.vault.state.get("engine_mode", 0) if self.vault else 0
        gen_fn = ENGINE_FUNCS[mode]
        items = []
        for _ in range(count):
            res, _, _ = gen_fn(self.vault.state)
            if not res.startswith("ERR"):
                items.append(res)
        self._batch_results = items
        self.bulk_buffer.set_text("\n".join(items))
        self._toast(f"generated {len(items)} items.")

    def _on_copy_batch(self, _btn) -> None:
        txt = "\n".join(self._batch_results)
        if not txt:
            return self._toast("generate batch items first.")
        self._copy_val(txt)

    def _on_rgb_toggled(self, sw, state):
        if self.vault: self.vault.set("rgb_mode", state)
        if self._rgb_tmr:
            GLib.source_remove(self._rgb_tmr)
            self._rgb_tmr = None
        if state:
            self._rgb_hue = 0.0
            self._rgb_tmr = GLib.timeout_add(100, self._rgb_tick)
        else:
            self._live_accent = None
            self._apply_theme()
        return False

    def _rgb_tick(self):
        if not getattr(self, 'vault', None) or not self.vault.state.get("rgb_mode", False):
            self._rgb_tmr = None
            return False
        self._rgb_hue = (getattr(self, '_rgb_hue', 0) + 0.05) % 1.0
        r, g, b = colorsys.hsv_to_rgb(self._rgb_hue, 1.0, 1.0)
        self._live_accent = f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}"
        self._apply_theme()
        return True

    def _on_drunk_toggled(self, sw, state):
        if self.vault: self.vault.set("drunk_mode", state)
        if self._drunk_tmr:
            GLib.source_remove(self._drunk_tmr)
            self._drunk_tmr = None
        if state:
            self._drunk_tmr = GLib.timeout_add(50, self._drunk_tick)
        elif hasattr(self, "lbl_output"):
            self.lbl_output.set_margin_start(0)
            self.lbl_output.set_margin_top(0)
        return False

    def _drunk_tick(self):
        if not hasattr(self, "lbl_output") or not getattr(self, 'vault', None) or not self.vault.state.get("drunk_mode", False):
            if hasattr(self, "lbl_output"):
                self.lbl_output.set_margin_start(0)
                self.lbl_output.set_margin_top(0)
            self._drunk_tmr = None
            return False
        self.lbl_output.set_margin_start(random.randint(0, 20))
        self.lbl_output.set_margin_top(random.randint(0, 20))
        return True

    def _apply_theme(self) -> None:
        if not hasattr(self, 'css_provider'): return
        theme_map = {0: Adw.ColorScheme.FORCE_DARK, 1: Adw.ColorScheme.FORCE_LIGHT, 2: Adw.ColorScheme.DEFAULT}
        if self.vault:
            theme_idx = self.vault.state.get("ui_theme", 2)
            font_idx = self.vault.state.get("ui_font", 0)
            accent = getattr(self, "_live_accent", None) or self.vault.state.get("ui_accent", "#ff2a5f")
            glow = self.vault.state.get("ui_glow", 8)
            rad = self.vault.state.get("ui_radius", 12)
        else:
            theme_idx, font_idx, accent, glow, rad = 2, 0, "#ff2a5f", 8, 12

        if hasattr(self, 'win') and getattr(self, 'vault', None):
            self.win.set_opacity(self.vault.state.get("ui_opacity", 1.0))

        style_mgr = self._style_mgr or Adw.StyleManager.get_default()
        target_scheme = theme_map.get(theme_idx, Adw.ColorScheme.DEFAULT)
        if style_mgr.get_color_scheme() != target_scheme:
            style_mgr.set_color_scheme(target_scheme)
        is_dark = style_mgr.get_dark()

        fonts = ["JetBrains Mono", "Fira Code", "Cascadia Code", "monospace", "Comic Sans MS"]
        font = fonts[font_idx] if 0 <= font_idx < len(fonts) else "monospace"

        try:
            self.css_provider.load_from_data(get_css(accent, glow, font, rad, is_dark=is_dark))
        except Exception:
            self.css_provider.load_from_data(get_css("#ff2a5f", 8, "monospace", 12, is_dark=is_dark))

    def _check_auto_lock(self) -> bool:
        if self.vault and self.vault.is_unlocked:
            timeout_sec = self.vault.state.get("auto_lock_mins", 3) * 60
            if time.time() - self._last_activity > timeout_sec:
                self._action_lock(None)
                self._toast("vault locked due to inactivity.")
        return True

    def _on_shutdown(self, *_) -> bool:
        if self.vault: self.vault.lock()
        for attr in ("_anim_timer", "_auto_lock_tmr", "_clipboard_tmr", "_rgb_tmr", "_drunk_tmr"):
            tid = getattr(self, attr, None)
            if tid:
                GLib.source_remove(tid)
                setattr(self, attr, None)
        if self._style_mgr and self._theme_handler_id is not None:
            self._style_mgr.disconnect(self._theme_handler_id)
            self._theme_handler_id = None
        return False

    def _tab_generator(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        st = self.vault.state if self.vault else {}

        self.out_grp = Adw.PreferencesGroup(title="the loot")
        out_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        self.lbl_output = Gtk.Label(label="...", css_classes=["key-display"], selectable=True, wrap=True, justify=Gtk.Justification.CENTER)
        self.lbl_output.set_can_focus(False)
        out_box.append(self.lbl_output)

        ent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.entropy_bar = Gtk.LevelBar(max_value=4)
        lbl_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.entropy_lbl = Gtk.Label(label="strength: literally nothing", css_classes=["entropy-meta"], halign=Gtk.Align.START, hexpand=True)
        self.crack_lbl = Gtk.Label(label="crack time: 0s", css_classes=["crack-label"], halign=Gtk.Align.END)
        lbl_box.append(self.entropy_lbl)
        lbl_box.append(self.crack_lbl)
        ent_box.append(self.entropy_bar)
        ent_box.append(lbl_box)
        out_box.append(ent_box)

        action_box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.btn_hist_prev = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="undo / previous roll", css_classes=["pill", "flat"])
        self.btn_hist_prev.connect("clicked", self._on_history_prev)
        self.btn_hist_prev.set_sensitive(False)

        self.btn_gen = self._icon_btn("reroll", "view-refresh-symbolic", ["suggested-action", "pill"], "reroll (ctrl+r)")
        self.btn_gen.connect("clicked", self._on_generate)

        self.btn_hist_next = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="next roll", css_classes=["pill", "flat"])
        self.btn_hist_next.connect("clicked", self._on_history_next)
        self.btn_hist_next.set_sensitive(False)

        self.btn_hist_clear = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text="clear history", css_classes=["pill", "flat"])
        self.btn_hist_clear.connect("clicked", self._on_history_clear)
        self.btn_hist_clear.set_sensitive(False)

        self.btn_copy_quick = self._icon_btn("yoink", "edit-copy-symbolic", ["pill"], "copy to clipboard (ctrl+c)")
        self.btn_copy_quick.connect("clicked", lambda _: self._copy_val(self.lbl_output.get_label()))

        action_box.append(self.btn_hist_prev)
        action_box.append(self.btn_gen)
        action_box.append(self.btn_hist_next)
        action_box.append(self.btn_hist_clear)
        action_box.append(self.btn_copy_quick)
        out_box.append(action_box)

        self.out_grp.add(out_box)
        page.add(self.out_grp)

        saved_mode = st.get("engine_mode", 0)
        if not 0 <= saved_mode < len(ENGINES):
            saved_mode = 0

        g_engine = Adw.PreferencesGroup(title="generator engine")
        self.row_engine = Adw.ComboRow(title="engine type", model=Gtk.StringList.new(ENGINES))
        self.row_engine.set_selected(saved_mode)

        g_engine.add(self.row_engine)
        page.add(g_engine)

        g_dynamic = Adw.PreferencesGroup(title="engine parameters")
        self.gen_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.gen_stack.set_vhomogeneous(False)
        self._build_engine_pages()
        self.gen_stack.set_visible_child_name(f"mode_{saved_mode}")
        g_dynamic.add(self.gen_stack)
        page.add(g_dynamic)

        def _on_engine_change(combo, _):
            idx = combo.get_selected()
            if self.vault:
                self.vault.set("engine_mode", idx)
            self.gen_stack.set_visible_child_name(f"mode_{idx}")
            self._on_generate(None)

        self.row_engine.connect("notify::selected", _on_engine_change)

        bulk_grp = Adw.PreferencesGroup()
        self.exp_bulk = Adw.ExpanderRow(title="loot hoard (bulk roll)", subtitle="generate a batch of keys at once")

        row_bulk_spin = Adw.ActionRow(title="batch size")
        spin_bulk = Gtk.SpinButton.new_with_range(2, 50, 1)
        spin_bulk.set_value(st.get("bulk_count", 10))
        spin_bulk.set_valign(Gtk.Align.CENTER)
        spin_bulk.connect("value-changed", lambda s: self.vault.set("bulk_count", int(s.get_value())) if self.vault else None)
        row_bulk_spin.add_suffix(spin_bulk)
        self.exp_bulk.add_row(row_bulk_spin)

        row_bulk_acts = Adw.ActionRow(title="batch controls")
        btn_roll_batch = self._icon_btn("roll batch", "view-refresh-symbolic", ["suggested-action", "pill"])
        btn_copy_batch = self._icon_btn("yoink all", "edit-copy-symbolic", ["pill"])
        btn_roll_batch.connect("clicked", self._on_roll_batch)
        btn_copy_batch.connect("clicked", self._on_copy_batch)
        row_bulk_acts.add_suffix(btn_roll_batch)
        row_bulk_acts.add_suffix(btn_copy_batch)
        self.exp_bulk.add_row(row_bulk_acts)

        self.bulk_buffer = Gtk.TextBuffer()
        bulk_view = Gtk.TextView(buffer=self.bulk_buffer, editable=False, wrap_mode=Gtk.WrapMode.NONE, css_classes=["bulk-mono"])
        scroll_bulk = Gtk.ScrolledWindow(min_content_height=130, max_content_height=180, vexpand=False)
        scroll_bulk.set_child(bulk_view)

        row_bulk_display = Adw.ActionRow()
        row_bulk_display.set_child(scroll_bulk)
        self.exp_bulk.add_row(row_bulk_display)
        bulk_grp.add(self.exp_bulk)
        page.add(bulk_grp)

        save_grp = Adw.PreferencesGroup(title="the stash")
        self.entry_label = Adw.EntryRow(title="what is this trash?")
        self.entry_tag = Adw.EntryRow(title="useless tag")
        self.entry_tag.connect("entry-activated", self._on_save)
        save_grp.add(self.entry_label)
        save_grp.add(self.entry_tag)

        row_btn_save = Adw.ActionRow(title="commit to encrypted vault", subtitle="save current output to stash (ctrl+s)")
        self.btn_save = self._icon_btn("shove it in", "document-save-symbolic", ["pill", "suggested-action"])
        self.btn_save.connect("clicked", self._on_save)
        row_btn_save.add_suffix(self.btn_save)
        save_grp.add(row_btn_save)
        page.add(save_grp)

        return page

    def _build_engine_pages(self) -> None:
        st = self.vault.state if self.vault else {}
        df = self.vault.DEFAULTS if self.vault else {}

        g0 = Adw.PreferencesGroup()
        r0 = Adw.ActionRow(title="how long?")
        self.spin_pwd_len = Gtk.SpinButton.new_with_range(4, 256, 1)
        self.spin_pwd_len.set_tooltip_text("how many characters long the password should be")
        self.spin_pwd_len.set_value(st.get("pwd_len", df.get("pwd_len", 20)))
        self.spin_pwd_len.set_valign(Gtk.Align.CENTER)
        self.spin_pwd_len.connect("value-changed", lambda s: self.vault.set("pwd_len", int(s.get_value())) or self._on_generate(None))
        r0.add_suffix(self.spin_pwd_len)
        g0.add(r0)

        for key, title in [
            ("pwd_u", "uppercase (A-Z)"),
            ("pwd_l", "lowercase (a-z)"),
            ("pwd_d", "numbers (0-9)"),
            ("pwd_s", "weird symbols (!@#$)"),
            ("pwd_ambig", "no ambiguous chars (1, l, 0, O)")
        ]:
            r = Adw.ActionRow(title=title)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=st.get(key, df.get(key, True)))
            sw.connect("state-set", lambda _, val, k=key: self.vault.set(k, val) or self._on_generate(None) or False)
            r.add_suffix(sw)
            g0.add(r)

        r_ex = Adw.EntryRow(title="ban these chars", text=st.get("pwd_exclude", ""))
        r_ex.connect("changed", lambda e: self.vault.set("pwd_exclude", e.get_text()) or self._on_generate(None))
        g0.add(r_ex)
        self.gen_stack.add_named(g0, "mode_0")

        g1 = Adw.PreferencesGroup()
        r1 = Adw.ActionRow(title="how many words?")
        self.spin_phrase_len = Gtk.SpinButton.new_with_range(2, 20, 1)
        self.spin_phrase_len.set_tooltip_text("number of words in the phrase")
        self.spin_phrase_len.set_value(st.get("phrase_words", df.get("phrase_words", 4)))
        self.spin_phrase_len.set_valign(Gtk.Align.CENTER)
        self.spin_phrase_len.connect("value-changed", lambda s: self.vault.set("phrase_words", int(s.get_value())) or self._on_generate(None))
        r1.add_suffix(self.spin_phrase_len)
        g1.add(r1)

        r1_sep = Adw.EntryRow(title="separator", text=st.get("phrase_sep", df.get("phrase_sep", "-")))
        r1_sep.connect("changed", lambda e: self.vault.set("phrase_sep", e.get_text()) or self._on_generate(None))
        g1.add(r1_sep)

        for key, title in [("phrase_cap", "make em capital"), ("phrase_num", "slap a number on the end")]:
            r = Adw.ActionRow(title=title)
            sw = Gtk.Switch(valign=Gtk.Align.CENTER, active=st.get(key, df.get(key, True)))
            sw.connect("state-set", lambda _, val, k=key: self.vault.set(k, val) or self._on_generate(None) or False)
            r.add_suffix(sw)
            g1.add(r)
        self.gen_stack.add_named(g1, "mode_1")

        g2 = Adw.PreferencesGroup()
        pin_preset = st.get("pin_preset", df.get("pin_preset", 0))
        r2 = Adw.ComboRow(title="preset flavor", model=Gtk.StringList.new(["4-digit pin", "6-digit pin", "custom numbers", "custom everything"]))
        r2.set_selected(pin_preset)
        r2.connect("notify::selected", lambda o, _: self.vault.set("pin_preset", o.get_selected()) or self.row_pin_len.set_visible(o.get_selected() in (2, 3)) or self._on_generate(None))
        g2.add(r2)

        self.row_pin_len = Adw.ActionRow(title="custom length", visible=pin_preset in (2, 3))
        self.spin_pin_len = Gtk.SpinButton.new_with_range(2, 64, 1)
        self.spin_pin_len.set_value(st.get("pin_len", df.get("pin_len", 6)))
        self.spin_pin_len.set_valign(Gtk.Align.CENTER)
        self.spin_pin_len.connect("value-changed", lambda s: self.vault.set("pin_len", int(s.get_value())) or self._on_generate(None))
        self.row_pin_len.add_suffix(self.spin_pin_len)
        g2.add(self.row_pin_len)
        self.gen_stack.add_named(g2, "mode_2")

        g3 = Adw.PreferencesGroup()
        r3 = Adw.ComboRow(title="network target", model=Gtk.StringList.new(["mac address", "ipv6 ula", "wpa2/3 hex key", "wireguard key"]))
        r3.set_selected(st.get("net_mode", 0))
        r3.connect("notify::selected", lambda o, _: self.vault.set("net_mode", o.get_selected()) or self._on_generate(None))
        g3.add(r3)
        self.gen_stack.add_named(g3, "mode_3")

        g4 = Adw.PreferencesGroup()
        r4 = Adw.ComboRow(title="token flavor", model=Gtk.StringList.new(["uuidv4 standard", "fake api secret", "hex secret"]))
        r4.set_selected(st.get("uuid_mode", 0))
        r4.connect("notify::selected", lambda o, _: self.vault.set("uuid_mode", o.get_selected()) or self._on_generate(None))
        g4.add(r4)
        self.gen_stack.add_named(g4, "mode_4")

        g5 = Adw.PreferencesGroup()
        entry_mask = Adw.EntryRow(title="mask template string", text=st.get("mask_fmt", df.get("mask_fmt", "AAAA-####-@@@@")))
        entry_mask.connect("changed", lambda e: self.vault.set("mask_fmt", e.get_text()) or self._on_generate(None))
        g5.add(entry_mask)
        g5.add(Adw.ActionRow(title="token legend", subtitle="A: Upper, a: Lower, #: Digit, @: Symbol, ?: Any, \\: Escape", activatable=False))
        self.gen_stack.add_named(g5, "mode_5")

        g6 = Adw.PreferencesGroup()
        ckb_char = Adw.EntryRow(title="allowed chars", text=st.get("ckb_charset", df.get("ckb_charset", "")))
        ckb_char.connect("changed", lambda e: self.vault.set("ckb_charset", e.get_text()) or self._on_generate(None))
        g6.add(ckb_char)

        for key, title in [("ckb_groups", "how many blocks"), ("ckb_size", "chars per block")]:
            r = Adw.ActionRow(title=title)
            spin = Gtk.SpinButton.new_with_range(1, 16, 1)
            spin.set_value(st.get(key, df.get(key, 5)))
            spin.set_valign(Gtk.Align.CENTER)
            spin.connect("value-changed", lambda s, k=key: self.vault.set(k, int(s.get_value())) or self._on_generate(None))
            r.add_suffix(spin)
            g6.add(r)

        ckb_sep = Adw.EntryRow(title="block separator", text=st.get("ckb_sep", df.get("ckb_sep", "-")))
        ckb_sep.connect("changed", lambda e: self.vault.set("ckb_sep", e.get_text()) or self._on_generate(None))
        g6.add(ckb_sep)
        self.gen_stack.add_named(g6, "mode_6")

        g7 = Adw.PreferencesGroup()
        r7 = Adw.ComboRow(title="windows flavor", model=Gtk.StringList.new(["standard", "n edition", "server"]))
        r7.set_selected(st.get("b25_edition", 0))
        r7.connect("notify::selected", lambda o, _: self.vault.set("b25_edition", o.get_selected()) or self._on_generate(None))
        g7.add(r7)
        self.gen_stack.add_named(g7, "mode_7")

        g8 = Adw.PreferencesGroup()
        r8 = Adw.ComboRow(title="channel archetype", model=Gtk.StringList.new(["retail / msdn", "oem", "volume / kms"]))
        r8.set_selected(st.get("b24_archetype", 0))
        r8.connect("notify::selected", lambda o, _: self.vault.set("b24_archetype", o.get_selected()) or self._on_generate(None))
        g8.add(r8)
        self.gen_stack.add_named(g8, "mode_8")

        g9 = Adw.PreferencesGroup()
        r9 = Adw.ComboRow(title="key shape", model=Gtk.StringList.new(["retail (10-digit)", "oem (23-digit)"]))
        r9.set_selected(st.get("legacy_mode", 0))
        r9.connect("notify::selected", lambda o, _: self.vault.set("legacy_mode", o.get_selected()) or self._on_generate(None))
        g9.add(r9)
        self.gen_stack.add_named(g9, "mode_9")

        g10 = Adw.PreferencesGroup()
        r10 = Adw.ActionRow(title="how long?", subtitle="length of the emoji soup")
        spin_emoji = Gtk.SpinButton.new_with_range(4, 64, 1)
        spin_emoji.set_value(st.get("emoji_len", df.get("emoji_len", 16)))
        spin_emoji.set_valign(Gtk.Align.CENTER)
        spin_emoji.connect("value-changed", lambda s: self.vault.set("emoji_len", int(s.get_value())) or self._on_generate(None))
        r10.add_suffix(spin_emoji)
        g10.add(r10)
        self.gen_stack.add_named(g10, "mode_10")

    def _on_generate(self, _btn) -> None:
        # if this breaks again im quitting
        if self._anim_timer:
            GLib.source_remove(self._anim_timer)
            self._anim_timer = None
            self.is_animating = False

        mode = self.vault.state.get("engine_mode", 0) if self.vault else 0
        result, self._current_type, entropy = ENGINE_FUNCS[mode](self.vault.state)

        if not result.startswith("ERR"):
            if not self._history or self._history[-1][0] != result:
                self._history.append((result, self._current_type, entropy))
                if len(self._history) > 50:
                    self._history.pop(0)
                self._history_idx = len(self._history) - 1
            self._update_history_buttons()

        self._display_result(result, self._current_type, entropy, animate=True)

        if self.vault and self.vault.state.get("auto_copy", False) and not result.startswith("ERR"):
            self._copy_val(result, silent=True)

    def _display_result(self, result: str, type_str: str, entropy: float, animate: bool = True) -> None:
        self._current_type = type_str
        if "ERR" in result or entropy <= 0:
            score, label, color_class = 0, "strength: absolutely garbage", "error"
        elif entropy < 45:
            score, label, color_class = 1, f"strength: wet paper towel ({int(entropy)} bits)", "error"
        elif entropy < 75:
            score, label, color_class = 2, f"strength: mid ({int(entropy)} bits)", "warning"
        elif entropy < 110:
            score, label, color_class = 3, f"strength: pretty beefy ({int(entropy)} bits)", "success"
        else:
            score, label, color_class = 4, f"strength: gigachad ({int(entropy)} bits)", "success"

        self.entropy_bar.set_value(score)
        self.entropy_lbl.set_label(label)

        # Remove old color classes
        for c in ["error", "warning", "success"]:
            self.entropy_lbl.remove_css_class(c)
        for c in ["ent-weak", "ent-mid", "ent-strong"]:
            self.entropy_bar.remove_css_class(c)

        bar_class = "ent-weak" if score <= 1 else ("ent-mid" if score == 2 else "ent-strong")
        self.entropy_bar.add_css_class(bar_class)
        self.entropy_lbl.add_css_class(color_class)
        self.crack_lbl.set_label(f"crack time: {estimate_crack_time(entropy)}")

        if animate and self.vault and self.vault.state.get("animations", True) and not result.startswith("ERR"):
            self.is_animating = True
            self._anim_target = result
            self._anim_frame = 0
            self._anim_timer = GLib.timeout_add(25, self._anim_tick)
        else:
            self.lbl_output.set_label(result)

    def _anim_tick(self) -> bool:
        # so i dont get blinded or die by it
        if self._anim_frame < len(self._anim_target):
            revealed = self._anim_target[:self._anim_frame]
            scrambled = "".join(
                secrets.choice("!@#$%&*0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ") if c not in "- :._" else c
                for c in self._anim_target[self._anim_frame:]
            )
            self.lbl_output.set_label(revealed + scrambled)
            speed = self.vault.state.get("anim_speed", 6)
            self._anim_frame += max(1, len(self._anim_target) // speed)
            return True

        self.lbl_output.set_label(self._anim_target)
        self.is_animating = False
        self._anim_timer = None
        return False

    def _on_save(self, _btn) -> None:
        val = self.lbl_output.get_label()
        if val.startswith("ERR") or val == "...":
            return self._toast("generate a value first.")

        if not self.vault.is_unlocked:
            self.app_stack.set_visible_child_name("vault")
            return self._toast("unlock the vault first.")

        lbl = self.entry_label.get_text().strip() or f"{self._current_type} ({time.strftime('%H:%M:%S')})"
        tag = self.entry_tag.get_text().strip()
        self.vault.add_record(lbl, val, self._current_type, tag)
        self._refresh_vault_list()
        self.entry_label.set_text("")
        self.entry_tag.set_text("")
        self._toast("saved to vault.")

    def _tab_vault(self) -> Gtk.Widget:
        self.vault_tab_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.vault_tab_stack.set_vhomogeneous(False)
        
        # lock screen view
        clamp = Adw.Clamp(maximum_size=380, valign=Gtk.Align.CENTER)
        box_lock = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20, margin_top=40, margin_bottom=40)
        box_lock.append(Adw.StatusPage(title="the vault of secrets", description="type the magic word or get out", icon_name="dialog-password-symbolic"))
        
        grp_pwd = Adw.PreferencesGroup()
        self.vault_unlock_entry = Adw.PasswordEntryRow(title="magic word")
        self.vault_unlock_entry.connect("entry-activated", self._on_vault_unlock_click)
        grp_pwd.add(self.vault_unlock_entry)
        box_lock.append(grp_pwd)

        row_btn = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.btn_unlock_vault = Gtk.Button(label="break in", css_classes=["suggested-action", "pill"])
        self.btn_unlock_vault.connect("clicked", self._on_vault_unlock_click)
        self.spinner_vault_unlock = Gtk.Spinner()
        row_btn.append(self.btn_unlock_vault)
        row_btn.append(self.spinner_vault_unlock)
        box_lock.append(row_btn)
        clamp.set_child(box_lock)
        self.vault_tab_stack.add_named(clamp, "locked")

        # unlocked view
        page_unlocked = Adw.PreferencesPage()

        grp_search = Adw.PreferencesGroup(title="find your garbage")
        search_box = Gtk.Box(spacing=8)

        self.vault_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        self.vault_list.set_filter_func(self._vault_filter)

        self.vault_search = Gtk.SearchEntry(placeholder_text="search labels or keys...", hexpand=True)
        self.vault_search.connect("search-changed", lambda _: self.vault_list.invalidate_filter())
        self.vault_search.connect("activate", lambda _: self.vault_list.grab_focus())

        self.vault_type_filter = Gtk.DropDown.new_from_strings(TYPE_FILTERS)
        self.vault_type_filter.connect("notify::selected", lambda *_: self.vault_list.invalidate_filter())

        self.vault_tag_filter = Gtk.SearchEntry(placeholder_text="tag...")
        self.vault_tag_filter.set_size_request(110, -1)
        self.vault_tag_filter.connect("search-changed", lambda _: self.vault_list.invalidate_filter())

        search_box.append(self.vault_search)
        search_box.append(self.vault_type_filter)
        search_box.append(self.vault_tag_filter)
        grp_search.add(search_box)
        page_unlocked.add(grp_search)

        self.grp_vault_items = Adw.PreferencesGroup(title="the hoard")

        self.vault_view_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.vault_view_stack.set_vhomogeneous(False)
        self.vault_view_stack.add_named(
            Adw.StatusPage(title="the stash is empty", description="generate something and shove it in.", icon_name="edit-clear-all-symbolic"),
            "empty"
        )

        scroll = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=360)
        scroll.set_child(self.vault_list)
        self.vault_view_stack.add_named(scroll, "list")

        self.grp_vault_items.add(self.vault_view_stack)
        page_unlocked.add(self.grp_vault_items)

        grp_backup = Adw.PreferencesGroup(title="backup and restore")
        row_backup = Adw.ActionRow(title="vault records", subtitle="json backup or wipe")
        btn_import = self._icon_btn("import", "document-open-symbolic", ["pill"], "import json into vault")
        btn_import.connect("clicked", self._on_import_stash)
        btn_export = self._icon_btn("export", "document-save-symbolic", ["pill"], "export decrypted json to clipboard")
        btn_export.connect("clicked", self._on_export_stash)
        btn_clear = self._icon_btn("clear", "user-trash-symbolic", ["pill", "destructive-action"], "clear all vault records")
        btn_clear.connect("clicked", self._on_clear_stash)
        row_backup.add_suffix(btn_import)
        row_backup.add_suffix(btn_export)
        row_backup.add_suffix(btn_clear)
        grp_backup.add(row_backup)
        page_unlocked.add(grp_backup)

        self.vault_tab_stack.add_named(page_unlocked, "unlocked")

        self.vault_tab_stack.set_visible_child_name("locked")
        return self.vault_tab_stack

    def _on_vault_unlock_click(self, *_) -> None:
        if not (pwd := self.vault_unlock_entry.get_text()): return
        self.vault_unlock_entry.set_sensitive(False)
        self.btn_unlock_vault.set_sensitive(False)
        self.spinner_vault_unlock.start()
        threading.Thread(target=lambda: GLib.idle_add(self._finish_vault_unlock, self.vault.unlock(pwd)), daemon=True).start()

    def _finish_vault_unlock(self, success: bool) -> bool:
        self.vault_unlock_entry.set_sensitive(True)
        self.btn_unlock_vault.set_sensitive(True)
        self.spinner_vault_unlock.stop()

        if success:
            self.bad_auth_count = 0
            self.vault_unlock_entry.set_text("")
            self.vault_tab_stack.set_visible_child_name("unlocked")
            self._sync_lock_ui()
            self._refresh_vault_list()
            self._last_activity = time.time()
            if not self._auto_lock_tmr:
                self._auto_lock_tmr = GLib.timeout_add_seconds(AUTO_LOCK_POLL_SECONDS, self._check_auto_lock)
            self._toast("vault unlocked.")
        else:
            self.vault_unlock_entry.set_text("")
            self.vault_unlock_entry.add_css_class("error")
            if self.vault.state.get("paranoia_mode", False):
                self.bad_auth_count += 1
                if self.bad_auth_count >= 3:
                    self._action_nuke(None)
                    self._toast("maximum failed attempts reached. vault erased.")
                    self.bad_auth_count = 0
                    return False
            self._toast("incorrect master password.")
            GLib.timeout_add(1000, lambda: self.vault_unlock_entry.remove_css_class("error") or False)
        return False

    def _vault_filter(self, row: Gtk.ListBoxRow) -> bool:
        if not hasattr(row, "_val"):
            return True
        q = self.vault_search.get_text().strip().lower()
        t = self.vault_tag_filter.get_text().strip().lower()

        selected_idx = self.vault_type_filter.get_selected()
        type_choice = TYPE_FILTERS[selected_idx] if 0 <= selected_idx < len(TYPE_FILTERS) else "all"
        item_type = getattr(row, "_type", "")

        type_match = True
        is_fav = getattr(row, "_fav", False)
        if type_choice == "favorites ⭐": type_match = bool(is_fav)
        elif type_choice == "passwords": type_match = item_type == "Password"
        elif type_choice == "passphrases": type_match = item_type == "Passphrase"
        elif type_choice == "pins & passcodes": type_match = item_type in ("PIN", "Passcode")
        elif type_choice == "product keys": type_match = "Win" in item_type or "License" in item_type
        elif type_choice == "api tokens": type_match = item_type in ("API Key", "UUIDv4", "Hex Secret")
        elif type_choice == "network configs": type_match = item_type in ("Hardware", "Network", "Hardware MAC", "IPv6 ULA", "WPA PSK", "WireGuard Secret")
        elif type_choice == "custom blocks": type_match = "Custom" in item_type
        elif type_choice == "masked keys": type_match = "Masked" in item_type

        label_text = getattr(row, "_label", "")
        title_ok = not q or q in label_text.lower() or q in getattr(row, "_val", "").lower()
        tag_ok = not t or t in getattr(row, "_tag", "").lower()
        return type_match and title_ok and tag_ok

    def _refresh_vault_list(self) -> None:
        while child := self.vault_list.get_first_child():
            self.vault_list.remove(child)
        if not self.vault.records:
            return self.vault_view_stack.set_visible_child_name("empty")
        self.vault_view_stack.set_visible_child_name("list")
        sorted_records = sorted(
            self.vault.records,
            key=lambda r: (0 if r.get("fav", False) else 1, r.get("label", "").lower())
        )
        for item in sorted_records:
            self._append_vault_row(item)

    def _append_vault_row(self, item: Dict[str, Any]) -> None:
        time_str = format_relative_time(item.get("timestamp", time.time()))
        masked_text = f"••••••••••••  ·  {time_str}"

        row = Adw.PreferencesRow(activatable=False)
        row._fav = item.get("fav", False)
        row._id = item["id"]
        row._label = item.get("label", "Untitled")
        row._tag = item.get("tag", "")
        row._val = item["val"]
        row._type = item.get("type", "")
        row._revealed = False

        badge_color = {
            "Password": "badge-green", "Passphrase": "badge-green",
            "Passcode": "badge-amber", "PIN": "badge-amber",
            "Custom Key": "badge-purple", "Masked Key": "badge-purple",
            "Hardware MAC": "badge-cyan", "IPv6 ULA": "badge-cyan", "UUIDv4": "badge-cyan"
        }.get(item["type"], "badge-blue")

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=10, margin_bottom=10, margin_start=12, margin_end=12)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_star = Gtk.Button(
            icon_name="starred-symbolic" if row._fav else "non-starred-symbolic",
            tooltip_text="unpin" if row._fav else "pin to top (star)",
            valign=Gtk.Align.CENTER,
            css_classes=["flat", "circular"] + (["fav-star"] if row._fav else [])
        )
        def _toggle_star(_btn, uid=item["id"]):
            new_fav = self.vault.toggle_fav(uid)
            self._refresh_vault_list()
            self._toast("pinned to top." if new_fav else "unpinned.")
        btn_star.connect("clicked", _toggle_star)
        top_row.append(btn_star)

        lbl_title = Gtk.Label(
            label=row._label,
            xalign=0,
            hexpand=True,
            ellipsize=Pango.EllipsizeMode.END,
            valign=Gtk.Align.CENTER,
            css_classes=["heading"]
        )
        top_row.append(lbl_title)
        top_row.append(self._badge(item["type"], badge_color))
        if row._tag:
            top_row.append(self._badge(row._tag, "badge-purple"))
        card.append(top_row)

        bot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_secret = Gtk.Label(
            label=masked_text,
            xalign=0,
            hexpand=True,
            selectable=True,
            wrap=True,
            valign=Gtk.Align.CENTER,
            css_classes=["vault-secret"]
        )
        bot_row.append(lbl_secret)

        acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2, valign=Gtk.Align.CENTER)
        rev = Gtk.Button(icon_name="view-conceal-symbolic", tooltip_text="peek", css_classes=["flat", "circular"])
        def _toggle_reveal(btn, r=row, lbl=lbl_secret, masked=masked_text):
            r._revealed = not r._revealed
            lbl.set_text(r._val if r._revealed else masked)
            btn.set_icon_name("view-reveal-symbolic" if r._revealed else "view-conceal-symbolic")
        rev.connect("clicked", _toggle_reveal)
        acts.append(rev)

        edit_btn = Gtk.Button(icon_name="document-edit-symbolic", tooltip_text="edit label/tag", css_classes=["flat", "circular"])
        edit_btn.connect("clicked", lambda _, it=item: self._show_edit_dialog(it))
        acts.append(edit_btn)

        cp = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="yoink", css_classes=["flat", "circular"])
        cp.connect("clicked", lambda _, v=item["val"]: self._copy_val(v))
        acts.append(cp)

        dl = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text="yeet", css_classes=["flat", "circular"])
        dl.connect("clicked", lambda _, uid=item["id"], rw=row: self._delete_record(uid, rw))
        acts.append(dl)

        bot_row.append(acts)
        card.append(bot_row)

        row.set_child(card)
        self.vault_list.append(row)

    def _show_edit_dialog(self, item: Dict[str, Any]) -> None:
        dialog = Adw.AlertDialog.new("edit stash record", None)
        dialog.add_response("cancel", "cancel")
        dialog.add_response("save", "save")
        dialog.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8)
        grp = Adw.PreferencesGroup()
        e_lbl = Adw.EntryRow(title="label", text=item.get("label", ""))
        e_tag = Adw.EntryRow(title="tag", text=item.get("tag", ""))
        grp.add(e_lbl)
        grp.add(e_tag)
        box.append(grp)
        dialog.set_extra_child(box)

        def _on_resp(d, resp):
            if resp == "save":
                new_lbl = e_lbl.get_text().strip() or item.get("label", "")
                new_tag = e_tag.get_text().strip()
                self.vault.update_record(item["id"], new_lbl, new_tag)
                self._refresh_vault_list()
                self._toast("record updated.")

        dialog.connect("response", _on_resp)
        dialog.present(self.win)

    def _on_export_stash(self, _btn) -> None:
        if not self.vault or not self.vault.is_unlocked:
            return self._toast("unlock the vault first.")
        exported = self.vault.export_vault_json()
        if cb := Gdk.Display.get_default().get_clipboard():
            cb.set(exported)
        self._toast(f"exported {len(self.vault.records)} records to clipboard.")

    def _on_import_stash(self, _btn) -> None:
        if not self.vault or not self.vault.is_unlocked:
            return self._toast("unlock the vault first.")

        dialog = Adw.AlertDialog.new("import records", "paste json records array below")
        dialog.add_response("cancel", "cancel")
        dialog.add_response("import", "import")
        dialog.set_response_appearance("import", Adw.ResponseAppearance.SUGGESTED)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8)
        buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=buf, wrap_mode=Gtk.WrapMode.CHAR, monospace=True)
        tv.set_size_request(-1, 140)
        sc = Gtk.ScrolledWindow(min_content_height=140, max_content_height=220)
        sc.set_child(tv)
        box.append(sc)
        dialog.set_extra_child(box)

        def _on_resp(d, resp):
            if resp == "import":
                raw = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
                if raw:
                    count = self.vault.import_vault_json(raw)
                    if count > 0:
                        self._refresh_vault_list()
                        self._toast(f"imported {count} records into vault.")
                    else:
                        self._toast("failed to parse json.")

        dialog.connect("response", _on_resp)
        dialog.present(self.win)


    def _on_clear_stash(self, _btn) -> None:
        dialog = Adw.AlertDialog.new("clear all records?", "this will delete all saved vault items.")
        dialog.add_response("cancel", "cancel")
        dialog.add_response("clear", "clear all")
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(d, resp):
            if resp == "clear":
                self.vault.clear_records()
                self._refresh_vault_list()
                self._toast("vault records cleared.")

        dialog.connect("response", _on_resp)
        dialog.present(self.win)

    def _delete_record(self, uid: str, rw: Gtk.ListBoxRow) -> None:
        self.vault.delete_record(uid)
        self.vault_list.remove(rw)
        if not self.vault.records:
            self.vault_view_stack.set_visible_child_name("empty")
        self._toast("record deleted.")

    def _copy_val(self, txt: str, silent: bool = False) -> None:
        if not txt or txt == "..." or txt.startswith("ERR:"):
            if not silent:
                self._toast("generate a value first.")
            return
        if cb := Gdk.Display.get_default().get_clipboard():
            cb.set(txt)
            if self._clipboard_tmr:
                GLib.source_remove(self._clipboard_tmr)
                self._clipboard_tmr = None
            ttl = self.vault.state.get("clipboard_ttl", 0) if self.vault else 0
            if ttl > 0:
                def _clear_cb():
                    if c := Gdk.Display.get_default().get_clipboard():
                        c.set("")
                    self._clipboard_tmr = None
                    return False
                self._clipboard_tmr = GLib.timeout_add_seconds(ttl, _clear_cb)
            if not silent:
                self._toast("copied to clipboard." + (f" (clearing in {ttl}s)" if ttl else ""))

    def _tab_settings(self) -> Gtk.Widget:
        page = Adw.PreferencesPage()
        st = self.vault.state if self.vault else {}
        df = self.vault.DEFAULTS if self.vault else {}

        g_sec = Adw.PreferencesGroup(title="security and storage")
        row_al = Adw.ActionRow(title="auto-lock timeout", subtitle="inactivity duration before locking the vault (minutes)")
        self.spin_auto_lock = Gtk.SpinButton.new_with_range(1, 60, 1)
        self.spin_auto_lock.set_value(st.get("auto_lock_mins", df.get("auto_lock_mins", 3)))
        self.spin_auto_lock.set_valign(Gtk.Align.CENTER)
        self.spin_auto_lock.connect("value-changed", lambda s: self.vault.set("auto_lock_mins", int(s.get_value())))
        row_al.add_suffix(self.spin_auto_lock)
        g_sec.add(row_al)

        self.row_vault_path = Adw.ActionRow(title="vault database path", subtitle=st.get("vault_path", DEFAULT_VAULT))
        self.row_vault_path.set_use_markup(False)
        btn_browse = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text="choose vault location", valign=Gtk.Align.CENTER, css_classes=["flat"])
        btn_browse.connect("clicked", self._on_browse_path)
        self.row_vault_path.add_suffix(btn_browse)
        g_sec.add(self.row_vault_path)

        row_paranoid = Adw.ActionRow(title="failed attempt lockout", subtitle="erase vault file after 3 incorrect passwords")
        sw_paranoid = Gtk.Switch(valign=Gtk.Align.CENTER, active=st.get("paranoia_mode", False))
        sw_paranoid.connect("state-set", lambda _, val: self.vault.set("paranoia_mode", val) or False)
        row_paranoid.add_suffix(sw_paranoid)
        g_sec.add(row_paranoid)

        row_clip = Adw.ActionRow(title="clipboard auto-clear timeout (seconds)", subtitle="0 to disable auto-clearing sensitive copied values")
        spin_clip = Gtk.SpinButton.new_with_range(0, 60, 1)
        spin_clip.set_value(st.get("clipboard_ttl", 0))
        spin_clip.set_valign(Gtk.Align.CENTER)
        spin_clip.connect("value-changed", lambda s: self.vault.set("clipboard_ttl", int(s.get_value())))
        row_clip.add_suffix(spin_clip)
        row_clip.add_prefix(Gtk.Image.new_from_icon_name("edit-clear-all-symbolic"))
        g_sec.add(row_clip)

        row_nuke = Adw.ActionRow(title="erase vault database", subtitle="permanently delete stored encrypted vault file")
        btn_nuke = self._icon_btn("erase vault", "user-trash-symbolic", ["destructive-action", "pill"])
        btn_nuke.connect("clicked", self._confirm_nuke)
        row_nuke.add_suffix(btn_nuke)
        g_sec.add(row_nuke)

        page.add(g_sec)

        g_vibes = Adw.PreferencesGroup(title="appearance")

        row_theme = Adw.ComboRow(title="color scheme", model=Gtk.StringList.new(["dark", "light", "system default"]))
        row_theme.set_selected(st.get("ui_theme", 2))
        row_theme.connect("notify::selected", lambda o, _: self.vault.set("ui_theme", o.get_selected()) or self._apply_theme())
        row_theme.add_prefix(Gtk.Image.new_from_icon_name("format-text-color-symbolic"))
        g_vibes.add(row_theme)

        row_font = Adw.ComboRow(title="monospace font", model=Gtk.StringList.new(["jetbrains mono", "fira code", "cascadia code", "system monospace"]))
        row_font.set_selected(min(st.get("ui_font", 0), 3))
        row_font.connect("notify::selected", lambda o, _: self.vault.set("ui_font", o.get_selected()) or self._apply_theme())
        row_font.add_prefix(Gtk.Image.new_from_icon_name("preferences-desktop-font-symbolic"))
        g_vibes.add(row_font)

        palette_names = [p[0] for p in PALETTES]
        row_palette = Adw.ComboRow(title="accent palette", model=Gtk.StringList.new(palette_names))
        row_palette.set_selected(st.get("palette_preset", 1))
        def _on_palette_change(combo, _):
            idx = combo.get_selected()
            if self.vault: self.vault.set("palette_preset", idx)
            if 0 < idx < len(PALETTES):
                self._updating_palette = True
                try:
                    color = PALETTES[idx][1]
                    if self.vault: self.vault.set("ui_accent", color)
                    self.row_accent.set_text(color)
                    rgba = Gdk.RGBA()
                    if rgba.parse(color):
                        self.btn_color_picker.set_rgba(rgba)
                    self._apply_theme()
                finally:
                    self._updating_palette = False
        row_palette.connect("notify::selected", _on_palette_change)
        row_palette.add_prefix(Gtk.Image.new_from_icon_name("applications-graphics-symbolic"))
        g_vibes.add(row_palette)

        self.row_accent = Adw.EntryRow(title="accent color (hex)")
        self.row_accent.set_text(st.get("ui_accent", "#ff2a5f"))
        def _on_accent_typed(entry):
            if self.vault:
                self.vault.set("ui_accent", entry.get_text())
                if not self._updating_palette and row_palette.get_selected() != 0:
                    row_palette.set_selected(0)
            self._apply_theme()
        self.row_accent.connect("changed", _on_accent_typed)
        self.row_accent.add_prefix(Gtk.Image.new_from_icon_name("color-select-symbolic"))

        color_dialog = Gtk.ColorDialog()
        self.btn_color_picker = Gtk.ColorDialogButton(dialog=color_dialog, valign=Gtk.Align.CENTER)
        init_rgba = Gdk.RGBA()
        if init_rgba.parse(st.get("ui_accent", "#ff2a5f")):
            self.btn_color_picker.set_rgba(init_rgba)
        def _on_color_picked(btn, _):
            if self._updating_palette:
                return
            picked = btn.get_rgba()
            hex_str = f"#{int(picked.red*255):02x}{int(picked.green*255):02x}{int(picked.blue*255):02x}"
            if self.vault: self.vault.set("ui_accent", hex_str)
            self.row_accent.set_text(hex_str)
            if row_palette.get_selected() != 0:
                row_palette.set_selected(0)
            self._apply_theme()
        self.btn_color_picker.connect("notify::rgba", _on_color_picked)
        self.row_accent.add_suffix(self.btn_color_picker)
        g_vibes.add(self.row_accent)

        row_autocopy = Adw.ActionRow(title="auto-copy", subtitle="copy newly generated items directly to clipboard")
        sw_autocopy = Gtk.Switch(valign=Gtk.Align.CENTER, active=st.get("auto_copy", False))
        sw_autocopy.connect("state-set", lambda _, val: self.vault.set("auto_copy", val) or False)
        row_autocopy.add_suffix(sw_autocopy)
        row_autocopy.add_prefix(Gtk.Image.new_from_icon_name("edit-copy-symbolic"))
        g_vibes.add(row_autocopy)

        row_glow = Adw.ActionRow(title="display glow", subtitle="shadow blur radius for key display (dark mode)")
        spin_glow = Gtk.SpinButton.new_with_range(0, 50, 1)
        spin_glow.set_value(st.get("ui_glow", 8))
        spin_glow.set_valign(Gtk.Align.CENTER)
        spin_glow.connect("value-changed", lambda s: self.vault.set("ui_glow", int(s.get_value())) or self._apply_theme())
        row_glow.add_suffix(spin_glow)
        g_vibes.add(row_glow)

        row_rad = Adw.ActionRow(title="border radius", subtitle="rounding radius for key display and badges (px)")
        spin_rad = Gtk.SpinButton.new_with_range(0, 40, 1)
        spin_rad.set_value(st.get("ui_radius", 12))
        spin_rad.set_valign(Gtk.Align.CENTER)
        spin_rad.connect("value-changed", lambda s: self.vault.set("ui_radius", int(s.get_value())) or self._apply_theme())
        row_rad.add_suffix(spin_rad)
        g_vibes.add(row_rad)

        row_opacity = Adw.ActionRow(title="window opacity", subtitle="window background transparency level")
        spin_op = Gtk.SpinButton.new_with_range(0.1, 1.0, 0.05)
        spin_op.set_value(st.get("ui_opacity", 1.0))
        spin_op.set_valign(Gtk.Align.CENTER)
        spin_op.connect("value-changed", lambda s: self.vault.set("ui_opacity", s.get_value()) or self._apply_theme())
        row_opacity.add_suffix(spin_op)
        row_opacity.add_prefix(Gtk.Image.new_from_icon_name("weather-clear-symbolic"))
        g_vibes.add(row_opacity)

        page.add(g_vibes)

        g_app = Adw.PreferencesGroup(title="behavior")
        row_ani = Adw.ActionRow(title="character roll animation", subtitle="animate output characters on generation")
        self.sw_ani = Gtk.Switch(valign=Gtk.Align.CENTER, active=st.get("animations", df.get("animations", True)))
        self.sw_ani.connect("state-set", lambda _, val: self.vault.set("animations", val) or False)
        row_ani.add_suffix(self.sw_ani)
        g_app.add(row_ani)
        row_anim_speed = Adw.ActionRow(title="animation speed", subtitle="tick divisor (higher is faster)")
        spin_anim = Gtk.SpinButton.new_with_range(1, 50, 1)
        spin_anim.set_value(st.get("anim_speed", 6))
        spin_anim.set_valign(Gtk.Align.CENTER)
        spin_anim.connect("value-changed", lambda s: self.vault.set("anim_speed", int(s.get_value())))
        row_anim_speed.add_suffix(spin_anim)
        row_anim_speed.add_prefix(Gtk.Image.new_from_icon_name("preferences-system-time-symbolic"))
        g_app.add(row_anim_speed)

        page.add(g_app)

        g_about = Adw.PreferencesGroup(title="about")
        g_about.add(Adw.ActionRow(title=APP_NAME, subtitle=f"v{APP_VERSION} · AES-256-GCM / PBKDF2-SHA256 (600k rounds)", activatable=False))
        page.add(g_about)
        return page

    def _confirm_nuke(self, _btn=None) -> None:
        dialog = Adw.AlertDialog.new("erase vault database?", "this permanently deletes the encrypted vault file on disk.")
        dialog.add_response("cancel", "cancel")
        dialog.add_response("erase", "erase vault")
        dialog.set_response_appearance("erase", Adw.ResponseAppearance.DESTRUCTIVE)

        def _on_resp(_d, resp):
            if resp == "erase":
                self._action_nuke(None)

        dialog.connect("response", _on_resp)
        dialog.present(self.win)

    def _action_lock(self, _btn=None) -> None:
        was_unlocked = bool(self.vault and self.vault.is_unlocked)
        if self.vault:
            self.vault.lock()
        if hasattr(self, "vault_tab_stack"):
            self.vault_tab_stack.set_visible_child_name("locked")
        if hasattr(self, "vault_list"):
            while child := self.vault_list.get_first_child():
                self.vault_list.remove(child)
        if self._auto_lock_tmr:
            GLib.source_remove(self._auto_lock_tmr)
            self._auto_lock_tmr = None
        self._sync_lock_ui()
        if was_unlocked:
            self._toast("vault locked.")

    def _action_nuke(self, _btn) -> None:
        path = self.vault.state.get("vault_path", DEFAULT_VAULT)
        if os.path.exists(path):
            os.remove(path)
        self._action_lock(None)
        self._toast("vault erased.")

    def _on_browse_path(self, _btn) -> None:
        dlg = Gtk.FileDialog(title="pick a datastore file")
        ff = Gtk.FileFilter()
        ff.set_name("datastore (*.dat)")
        ff.add_pattern("*.dat")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(ff)
        dlg.set_filters(filters)
        dlg.set_default_filter(ff)
        dlg.save(self.win, None, self._finish_browse)

    def _finish_browse(self, dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
        try:
            if f := dlg.save_finish(res):
                new_path = f.get_path()
                if not os.path.isdir(os.path.dirname(new_path)):
                    return self._toast("Invalid directory.")
                self.vault.set("vault_path", new_path)
                self.row_vault_path.set_subtitle(new_path)
                self._action_lock(None)
        except Exception:
            pass

def main():
    import signal
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = VaultForgeUI()
    try:
        sys.exit(app.run(sys.argv))
    except KeyboardInterrupt:
        sys.exit(130)

if __name__ == "__main__":
    main()

