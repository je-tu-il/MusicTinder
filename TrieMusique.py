# -*- coding: utf-8 -*-
import os
import random
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pygame
from mutagen import File

from session_manager import (
    DEFAULT_SESSION_FILE,
    LEGACY_SESSION_FILE,
    VALID_AUDIO_EXTENSIONS,
    build_session_state,
    clear_saved_session,
    export_session_json,
    format_conflict_warning,
    import_session_json,
    load_session_file,
    reconcile_session_files,
    safe_delete_permanently,
    safe_move_to_trash,
    save_session_json,
)

# Compatibilité avec d'éventuelles références externes
SESSION_FILE = DEFAULT_SESSION_FILE


def center_window(win, width, height, parent=None):
    """Centre une fenêtre Tkinter sur l'écran ou par rapport à sa fenêtre parente."""
    win.update_idletasks()
    if parent is not None and parent.winfo_viewable():
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        x = px + max(0, (pw - width) // 2)
        y = py + max(0, (ph - height) // 2)
    else:
        screen_w = win.winfo_screenwidth()
        screen_h = win.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


class MusicTinderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🔥 Tinder de la Musique v3 🎧")
        self.root.configure(bg="#2c3e50")
        self.root.minsize(640, 500)
        center_window(self.root, 760, 580)

        # Initialisation de Pygame pour l'audio (tolère l'absence de périphérique audio)
        self.audio_available = False
        try:
            pygame.mixer.init()
            self.audio_available = True
        except Exception as exc:
            print(f"Audio indisponible : {exc}")

        # Données de session
        self.folder_path = ""
        self.music_files = []
        self.keep_list = []
        self.delete_list = []
        self.current_index = 0
        self.current_song_total_time = 0
        self.current_song_start_offset = 0
        self.is_updating_progress = False
        self.settings_modal = None
        self.current_screen = "HomeScreen"

        # --- BARRE SUPÉRIEURE COMPACTE (TITRE + BOUTON PARAMÈTRES ⚙) ---
        self.top_bar = tk.Frame(self.root, bg="#243342", height=48)
        self.top_bar.pack(side="top", fill="x")
        self.top_bar.pack_propagate(False)

        self.lbl_header_title = tk.Label(
            self.top_bar,
            text="🎧 Music Tinder v3",
            font=("Helvetica", 12, "bold"),
            bg="#243342",
            fg="#ecf0f1",
        )
        self.lbl_header_title.pack(side="left", padx=16)

        self.lbl_folder_badge = tk.Label(
            self.top_bar,
            text="Aucun dossier actif",
            font=("Helvetica", 9),
            bg="#2c3e50",
            fg="#95a5a6",
            padx=10,
            pady=3,
        )
        self.lbl_folder_badge.pack(side="left", padx=6)

        self.btn_settings = tk.Button(
            self.top_bar,
            text="⚙",
            font=("Segoe UI Symbol", 15),
            bg="#34495e",
            fg="#ecf0f1",
            activebackground="#3d566e",
            activeforeground="white",
            bd=0,
            padx=11,
            pady=2,
            cursor="hand2",
            command=self.open_settings_modal,
        )
        self.btn_settings.pack(side="right", padx=14, pady=6)

        # --- GESTION DES ÉCRANS (GRID CENTRÉ PLEINE LARGEUR/HAUTEUR) ---
        self.container = tk.Frame(self.root, bg="#2c3e50")
        self.container.pack(expand=True, fill="both")
        self.container.grid_rowconfigure(0, weight=1)
        self.container.grid_columnconfigure(0, weight=1)

        self.frames = {}
        for F in (HomeScreen, TinderScreen, EndScreen):
            page_name = F.__name__
            frame = F(parent=self.container, controller=self)
            self.frames[page_name] = frame
            frame.grid(row=0, column=0, sticky="nsew")

        self.show_frame("HomeScreen")
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        # Reprise automatique de la dernière session en cours à la réouverture
        self.root.after(80, self.auto_resume_last_session)

    def update_header_badge(self):
        if self.folder_path:
            folder_name = os.path.basename(os.path.normpath(self.folder_path)) or self.folder_path
            self.lbl_folder_badge.config(text=f"📁 {folder_name}", fg="#38bdf8", bg="#1f2d3a")
        else:
            self.lbl_folder_badge.config(text="Aucun dossier actif", fg="#95a5a6", bg="#2c3e50")

    def show_frame(self, page_name):
        self.current_screen = page_name
        frame = self.frames[page_name]
        frame.tkraise()

        # Activer/Désactiver les touches claviers selon l'écran
        if page_name == "TinderScreen":
            self.root.bind("<Left>", self._on_key_left)
            self.root.bind("<Right>", self._on_key_right)
            self.root.bind("<Up>", self._on_key_up)
            frame.focus_set()
        else:
            self.root.unbind("<Left>")
            self.root.unbind("<Right>")
            self.root.unbind("<Up>")

    def _modal_is_open(self):
        return self.settings_modal is not None and self.settings_modal.winfo_exists()

    def _on_key_left(self, _event):
        if not self._modal_is_open():
            self.swipe_left()

    def _on_key_right(self, _event):
        if not self._modal_is_open():
            self.swipe_right()

    def _on_key_up(self, _event):
        if not self._modal_is_open():
            self.undo_last()

    # --- REPRISE AUTOMATIQUE & GESTION DE SESSION ---

    def current_state_dict(self):
        return build_session_state(
            folder_path=self.folder_path,
            music_files=self.music_files,
            current_index=self.current_index,
            keep_list=self.keep_list,
            delete_list=self.delete_list,
            completed=(self.current_screen == "EndScreen" or (
                bool(self.music_files) and self.current_index >= len(self.music_files)
            )),
        )

    def auto_resume_last_session(self):
        saved = load_session_file(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
        if not saved:
            return
        self._apply_session_state(saved, from_auto_resume=True)

    def _apply_session_state(self, raw_state, from_auto_resume=False):
        cleaned, report = reconcile_session_files(raw_state)

        if report["is_empty_session"]:
            clear_saved_session(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
            self._reset_memory_state()
            self.show_frame("HomeScreen")
            if report["has_conflicts"]:
                messagebox.showwarning(
                    "Fichiers introuvables",
                    "Les pistes de la dernière session ne sont plus présentes sur le disque.\n"
                    "La session a été réinitialisée proprement.",
                )
            return False

        self.stop_current_song()
        self.folder_path = cleaned["folder_path"]
        self.music_files = cleaned["music_files"]
        self.current_index = cleaned["current_index"]
        self.keep_list = cleaned["keep_list"]
        self.delete_list = cleaned["delete_list"]
        self.update_header_badge()
        self.save_session()

        if self.current_index < len(self.music_files):
            self.start_tinder()
        else:
            self.show_results()

        if report["has_conflicts"]:
            messagebox.showwarning(
                "Conflits résolus automatiquement",
                format_conflict_warning(report),
            )
        elif not from_auto_resume:
            messagebox.showinfo(
                "Import réussi",
                f"Session restaurée : {len(self.music_files)} piste(s), "
                f"progression {self.current_index}/{len(self.music_files)}.",
            )
        return True

    def _reset_memory_state(self):
        self.stop_current_song()
        self.folder_path = ""
        self.music_files = []
        self.keep_list = []
        self.delete_list = []
        self.current_index = 0
        self.current_song_total_time = 0
        self.current_song_start_offset = 0
        self.frames["TinderScreen"].set_notice("")
        self.update_header_badge()

    # --- PARAMÈTRES (MODALE ⚙) : EXPORT / IMPORT / RESET ---

    def open_settings_modal(self):
        if self._modal_is_open():
            self.settings_modal.lift()
            self.settings_modal.focus_force()
            return

        modal = tk.Toplevel(self.root)
        self.settings_modal = modal
        modal.title("⚙ Paramètres & Sauvegarde")
        modal.configure(bg="#243342")
        modal.resizable(False, False)
        modal.transient(self.root)
        modal.grab_set()
        center_window(modal, 420, 410, parent=self.root)

        wrapper = tk.Frame(modal, bg="#243342", padx=24, pady=20)
        wrapper.pack(expand=True, fill="both")

        tk.Label(
            wrapper,
            text="⚙ Paramètres de Session",
            font=("Helvetica", 15, "bold"),
            bg="#243342",
            fg="white",
        ).pack(pady=(0, 8))

        if self.folder_path and self.music_files:
            folder_name = os.path.basename(os.path.normpath(self.folder_path)) or self.folder_path
            summary = (
                f"Dossier : {folder_name}\n"
                f"Progression : {min(self.current_index, len(self.music_files))} / {len(self.music_files)} "
                f"• 💚 {len(self.keep_list)} • ❌ {len(self.delete_list)}"
            )
        else:
            summary = "Aucune session active en mémoire."

        self._modal_summary_lbl = tk.Label(
            wrapper,
            text=summary,
            font=("Helvetica", 10),
            bg="#2c3e50",
            fg="#bdc3c7",
            padx=12,
            pady=10,
            justify="center",
            wraplength=360,
        )
        self._modal_summary_lbl.pack(fill="x", pady=(0, 16))

        btn_opts = dict(
            font=("Helvetica", 11, "bold"),
            fg="white",
            bd=0,
            padx=14,
            pady=10,
            cursor="hand2",
            anchor="center",
        )

        tk.Button(
            wrapper,
            text="📤 Exporter la sauvegarde (JSON)",
            bg="#2980b9",
            activebackground="#3498db",
            command=self.export_progress_dialog,
            **btn_opts,
        ).pack(fill="x", pady=5)

        tk.Button(
            wrapper,
            text="📥 Importer une sauvegarde (JSON)",
            bg="#16a085",
            activebackground="#1abc9c",
            command=self.import_progress_dialog,
            **btn_opts,
        ).pack(fill="x", pady=5)

        tk.Button(
            wrapper,
            text="📂 Changer de dossier musical",
            bg="#34495e",
            activebackground="#46627f",
            command=self._change_folder_from_modal,
            **btn_opts,
        ).pack(fill="x", pady=5)

        tk.Button(
            wrapper,
            text="🔄 Réinitialiser la progression",
            bg="#c0392b",
            activebackground="#e74c3c",
            command=self.reset_progression,
            **btn_opts,
        ).pack(fill="x", pady=5)

        tk.Button(
            wrapper,
            text="Fermer",
            font=("Helvetica", 10),
            bg="#7f8c8d",
            fg="white",
            bd=0,
            padx=12,
            pady=8,
            cursor="hand2",
            command=self._close_settings_modal,
        ).pack(fill="x", pady=(14, 0))

        modal.protocol("WM_DELETE_WINDOW", self._close_settings_modal)

    def _close_settings_modal(self):
        if self._modal_is_open():
            self.settings_modal.grab_release()
            self.settings_modal.destroy()
        self.settings_modal = None
        if self.current_screen == "TinderScreen":
            self.frames["TinderScreen"].focus_set()

    def _change_folder_from_modal(self):
        self._close_settings_modal()
        self.select_directory()

    def export_progress_dialog(self):
        state = None
        if self.music_files or self.keep_list or self.delete_list:
            state = self.current_state_dict()
        else:
            state = load_session_file(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)

        if not state or (not state["music_files"] and not state["keep_list"] and not state["delete_list"]):
            messagebox.showinfo(
                "Aucune sauvegarde",
                "Il n'y a aucune progression en cours à exporter.",
                parent=self.settings_modal if self._modal_is_open() else self.root,
            )
            return

        default_name = "musictinder_sauvegarde.json"
        target_path = filedialog.asksaveasfilename(
            parent=self.settings_modal if self._modal_is_open() else self.root,
            title="Exporter la progression MusicTinder",
            defaultextension=".json",
            initialfile=default_name,
            filetypes=[("Fichier JSON", "*.json"), ("Tous les fichiers", "*.*")],
        )
        if not target_path:
            return

        try:
            export_session_json(state, target_path)
            messagebox.showinfo(
                "Export réussi",
                f"Progression exportée vers :\n{target_path}",
                parent=self.settings_modal if self._modal_is_open() else self.root,
            )
        except Exception as exc:
            messagebox.showerror(
                "Erreur d'export",
                f"Impossible d'exporter la sauvegarde :\n{exc}",
                parent=self.settings_modal if self._modal_is_open() else self.root,
            )

    def import_progress_dialog(self):
        parent = self.settings_modal if self._modal_is_open() else self.root
        source_path = filedialog.askopenfilename(
            parent=parent,
            title="Importer une progression MusicTinder (JSON)",
            filetypes=[("Fichier JSON", "*.json"), ("Tous les fichiers", "*.*")],
        )
        if not source_path:
            return

        try:
            imported = import_session_json(source_path)
        except Exception as exc:
            messagebox.showerror(
                "Sauvegarde invalide",
                f"Impossible de lire ce fichier de sauvegarde :\n{exc}",
                parent=parent,
            )
            return

        self._close_settings_modal()
        self._apply_session_state(imported, from_auto_resume=False)

    def reset_progression(self):
        parent = self.settings_modal if self._modal_is_open() else self.root
        has_saved = os.path.exists(DEFAULT_SESSION_FILE) or os.path.exists(LEGACY_SESSION_FILE)
        if not (self.music_files or self.keep_list or self.delete_list or has_saved):
            messagebox.showinfo("Info", "Aucune progression active à réinitialiser.", parent=parent)
            return

        confirm = messagebox.askyesno(
            "Réinitialiser la progression",
            "Voulez-vous vraiment réinitialiser toute la progression et effacer la sauvegarde en cours ?",
            parent=parent,
        )
        if not confirm:
            return

        clear_saved_session(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
        self._reset_memory_state()
        self._close_settings_modal()
        self.show_frame("HomeScreen")
        messagebox.showinfo("Réinitialisé", "La progression a été réinitialisée avec succès.")

    # --- LOGIQUE TINDER ---

    def select_directory(self):
        initial_dir = os.path.dirname(self.folder_path) if self.folder_path and os.path.exists(self.folder_path) else None
        path = filedialog.askdirectory(
            title="Sélectionne ton dossier de musiques",
            initialdir=initial_dir,
        )
        if not path:
            return

        files_found = []
        for root_dir, _dirs, files in os.walk(path):
            for file in files:
                if file.lower().endswith(VALID_AUDIO_EXTENSIONS):
                    files_found.append(os.path.join(root_dir, file))

        if not files_found:
            messagebox.showwarning("Oops", "Aucune musique trouvée dans ce dossier.")
            return

        self.stop_current_song()
        self.folder_path = path
        self.music_files = files_found
        random.shuffle(self.music_files)
        self.current_index = 0
        self.keep_list = []
        self.delete_list = []
        self.frames["TinderScreen"].set_notice("")
        self.update_header_badge()
        self.start_tinder()

    def start_tinder(self):
        self.show_frame("TinderScreen")
        self.frames["TinderScreen"].update_counts(len(self.keep_list), len(self.delete_list))
        self.save_session()
        self.play_next()

    def _skip_missing_at_current_index(self):
        skipped = []
        while self.current_index < len(self.music_files):
            candidate = self.music_files[self.current_index]
            if os.path.isfile(candidate):
                break
            skipped.append(os.path.basename(candidate))
            self.music_files.pop(self.current_index)
        if skipped:
            self.save_session()
            msg = f"⚠ {len(skipped)} fichier(s) manquant(s) ignoré(s) : {skipped[0]}"
            self.frames["TinderScreen"].set_notice(msg)
        return len(skipped)

    def play_next(self):
        self._skip_missing_at_current_index()
        if self.current_index >= len(self.music_files):
            self.show_results()
            return

        current_file = self.music_files[self.current_index]
        filename = os.path.basename(current_file)

        self.frames["TinderScreen"].update_track_info(
            filename,
            self.current_index + 1,
            len(self.music_files),
        )
        self.frames["TinderScreen"].update_counts(len(self.keep_list), len(self.delete_list))

        try:
            audio = File(current_file)
            if audio and audio.info:
                self.current_song_total_time = audio.info.length
                self.current_song_start_offset = self.current_song_total_time / 2
            else:
                self.current_song_total_time = 60.0
                self.current_song_start_offset = 30.0

            if self.audio_available:
                pygame.mixer.music.load(current_file)
                try:
                    pygame.mixer.music.play(start=self.current_song_start_offset)
                except pygame.error:
                    self.current_song_start_offset = 0.0
                    pygame.mixer.music.play()
                self.is_updating_progress = True
                self.update_progress_bar()
            else:
                self.frames["TinderScreen"].update_progress_ui(0, self.current_song_total_time)

        except Exception as exc:
            print(f"Erreur de lecture ({filename}) : {exc}")
            self.frames["TinderScreen"].set_notice(f"⚠ Lecture impossible : {filename} (ignoré)")
            self.current_index += 1
            self.save_session()
            self.play_next()

    def stop_current_song(self):
        self.is_updating_progress = False
        if self.audio_available:
            try:
                pygame.mixer.music.stop()
                if hasattr(pygame.mixer.music, "unload"):
                    pygame.mixer.music.unload()
            except Exception:
                pass

    # --- ACTIONS ---

    def _handle_swipe(self, target_list):
        if self.current_index >= len(self.music_files):
            return
        self.stop_current_song()
        current_file = self.music_files[self.current_index]

        if not os.path.isfile(current_file):
            self.music_files.pop(self.current_index)
            self.frames["TinderScreen"].set_notice(
                f"⚠ Fichier absent du disque ignoré : {os.path.basename(current_file)}"
            )
            self.save_session()
            self.play_next()
            return

        if current_file not in target_list:
            target_list.append(current_file)
        self.current_index += 1
        self.save_session()
        self.play_next()

    def swipe_left(self):
        self._handle_swipe(self.delete_list)

    def swipe_right(self):
        self._handle_swipe(self.keep_list)

    def undo_last(self):
        if self.current_index <= 0:
            return
        self.stop_current_song()

        while self.current_index > 0:
            self.current_index -= 1
            prev_file = self.music_files[self.current_index]

            if prev_file in self.keep_list:
                self.keep_list.remove(prev_file)
            if prev_file in self.delete_list:
                self.delete_list.remove(prev_file)

            if os.path.isfile(prev_file):
                self.save_session()
                self.play_next()
                return

            self.music_files.pop(self.current_index)
            self.frames["TinderScreen"].set_notice(
                f"⚠ Piste précédente absente du disque : {os.path.basename(prev_file)}"
            )

        self.save_session()
        self.play_next()

    def seek_music(self, percent_str):
        if not self.audio_available or self.current_song_total_time <= 0:
            return
        try:
            percent = float(percent_str)
            new_time = (percent / 100) * self.current_song_total_time
            self.current_song_start_offset = new_time
            pygame.mixer.music.stop()
            try:
                pygame.mixer.music.play(start=new_time)
            except pygame.error:
                self.current_song_start_offset = 0.0
                pygame.mixer.music.play()
        except Exception as exc:
            print(f"Erreur lors du déplacement : {exc}")

    # --- BARRE DE PROGRESSION ---

    def update_progress_bar(self):
        if not self.audio_available or not self.is_updating_progress or not pygame.mixer.music.get_busy():
            return

        current_pos_ms = pygame.mixer.music.get_pos()
        if current_pos_ms == -1:
            return

        current_time_sec = self.current_song_start_offset + (current_pos_ms / 1000)
        self.frames["TinderScreen"].update_progress_ui(
            current_time_sec,
            self.current_song_total_time,
        )
        self.root.after(200, self.update_progress_bar)

    # --- GESTION DES RÉSULTATS FINAUX ---

    def show_results(self):
        self.stop_current_song()
        cleaned, report = reconcile_session_files(self.current_state_dict())
        self.keep_list = cleaned["keep_list"]
        self.delete_list = cleaned["delete_list"]
        self.music_files = cleaned["music_files"]
        self.current_index = cleaned["current_index"]

        self.show_frame("EndScreen")
        self.frames["EndScreen"].fill_lists(self.keep_list, self.delete_list)

        if self.keep_list or self.delete_list:
            self.save_session()
        else:
            clear_saved_session(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)

        if report["has_conflicts"]:
            messagebox.showwarning("Conflits détectés", format_conflict_warning(report))

    def move_to_trash_folder(self):
        if not self.delete_list:
            messagebox.showinfo("Info", "Il n'y a aucune musique à déplacer.")
            return

        self.stop_current_song()
        result = safe_move_to_trash(self.delete_list, self.folder_path)
        handled = set(result["moved"]) | set(result["missing"])
        self.delete_list = [f for f in self.delete_list if f not in handled]
        self.keep_list = [f for f in self.keep_list if os.path.isfile(f)]
        self.frames["EndScreen"].fill_lists(self.keep_list, self.delete_list)

        if not self.delete_list:
            clear_saved_session(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
        else:
            self.save_session()

        lines = [f"{len(result['moved'])} fichier(s) déplacé(s) dans :\n{result['trash_dir']}"]
        if result["missing"]:
            lines.append(f"\n⚠ {len(result['missing'])} fichier(s) déjà absent(s) du disque ont été ignoré(s).")
        if result["errors"]:
            lines.append(f"\n❌ {len(result['errors'])} erreur(s) lors du déplacement.")

        if result["errors"] or result["missing"]:
            messagebox.showwarning("Déplacement terminé avec alertes", "\n".join(lines))
        else:
            messagebox.showinfo("Succès 📦", "\n".join(lines))

    def delete_permanently(self):
        if not self.delete_list:
            messagebox.showinfo("Info", "Il n'y a aucune musique à supprimer.")
            return

        confirm = messagebox.askyesno(
            "Attention ⚠️",
            f"Supprimer DÉFINITIVEMENT {len(self.delete_list)} fichiers de ton disque dur ?",
        )
        if not confirm:
            return

        self.stop_current_song()
        result = safe_delete_permanently(self.delete_list)
        handled = set(result["deleted"]) | set(result["missing"])
        self.delete_list = [f for f in self.delete_list if f not in handled]
        self.keep_list = [f for f in self.keep_list if os.path.isfile(f)]
        self.frames["EndScreen"].fill_lists(self.keep_list, self.delete_list)

        if not self.delete_list:
            clear_saved_session(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
        else:
            self.save_session()

        lines = [f"{len(result['deleted'])} fichier(s) supprimé(s) définitivement."]
        if result["missing"]:
            lines.append(f"⚠ {len(result['missing'])} fichier(s) déjà absent(s) du disque ont été ignoré(s).")
        if result["errors"]:
            lines.append(f"❌ {len(result['errors'])} fichier(s) n'ont pas pu être supprimés.")

        if result["errors"] or result["missing"]:
            messagebox.showwarning("Suppression terminée avec alertes", "\n".join(lines))
        else:
            messagebox.showinfo("Succès", "\n".join(lines))

    def return_home(self):
        self.stop_current_song()
        self.show_frame("HomeScreen")

    # --- SAUVEGARDE ET FERMETURE ---

    def save_session(self):
        if not self.folder_path and not self.music_files:
            return
        try:
            save_session_json(self.current_state_dict(), DEFAULT_SESSION_FILE)
        except Exception as exc:
            print(f"Erreur sauvegarde session : {exc}")

    def load_session(self):
        saved = load_session_file(DEFAULT_SESSION_FILE, LEGACY_SESSION_FILE)
        if saved:
            self._apply_session_state(saved, from_auto_resume=True)
        else:
            self.show_frame("HomeScreen")

    def on_closing(self):
        if self.music_files or self.keep_list or self.delete_list:
            self.save_session()
        self.stop_current_song()
        if self.audio_available:
            pygame.quit()
        self.root.destroy()


# --- CLASSES D'ÉCRANS (FRAMES) ---

class HomeScreen(tk.Frame):
    def __init__(self, parent, controller):
        tk.Frame.__init__(self, parent, bg="#2c3e50")
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        center_box = tk.Frame(self, bg="#2c3e50")
        center_box.grid(row=0, column=0)

        tk.Label(
            center_box,
            text="🎧 Welcome to 🎧\nMusic Tinder v3",
            font=("Helvetica", 24, "bold"),
            bg="#2c3e50",
            fg="white",
            justify="center",
        ).pack(pady=(0, 26))

        tk.Button(
            center_box,
            text="📁 Choisir un dossier musical",
            font=("Helvetica", 14, "bold"),
            bg="#3498db",
            activebackground="#2980b9",
            fg="white",
            activeforeground="white",
            bd=0,
            padx=24,
            pady=12,
            cursor="hand2",
            command=controller.select_directory,
        ).pack(pady=10)

        tk.Label(
            center_box,
            text="Raccourcis : ← (Jeter) | → (Garder) | ↑ (Annuler)",
            font=("Helvetica", 11),
            bg="#2c3e50",
            fg="#bdc3c7",
        ).pack(pady=(22, 6))

        tk.Label(
            center_box,
            text="Paramètres, import/export JSON et réinitialisation via ⚙ en haut à droite",
            font=("Helvetica", 9),
            bg="#2c3e50",
            fg="#95a5a6",
        ).pack()


class TinderScreen(tk.Frame):
    def __init__(self, parent, controller):
        tk.Frame.__init__(self, parent, bg="#2c3e50")
        self.controller = controller
        self.is_dragging = False

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        center_box = tk.Frame(self, bg="#2c3e50", width=620)
        center_box.grid(row=0, column=0, sticky="ew", padx=40)

        self.lbl_song_title = tk.Label(
            center_box,
            text="Titre de la musique",
            font=("Helvetica", 15, "bold"),
            bg="#2c3e50",
            fg="white",
            wraplength=580,
            justify="center",
        )
        self.lbl_song_title.pack(pady=(10, 8))

        self.lbl_progress_num = tk.Label(
            center_box,
            text="Track: 0 / 0",
            font=("Helvetica", 10),
            bg="#2c3e50",
            fg="#bdc3c7",
        )
        self.lbl_progress_num.pack()

        # Zone Barre de Progression Interactive (Scale)
        progress_frame = tk.Frame(center_box, bg="#2c3e50")
        progress_frame.pack(fill="x", padx=20, pady=22)

        self.time_slider = ttk.Scale(progress_frame, from_=0, to=100, orient="horizontal")
        self.time_slider.pack(fill="x")
        self.time_slider.bind("<ButtonPress-1>", self.on_slider_press)
        self.time_slider.bind("<ButtonRelease-1>", self.on_slider_release)

        self.lbl_time_status = tk.Label(
            progress_frame,
            text="00:00 / 00:00",
            font=("Consolas", 10),
            bg="#2c3e50",
            fg="white",
        )
        self.lbl_time_status.pack(pady=6)

        # Zone des boutons (Swipe & Undo)
        btn_frame = tk.Frame(center_box, bg="#2c3e50")
        btn_frame.pack(pady=16)

        tk.Button(
            btn_frame,
            text="❌ Jeter (←)",
            font=("Helvetica", 12, "bold"),
            bg="#e74c3c",
            activebackground="#c0392b",
            fg="white",
            activeforeground="white",
            width=13,
            bd=0,
            padx=10,
            pady=11,
            cursor="hand2",
            command=controller.swipe_left,
        ).pack(side="left", padx=12)

        tk.Button(
            btn_frame,
            text="↩️ Retour (↑)",
            font=("Helvetica", 11, "bold"),
            bg="#7f8c8d",
            activebackground="#95a5a6",
            fg="white",
            activeforeground="white",
            width=12,
            bd=0,
            padx=10,
            pady=11,
            cursor="hand2",
            command=controller.undo_last,
        ).pack(side="left", padx=12)

        tk.Button(
            btn_frame,
            text="💚 Garder (→)",
            font=("Helvetica", 12, "bold"),
            bg="#2ecc71",
            activebackground="#27ae60",
            fg="white",
            activeforeground="white",
            width=13,
            bd=0,
            padx=10,
            pady=11,
            cursor="hand2",
            command=controller.swipe_right,
        ).pack(side="left", padx=12)

        self.lbl_counts = tk.Label(
            center_box,
            text="💚 0 gardée(s)   •   ❌ 0 à jeter",
            font=("Helvetica", 10),
            bg="#2c3e50",
            fg="#95a5a6",
        )
        self.lbl_counts.pack(pady=(10, 4))

        self.lbl_notice = tk.Label(
            center_box,
            text="",
            font=("Helvetica", 9, "italic"),
            bg="#2c3e50",
            fg="#f39c12",
            wraplength=560,
        )
        self.lbl_notice.pack(pady=(4, 0))

    def on_slider_press(self, _event):
        self.is_dragging = True

    def on_slider_release(self, _event):
        self.is_dragging = False
        self.controller.seek_music(self.time_slider.get())

    def update_track_info(self, title, current, total):
        self.lbl_song_title.config(text=f"🎵 {title}")
        self.lbl_progress_num.config(text=f"Track: {current} / {total}")
        self.time_slider.set(0)

    def update_counts(self, keep_count, delete_count):
        self.lbl_counts.config(text=f"💚 {keep_count} gardée(s)   •   ❌ {delete_count} à jeter")

    def set_notice(self, text):
        self.lbl_notice.config(text=text)

    def update_progress_ui(self, current_sec, total_sec):
        current_fmt = self.format_time(current_sec)
        total_fmt = self.format_time(total_sec)
        self.lbl_time_status.config(text=f"{current_fmt} / {total_fmt}")

        if total_sec > 0 and not self.is_dragging:
            percent = (current_sec / total_sec) * 100
            self.time_slider.set(percent)

    @staticmethod
    def format_time(seconds):
        return f"{int(seconds // 60):02}:{int(seconds % 60):02}"


class EndScreen(tk.Frame):
    def __init__(self, parent, controller):
        tk.Frame.__init__(self, parent, bg="#2c3e50")
        self.controller = controller
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        tk.Label(
            self,
            text="🎉 Session terminée !",
            font=("Helvetica", 18, "bold"),
            bg="#2c3e50",
            fg="white",
        ).grid(row=0, column=0, pady=(16, 8))

        lists_frame = tk.Frame(self, bg="#2c3e50")
        lists_frame.grid(row=1, column=0, sticky="nsew", padx=24, pady=8)
        lists_frame.grid_rowconfigure(0, weight=1)
        lists_frame.grid_columnconfigure(0, weight=1)
        lists_frame.grid_columnconfigure(1, weight=1)

        col_keep = tk.Frame(lists_frame, bg="#2c3e50")
        col_keep.grid(row=0, column=0, sticky="nsew", padx=10)
        self.lbl_keep_header = tk.Label(
            col_keep, text="💚 Gardées (0)", font=("Helvetica", 12, "bold"), bg="#2c3e50", fg="#2ecc71"
        )
        self.lbl_keep_header.pack(pady=(0, 6))
        self.listbox_keep = tk.Listbox(
            col_keep, bg="#34495e", fg="white", bd=0, highlightthickness=0, selectbackground="#16a085"
        )
        self.listbox_keep.pack(fill="both", expand=True, pady=4)

        col_del = tk.Frame(lists_frame, bg="#2c3e50")
        col_del.grid(row=0, column=1, sticky="nsew", padx=10)
        self.lbl_del_header = tk.Label(
            col_del, text="❌ À supprimer (0)", font=("Helvetica", 12, "bold"), bg="#2c3e50", fg="#e74c3c"
        )
        self.lbl_del_header.pack(pady=(0, 6))
        self.listbox_delete = tk.Listbox(
            col_del, bg="#34495e", fg="white", bd=0, highlightthickness=0, selectbackground="#c0392b"
        )
        self.listbox_delete.pack(fill="both", expand=True, pady=4)

        footer_actions = tk.Frame(self, bg="#2c3e50")
        footer_actions.grid(row=2, column=0, pady=(6, 18))

        tk.Button(
            footer_actions,
            text="📦 Déplacer vers corbeille",
            font=("Helvetica", 10, "bold"),
            bg="#e67e22",
            activebackground="#d35400",
            fg="white",
            bd=0,
            padx=12,
            pady=8,
            cursor="hand2",
            command=controller.move_to_trash_folder,
        ).pack(side="left", padx=6)

        tk.Button(
            footer_actions,
            text="🗑️ Supprimer définitivement",
            font=("Helvetica", 10, "bold"),
            bg="#c0392b",
            activebackground="#a93226",
            fg="white",
            bd=0,
            padx=12,
            pady=8,
            cursor="hand2",
            command=controller.delete_permanently,
        ).pack(side="left", padx=6)

        tk.Button(
            footer_actions,
            text="🏠 Accueil",
            font=("Helvetica", 10, "bold"),
            bg="#3498db",
            activebackground="#2980b9",
            fg="white",
            bd=0,
            padx=12,
            pady=8,
            cursor="hand2",
            command=controller.return_home,
        ).pack(side="left", padx=6)

    def fill_lists(self, keep_list, delete_list):
        self.listbox_keep.delete(0, tk.END)
        self.listbox_delete.delete(0, tk.END)
        self.lbl_keep_header.config(text=f"💚 Gardées ({len(keep_list)})")
        self.lbl_del_header.config(text=f"❌ À supprimer ({len(delete_list)})")
        for file in keep_list:
            self.listbox_keep.insert(tk.END, os.path.basename(file))
        for file in delete_list:
            self.listbox_delete.insert(tk.END, os.path.basename(file))


if __name__ == "__main__":
    root = tk.Tk()
    app = MusicTinderApp(root)
    root.mainloop()
