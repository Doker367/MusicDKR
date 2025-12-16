import customtkinter as ctk
import threading
import yt_dlp
import os

class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        # ---- Window Setup ----
        self.title("Music Downloader")
        self.geometry("700x450")

        # ---- Tabview ----
        self.tab_view = ctk.CTkTabview(self)
        self.tab_view.pack(padx=20, pady=10, fill="both", expand=True)

        self.download_tab = self.tab_view.add("Descargar")
        self.songs_tab = self.tab_view.add("Canciones")

        # ---- Download Tab ----
        self.setup_download_tab()

        # ---- Songs Tab ----
        self.setup_songs_tab()

    def setup_download_tab(self):
        self.download_frame = ctk.CTkFrame(self.download_tab, corner_radius=0, fg_color="transparent")
        self.download_frame.pack(pady=10, padx=10, fill="both", expand=True)

        self.label = ctk.CTkLabel(self.download_frame, text="Inserte la URL de YouTube (o de la playlist)")
        self.label.pack(pady=10)

        self.url_entry = ctk.CTkEntry(self.download_frame, width=400, placeholder_text="https://www.youtube.com/...")
        self.url_entry.pack(pady=10, padx=20, fill="x", expand=True)

        self.download_button = ctk.CTkButton(self.download_frame, text="Descargar", command=self.start_download_thread)
        self.download_button.pack(pady=10)

        self.status_label = ctk.CTkLabel(self.download_frame, text="")
        self.status_label.pack(pady=5)

        self.progress_bar = ctk.CTkProgressBar(self.download_frame, width=400)
        self.progress_bar.set(0)
        self.progress_bar.pack(pady=10)
        
    def setup_songs_tab(self):
        self.songs_frame = ctk.CTkFrame(self.songs_tab, corner_radius=0, fg_color="transparent")
        self.songs_frame.pack(pady=10, padx=10, fill="both", expand=True)

        self.songs_list_frame = ctk.CTkScrollableFrame(self.songs_frame, height=200)
        self.songs_list_frame.pack(pady=10, padx=10, fill="both", expand=True)

        self.refresh_button = ctk.CTkButton(self.songs_frame, text="Actualizar", command=self.update_downloaded_songs_list)
        self.refresh_button.pack(pady=10)
        
        self.tab_view.configure(command=self.on_tab_change)
        
        self.update_downloaded_songs_list()

    def on_tab_change(self):
        if self.tab_view.get() == "Canciones":
            self.update_downloaded_songs_list()

    def start_download_thread(self):
        self.download_button.configure(state="disabled")
        self.progress_bar.set(0)
        download_thread = threading.Thread(target=self.download_music)
        download_thread.start()

    def download_music(self):
        url = self.url_entry.get()
        if not url:
            self.status_label.configure(text="Por favor, inserte una URL")
            self.download_button.configure(state="normal")
            return

        self.status_label.configure(text="Descargando...")

        ydl_opts = {
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'outtmpl': 'descargas/%(title)s.%(ext)s',
            'progress_hooks': [self.update_progress],
            'ignoreerrors': True,
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            self.finish_download("Descarga completada")
        except Exception as e:
            self.finish_download(f"Error: {e}")

    def update_progress(self, d):
        if d['status'] == 'downloading':
            total_bytes = d.get('total_bytes') or d.get('total_bytes_estimate')
            if total_bytes:
                downloaded_bytes = d.get('downloaded_bytes', 0)
                progress = downloaded_bytes / total_bytes
                self.progress_bar.set(progress)
                
            playlist_index = d.get('playlist_index')
            playlist_count = d.get('playlist_count')
            if playlist_index and playlist_count:
                self.status_label.configure(text=f"Descargando cancion {playlist_index}/{playlist_count}")


    def finish_download(self, message):
        self.status_label.configure(text=message)
        self.download_button.configure(state="normal")
        if "completada" in message:
            self.update_downloaded_songs_list()

    def update_downloaded_songs_list(self):
        for widget in self.songs_list_frame.winfo_children():
            widget.destroy()

        if not os.path.exists("descargas"):
            os.makedirs("descargas")

        songs = os.listdir("descargas")
        if not songs:
            label = ctk.CTkLabel(self.songs_list_frame, text="No hay canciones descargadas.")
            label.pack(pady=5)
        else:
            for song in songs:
                label = ctk.CTkLabel(self.songs_list_frame, text=song)
                label.pack(pady=5, anchor="w")

if __name__ == "__main__":
    app = App()
    app.mainloop()
