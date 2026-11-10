import os
import random
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pygame
from mutagen import File
import pickle

# Fichier de sauvegarde temporaire
SESSION_FILE = os.path.join(os.path.expanduser("~"), "music_tinder_session.pkl")

class MusicTinderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("🔥 Tinder de la Musique v3 🎧")
        self.root.geometry("700x550")
        self.root.configure(bg="#2c3e50")

        # Initialisation de Pygame pour l'audio
        pygame.mixer.init()
        
        # Données de session
        self.folder_path = ""
        self.music_files = []
        self.keep_list = []
        self.delete_list = []
        self.current_index = 0
        self.current_song_total_time = 0
        self.current_song_start_offset = 0
        self.is_updating_progress = False

        # --- GESTION DES ECRANS ---
        self.container = tk.Frame(self.root, bg="#2c3e50")
        self.container.pack(expand=True, fill="both")
        
        self.frames = {}
        for F in (HomeScreen, TinderScreen, EndScreen):
            page_name = F.__name__
            frame = F(parent=self.container, controller=self)
            self.frames[page_name] = frame
            frame.grid(row=0, column=0, sticky="nsew")

        self.show_frame("HomeScreen")

        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    def show_frame(self, page_name):
        frame = self.frames[page_name]
        frame.tkraise()
        
        # Activer/Désactiver les touches claviers selon l'écran
        if page_name == "TinderScreen":
            self.root.bind("<Left>", lambda event: self.swipe_left())
            self.root.bind("<Right>", lambda event: self.swipe_right())
            self.root.bind("<Up>", lambda event: self.undo_last())
            frame.focus_set() 
        else:
            self.root.unbind("<Left>")
            self.root.unbind("<Right>")
            self.root.unbind("<Up>")

    # --- LOGIQUE TINDER ---

    def select_directory(self):
        if os.path.exists(SESSION_FILE):
            if messagebox.askyesno("Reprendre ?", "Une session précédente non terminée a été trouvée.\nVoulez-vous la reprendre ?"):
                self.load_session()
                return

        path = filedialog.askdirectory(title="Sélectionne ton dossier de musiques")
        if not path: return
        self.folder_path = path
            
        valid_extensions = ('.mp3', '.wav', '.ogg')
        self.music_files = []
        for root_dir, dirs, files in os.walk(self.folder_path):
            for file in files:
                if file.lower().endswith(valid_extensions):
                    self.music_files.append(os.path.join(root_dir, file))
                    
        if not self.music_files:
            messagebox.showwarning("Oops", "Aucune musique trouvée dans ce dossier.")
            return
            
        random.shuffle(self.music_files)
        self.current_index = 0
        self.keep_list = []
        self.delete_list = []
        
        self.start_tinder()

    def start_tinder(self):
        self.show_frame("TinderScreen")
        self.play_next()
        self.save_session()

    def play_next(self):
        if self.current_index >= len(self.music_files):
            self.show_results()
            return
            
        current_file = self.music_files[self.current_index]
        filename = os.path.basename(current_file)
        
        self.frames["TinderScreen"].update_track_info(filename, self.current_index + 1, len(self.music_files))
        
        try:
            audio = File(current_file)
            if audio and audio.info:
                self.current_song_total_time = audio.info.length
                self.current_song_start_offset = self.current_song_total_time / 2
            else:
                self.current_song_total_time = 60.0 
                self.current_song_start_offset = 30.0
                
            pygame.mixer.music.load(current_file)
            pygame.mixer.music.play(start=self.current_song_start_offset)
            
            self.is_updating_progress = True
            self.update_progress_bar()
            
        except Exception as e:
            print(f"Erreur de lecture : {e}")
            self.current_index += 1
            self.play_next()

    def stop_current_song(self):
        self.is_updating_progress = False
        pygame.mixer.music.stop()
        pygame.mixer.music.unload() if hasattr(pygame.mixer.music, 'unload') else None

    # --- ACTIONS ---

    def swipe_left(self):
        self.stop_current_song()
        self.delete_list.append(self.music_files[self.current_index])
        self.current_index += 1
        self.save_session()
        self.play_next()

    def swipe_right(self):
        self.stop_current_song()
        self.keep_list.append(self.music_files[self.current_index])
        self.current_index += 1
        self.save_session()
        self.play_next()

    def undo_last(self):
        if self.current_index > 0:
            self.stop_current_song()
            
            self.current_index -= 1
            prev_file = self.music_files[self.current_index]
            
            # Retirer du classement précédent
            if prev_file in self.keep_list:
                self.keep_list.remove(prev_file)
            if prev_file in self.delete_list:
                self.delete_list.remove(prev_file)
                
            self.save_session()
            self.play_next()

    def seek_music(self, percent_str):
        if self.current_song_total_time > 0:
            try:
                percent = float(percent_str)
                new_time = (percent / 100) * self.current_song_total_time
                self.current_song_start_offset = new_time
                
                pygame.mixer.music.stop()
                pygame.mixer.music.play(start=new_time)
            except Exception as e:
                print(f"Erreur lors du déplacement : {e}")

    # --- BARRE DE PROGRESSION ---

    def update_progress_bar(self):
        if not self.is_updating_progress or not pygame.mixer.music.get_busy():
            return

        current_pos_ms = pygame.mixer.music.get_pos()
        if current_pos_ms == -1: return

        current_time_sec = self.current_song_start_offset + (current_pos_ms / 1000)
        
        self.frames["TinderScreen"].update_progress_ui(
            current_time_sec, 
            self.current_song_total_time
        )
        
        self.root.after(200, self.update_progress_bar)

    # --- GESTION DES RESULTATS FINAUX ---

    def show_results(self):
        self.stop_current_song()
        self.show_frame("EndScreen")
        self.frames["EndScreen"].fill_lists(self.keep_list, self.delete_list)
        if os.path.exists(SESSION_FILE):
            os.remove(SESSION_FILE)

    def move_to_trash_folder(self):
        import shutil
        if not self.delete_list:
            messagebox.showinfo("Info", "Il n'y a aucune musique à déplacer.")
            return
        trash_dir = os.path.join(self.folder_path, "_Corbeille_MusicTinder")
        os.makedirs(trash_dir, exist_ok=True)
        deplaces = 0
        for file in list(self.delete_list):
            try:
                dst = os.path.join(trash_dir, os.path.basename(file))
                shutil.move(file, dst)
                deplaces += 1
            except Exception:
                pass
        messagebox.showinfo("Succès 📦", f"{deplaces} fichiers déplacés en toute sécurité dans :\n{trash_dir}")
        self.frames["EndScreen"].listbox_delete.delete(0, tk.END)
        self.delete_list.clear()

    def delete_permanently(self):
        if not self.delete_list:
            messagebox.showinfo("Info", "Il n'y a aucune musique à supprimer.")
            return
            
        confirm = messagebox.askyesno("Attention ⚠️", 
                                      f"Supprimer DÉFINITIVEMENT {len(self.delete_list)} fichiers de ton disque dur ?")
                                      
        if confirm:
            erreurs = 0
            for file in self.delete_list:
                try:
                    os.remove(file)
                except Exception:
                    erreurs += 1
            
            if erreurs == 0:
                messagebox.showinfo("Succès", "Toutes les musiques ont été supprimées !")
                self.frames["EndScreen"].listbox_delete.delete(0, tk.END)
                self.delete_list.clear()
            else:
                messagebox.showwarning("Erreur", f"{erreurs} fichiers n'ont pas pu être supprimés.")

    # --- SAUVEGARDE ET FERMETURE ---

    def save_session(self):
        if self.current_index >= len(self.music_files): return
        state = {
            'folder_path': self.folder_path,
            'music_files': self.music_files,
            'current_index': self.current_index,
            'keep_list': self.keep_list,
            'delete_list': self.delete_list
        }
        try:
            with open(SESSION_FILE, 'wb') as f: pickle.dump(state, f)
        except Exception: pass

    def load_session(self):
        try:
            with open(SESSION_FILE, 'rb') as f: state = pickle.load(f)
            self.folder_path = state['folder_path']
            self.music_files = state['music_files']
            self.current_index = state['current_index']
            self.keep_list = state['keep_list']
            self.delete_list = state['delete_list']
            self.start_tinder()
        except Exception:
            if os.path.exists(SESSION_FILE): os.remove(SESSION_FILE)
            self.show_frame("HomeScreen")

    def on_closing(self):
        self.stop_current_song()
        pygame.quit()
        self.root.destroy()

# --- CLASSES D'ECRANS (FRAMES) ---

class HomeScreen(tk.Frame):
    def __init__(self, parent, controller):
        tk.Frame.__init__(self, parent, bg="#2c3e50")
        
        tk.Label(self, text="🎧 Welcome to 🎧\nMusic Tinder v3", 
                 font=("Helvetica", 22, "bold"), bg="#2c3e50", fg="white").pack(pady=60)
        
        tk.Button(self, text="📁 Choisir un dossier musical", font=("Helvetica", 14), 
                  bg="#3498db", fg="white", bd=0, padx=20, pady=10,
                  command=controller.select_directory).pack(pady=20)
        
        tk.Label(self, text="Raccourcis : ← (Jeter) | → (Garder) | ↑ (Annuler)", 
                 font=("Helvetica", 11), bg="#2c3e50", fg="#bdc3c7").pack(side="bottom", pady=20)

class TinderScreen(tk.Frame):
    def __init__(self, parent, controller):
        tk.Frame.__init__(self, parent, bg="#2c3e50")
        self.controller = controller
        self.is_dragging = False # Empêche le conflit avec le timer
        
        self.lbl_song_title = tk.Label(self, text="Titre de la musique", 
                                       font=("Helvetica", 13, "bold"), bg="#2c3e50", fg="white", wraplength=600)
        self.lbl_song_title.pack(pady=(40, 10))
        
        self.lbl_progress_num = tk.Label(self, text="0/0", 
                                     font=("Helvetica", 10), bg="#2c3e50", fg="#bdc3c7")
        self.lbl_progress_num.pack()
        
        # Zone Barre de Progression Interactive (Scale)
        progress_frame = tk.Frame(self, bg="#2c3e50")
        progress_frame.pack(fill="x", padx=50, pady=20)
        
        self.time_slider = ttk.Scale(progress_frame, from_=0, to=100, orient="horizontal")
        self.time_slider.pack(fill="x")
        self.time_slider.bind("<ButtonPress-1>", self.on_slider_press)
        self.time_slider.bind("<ButtonRelease-1>", self.on_slider_release)
        
        self.lbl_time_status = tk.Label(progress_frame, text="00:00 / 00:00", 
                                        font=("Consolas", 10), bg="#2c3e50", fg="white")
        self.lbl_time_status.pack(pady=5)

        # Zone des boutons (Swipe & Undo)
        btn_frame = tk.Frame(self, bg="#2c3e50")
        btn_frame.pack(pady=30)
        
        tk.Button(btn_frame, text="❌ Jeter (←)", font=("Helvetica", 12, "bold"), bg="#e74c3c", fg="white", 
                  width=12, bd=0, padx=10, pady=10, command=controller.swipe_left).pack(side="left", padx=15)
                  
        tk.Button(btn_frame, text="↩️ Retour (↑)", font=("Helvetica", 11, "bold"), bg="#95a5a6", fg="white", 
                  width=12, bd=0, padx=10, pady=10, command=controller.undo_last).pack(side="left", padx=15)
                  
        tk.Button(btn_frame, text="💚 Garder (→)", font=("Helvetica", 12, "bold"), bg="#2ecc71", fg="white", 
                  width=12, bd=0, padx=10, pady=10, command=controller.swipe_right).pack(side="left", padx=15)

    def on_slider_press(self, event):
        self.is_dragging = True # On met en pause la mise à jour visuelle pendant le glissement

    def on_slider_release(self, event):
        self.is_dragging = False
        self.controller.seek_music(self.time_slider.get())

    def update_track_info(self, title, current, total):
        self.lbl_song_title.config(text=f"🎵 {title}")
        self.lbl_progress_num.config(text=f"Track: {current} / {total}")
        self.time_slider.set(0)

    def update_progress_ui(self, current_sec, total_sec):
        current_fmt = self.format_time(current_sec)
        total_fmt = self.format_time(total_sec)
        self.lbl_time_status.config(text=f"{current_fmt} / {total_fmt}")
        
        # Mettre à jour le slider seulement si l'utilisateur ne clique pas dessus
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
        
        tk.Label(self, text="🎉 Session terminée !", font=("Helvetica", 18, "bold"), bg="#2c3e50", fg="white").pack(pady=10)
        
        lists_frame = tk.Frame(self, bg="#2c3e50")
        lists_frame.pack(fill="both", expand=True, padx=20, pady=10)
        
        col_keep = tk.Frame(lists_frame, bg="#2c3e50")
        col_keep.pack(side="left", fill="both", expand=True, padx=10)
        tk.Label(col_keep, text="💚 Gardées", font=("Helvetica", 12), bg="#2c3e50", fg="#2ecc71").pack()
        self.listbox_keep = tk.Listbox(col_keep, bg="#34495e", fg="white", bd=0, selectbackground="#16a085")
        self.listbox_keep.pack(fill="both", expand=True, pady=5)
        
        col_del = tk.Frame(lists_frame, bg="#2c3e50")
        col_del.pack(side="right", fill="both", expand=True, padx=10)
        tk.Label(col_del, text="❌ À supprimer", font=("Helvetica", 12), bg="#2c3e50", fg="#e74c3c").pack()
        self.listbox_delete = tk.Listbox(col_del, bg="#34495e", fg="white", bd=0, selectbackground="#c0392b")
        self.listbox_delete.pack(fill="both", expand=True, pady=5)
        
        btn_frame = tk.Frame(col_del, bg="#2c3e50")
        btn_frame.pack(pady=10)
        tk.Button(btn_frame, text="📦 Déplacer vers corbeille", font=("Helvetica", 9, "bold"), bg="#e67e22", fg="white", bd=0, padx=6, pady=6, command=controller.move_to_trash_folder).pack(side="left", padx=4)
        tk.Button(btn_frame, text="🗑️ Supprimer définitivement", font=("Helvetica", 9, "bold"), bg="#c0392b", fg="white", bd=0, padx=6, pady=6, command=controller.delete_permanently).pack(side="left", padx=4)

    def fill_lists(self, keep_list, delete_list):
        self.listbox_keep.delete(0, tk.END)
        self.listbox_delete.delete(0, tk.END)
        for file in keep_list: self.listbox_keep.insert(tk.END, os.path.basename(file))
        for file in delete_list: self.listbox_delete.insert(tk.END, os.path.basename(file))

if __name__ == "__main__":
    root = tk.Tk()
    app = MusicTinderApp(root)
    root.mainloop()