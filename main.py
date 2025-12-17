import customtkinter as ctk
import threading
import yt_dlp
import os
import queue
import pygame
import hashlib
import subprocess
import time

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# Theme colors inspired by Apple Music
COLORS = {
    "bg_dark": "#0D0D0D",
    "bg_card": "#1A1A1A",
    "bg_hover": "#252525",
    "accent": "#FA2D48",
    "accent_hover": "#FF4D63",
    "text_primary": "#FFFFFF",
    "text_secondary": "#8E8E93",
    "text_tertiary": "#636366",
    "border": "#2C2C2E",
    "progress_bg": "#3A3A3C",
}

class QueueLogger:
    def __init__(self, queue):
        self.queue = queue

    def debug(self, msg):
        if not msg.startswith('[download]'):
            self.queue.put({'status': 'log', 'message': msg})

    def warning(self, msg):
        self.queue.put({'status': 'log', 'message': f"⚠️ {msg}"})

    def error(self, msg):
        self.queue.put({'status': 'log', 'message': f"❌ {msg}"})


def get_color_from_name(song_name):
    """Get a consistent color based on song name - FAST version"""
    hash_obj = hashlib.md5(song_name.encode())
    hash_hex = hash_obj.hexdigest()
    
    # Simple hex to color
    r = int(hash_hex[0:2], 16)
    g = int(hash_hex[2:4], 16)
    b = int(hash_hex[4:6], 16)
    
    # Make it darker/more saturated
    r = max(40, min(180, r))
    g = max(40, min(180, g))
    b = max(40, min(180, b))
    
    return f"#{r:02x}{g:02x}{b:02x}"


class MusicPlayer(ctk.CTkFrame):
    """Optimized music player with virtual scrolling and widget pooling"""
    
    VISIBLE_ITEMS = 20  # Number of visible items in viewport
    ITEM_HEIGHT = 50    # Height of each song item
    
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=COLORS["bg_dark"], corner_radius=0)
        self.app = app
        self.current_song = None
        self.current_song_index = -1
        self.is_playing = False
        self.volume = 0.7
        self.song_length = 0          # Duration in seconds
        self.is_seeking = False       # Prevent updates while seeking
        self.seek_start_pos = 0       # Track position offset after seek
        
        # Loop mode: 0=off, 1=single, 2=all
        self.loop_mode = 0
        
        # Song lists
        self.all_songs = []           # Complete song list
        self.filtered_songs = []      # Filtered by search
        self.song_widgets = []        # All song widgets
        self.last_song_list = []      # For change detection
        self.search_query = ""        # Current search
        
        self.setup_ui()
        self.start_progress_update()
        
    def setup_ui(self):
        # Main container
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.pack(fill="both", expand=True, padx=15, pady=15)
        
        # ========== NOW PLAYING (Compact) ==========
        self.now_playing_frame = ctk.CTkFrame(self.main_container, fg_color=COLORS["bg_card"], corner_radius=15)
        self.now_playing_frame.pack(fill="x", pady=(0, 15))
        
        now_playing_inner = ctk.CTkFrame(self.now_playing_frame, fg_color="transparent")
        now_playing_inner.pack(fill="x", padx=20, pady=15)
        
        # Left: Album art placeholder
        self.album_frame = ctk.CTkFrame(now_playing_inner, fg_color=COLORS["bg_hover"], 
                                        corner_radius=10, width=80, height=80)
        self.album_frame.pack(side="left")
        self.album_frame.pack_propagate(False)
        
        self.album_icon = ctk.CTkLabel(self.album_frame, text="♫", 
                                       font=ctk.CTkFont(size=32),
                                       text_color=COLORS["text_tertiary"])
        self.album_icon.pack(expand=True)
        
        # Center: Song info
        info_frame = ctk.CTkFrame(now_playing_inner, fg_color="transparent")
        info_frame.pack(side="left", fill="x", expand=True, padx=15)
        
        self.song_title_label = ctk.CTkLabel(
            info_frame, 
            text="Selecciona una canción",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=COLORS["text_primary"],
            anchor="w"
        )
        self.song_title_label.pack(anchor="w")
        
        self.artist_label = ctk.CTkLabel(
            info_frame,
            text="Music Downloader",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["accent"],
            anchor="w"
        )
        self.artist_label.pack(anchor="w", pady=(2, 0))
        
        # Seekable progress slider
        self.progress_slider = ctk.CTkSlider(
            info_frame, from_=0, to=100, height=8,
            progress_color=COLORS["accent"],
            button_color=COLORS["accent"],
            button_hover_color=COLORS["accent_hover"],
            fg_color=COLORS["progress_bg"],
            command=self.on_seek
        )
        self.progress_slider.pack(fill="x", pady=(8, 0))
        self.progress_slider.set(0)
        self.progress_slider.bind("<ButtonPress-1>", lambda e: setattr(self, 'is_seeking', True))
        self.progress_slider.bind("<ButtonRelease-1>", self.on_seek_release)
        
        # Time labels
        time_frame = ctk.CTkFrame(info_frame, fg_color="transparent")
        time_frame.pack(fill="x")
        
        self.time_current_label = ctk.CTkLabel(
            time_frame, text="0:00",
            font=ctk.CTkFont(size=10),
            text_color=COLORS["text_tertiary"]
        )
        self.time_current_label.pack(side="left")
        
        self.time_total_label = ctk.CTkLabel(
            time_frame, text="0:00",
            font=ctk.CTkFont(size=10),
            text_color=COLORS["text_tertiary"]
        )
        self.time_total_label.pack(side="right")
        
        # ========== CONTROLS ==========
        controls_frame = ctk.CTkFrame(self.main_container, fg_color=COLORS["bg_card"], corner_radius=15)
        controls_frame.pack(fill="x", pady=(0, 15))
        
        controls_inner = ctk.CTkFrame(controls_frame, fg_color="transparent")
        controls_inner.pack(pady=12)
        
        self.prev_btn = ctk.CTkButton(
            controls_inner, text="⏮", width=45, height=45,
            fg_color="transparent", hover_color=COLORS["bg_hover"],
            font=ctk.CTkFont(size=20), corner_radius=23,
            command=self.prev_song
        )
        self.prev_btn.pack(side="left", padx=5)
        
        self.play_btn = ctk.CTkButton(
            controls_inner, text="▶", width=60, height=60,
            fg_color=COLORS["accent"], hover_color=COLORS["accent_hover"],
            font=ctk.CTkFont(size=24), corner_radius=30,
            command=self.play_pause
        )
        self.play_btn.pack(side="left", padx=10)
        
        self.next_btn = ctk.CTkButton(
            controls_inner, text="⏭", width=45, height=45,
            fg_color="transparent", hover_color=COLORS["bg_hover"],
            font=ctk.CTkFont(size=20), corner_radius=23,
            command=self.next_song
        )
        self.next_btn.pack(side="left", padx=5)
        
        self.stop_btn = ctk.CTkButton(
            controls_inner, text="⏹", width=45, height=45,
            fg_color="transparent", hover_color=COLORS["bg_hover"],
            font=ctk.CTkFont(size=20), corner_radius=23,
            command=self.stop_song
        )
        self.stop_btn.pack(side="left", padx=5)
        
        # Loop button
        self.loop_btn = ctk.CTkButton(
            controls_inner, text="🔁", width=45, height=45,
            fg_color="transparent", hover_color=COLORS["bg_hover"],
            font=ctk.CTkFont(size=16), corner_radius=23,
            text_color=COLORS["text_tertiary"],
            command=self.toggle_loop
        )
        self.loop_btn.pack(side="left", padx=5)
        
        # Volume
        volume_frame = ctk.CTkFrame(controls_frame, fg_color="transparent")
        volume_frame.pack(fill="x", padx=40, pady=(0, 12))
        
        ctk.CTkLabel(volume_frame, text="🔈", font=ctk.CTkFont(size=12),
                    text_color=COLORS["text_tertiary"]).pack(side="left")
        
        self.volume_slider = ctk.CTkSlider(
            volume_frame, from_=0, to=100, height=4,
            progress_color=COLORS["text_tertiary"],
            button_color=COLORS["text_secondary"],
            fg_color=COLORS["progress_bg"],
            command=self.on_volume_change
        )
        self.volume_slider.pack(side="left", fill="x", expand=True, padx=10)
        self.volume_slider.set(70)
        
        ctk.CTkLabel(volume_frame, text="🔊", font=ctk.CTkFont(size=12),
                    text_color=COLORS["text_tertiary"]).pack(side="left")
        
        # ========== SONGS LIST HEADER ==========
        header_frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 8))
        
        ctk.CTkLabel(
            header_frame, text="Tu Biblioteca",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=COLORS["text_primary"]
        ).pack(side="left")
        
        self.song_count_label = ctk.CTkLabel(
            header_frame, text="0 canciones",
            font=ctk.CTkFont(size=12),
            text_color=COLORS["text_tertiary"]
        )
        self.song_count_label.pack(side="right")
        
        self.refresh_btn = ctk.CTkButton(
            header_frame, text="↻", width=30, height=30,
            fg_color="transparent", hover_color=COLORS["bg_hover"],
            font=ctk.CTkFont(size=16),
            command=lambda: self.update_songs_list(force=True)
        )
        self.refresh_btn.pack(side="right", padx=10)
        
        # ========== SEARCH ==========
        search_frame = ctk.CTkFrame(self.main_container, fg_color=COLORS["bg_card"], corner_radius=10)
        search_frame.pack(fill="x", pady=(0, 8))
        
        self.search_entry = ctk.CTkEntry(
            search_frame,
            placeholder_text="🔍 Buscar canciones...",
            font=ctk.CTkFont(size=13),
            fg_color="transparent",
            border_width=0,
            height=40
        )
        self.search_entry.pack(fill="x", padx=15, pady=5)
        self.search_entry.bind("<KeyRelease>", self.on_search)
        
        # ========== SCROLLABLE SONGS LIST ==========
        self.songs_list_frame = ctk.CTkScrollableFrame(
            self.main_container,
            fg_color=COLORS["bg_card"],
            corner_radius=15
        )
        self.songs_list_frame.pack(fill="both", expand=True)
    
    def on_search(self, event=None):
        """Filter songs based on search query"""
        query = self.search_entry.get().lower().strip()
        if query == self.search_query:
            return
        self.search_query = query
        
        if query:
            self.filtered_songs = [s for s in self.all_songs if query in s.lower()]
        else:
            self.filtered_songs = self.all_songs.copy()
        
        self._rebuild_song_widgets()
    
    def _rebuild_song_widgets(self):
        """Rebuild all song widgets (called on filter change)"""
        # Clear existing widgets
        for widget in self.song_widgets:
            widget.destroy()
        self.song_widgets = []
        
        if not self.filtered_songs:
            if not hasattr(self, 'empty_label'):
                self.empty_label = ctk.CTkLabel(
                    self.songs_list_frame,
                    text="\ud83c\udfb5\n\nNo se encontraron canciones",
                    font=ctk.CTkFont(size=14),
                    text_color=COLORS["text_tertiary"],
                    justify="center"
                )
            self.empty_label.pack(pady=40)
        else:
            if hasattr(self, 'empty_label'):
                self.empty_label.pack_forget()
            
            for i, song in enumerate(self.filtered_songs):
                widget = self._create_song_widget_simple(i, song)
                self.song_widgets.append(widget)
    
    def _create_song_widget_simple(self, index, song_name):
        """Create a simple song widget"""
        display_name = os.path.splitext(song_name)[0]
        # Get real index in all_songs
        real_index = self.all_songs.index(song_name) if song_name in self.all_songs else index
        is_current = self.current_song == song_name
        
        item = ctk.CTkFrame(
            self.songs_list_frame,
            fg_color=COLORS["bg_hover"] if is_current else "transparent",
            corner_radius=8,
            height=50
        )
        item.pack(fill="x", padx=8, pady=2)
        item.pack_propagate(False)
        
        num_color = COLORS["accent"] if is_current else COLORS["text_tertiary"]
        num = ctk.CTkLabel(item, text=f"{index + 1:02d}", 
                          font=ctk.CTkFont(size=12),
                          text_color=num_color, width=35)
        num.pack(side="left", padx=(10, 5))
        
        color = get_color_from_name(song_name)
        indicator = ctk.CTkFrame(item, fg_color=color, corner_radius=4, width=6, height=30)
        indicator.pack(side="left", padx=(0, 10))
        
        title_color = COLORS["accent"] if is_current else COLORS["text_primary"]
        title = ctk.CTkLabel(
            item,
            text=display_name[:45] + "..." if len(display_name) > 45 else display_name,
            font=ctk.CTkFont(size=13, weight="bold" if is_current else "normal"),
            text_color=title_color,
            anchor="w"
        )
        title.pack(side="left", fill="x", expand=True)
        
        if is_current and self.is_playing:
            playing = ctk.CTkLabel(item, text="\u266b", font=ctk.CTkFont(size=14),
                                  text_color=COLORS["accent"])
            playing.pack(side="right", padx=10)
        
        # Click bindings
        for widget in [item, num, title]:
            widget.bind("<Button-1>", lambda e, idx=real_index: self.select_and_play(idx))
        
        return item
    
    def update_songs_list(self, force=False):
        """Update songs list"""
        if not os.path.exists(self.app.download_dir):
            os.makedirs(self.app.download_dir)
        
        # Get current songs - Optimized with scandir
        try:
            with os.scandir(self.app.download_dir) as entries:
                current_songs = sorted([
                    entry.name for entry in entries 
                    if entry.is_file() and entry.name.endswith(('.mp3', '.m4a', '.wav', '.flac', '.opus', '.webm'))
                ])
        except OSError:
            current_songs = []
        
        if not force and current_songs == self.last_song_list:
            return
        
        self.last_song_list = current_songs
        self.all_songs = current_songs
        self.filtered_songs = current_songs.copy()
        self.app.song_list = current_songs
        
        count = len(current_songs)
        self.song_count_label.configure(text=f"{count} {'canción' if count == 1 else 'canciones'}")
        
        # Apply current search filter
        if self.search_query:
            self.filtered_songs = [s for s in self.all_songs if self.search_query in s.lower()]
        
        self._rebuild_song_widgets()
    
    def _update_current_highlight(self):
        """Refresh song widgets to update highlight"""
        self._rebuild_song_widgets()
    
    def select_and_play(self, index):
        """Select and play song"""
        self.app.selected_song_index = index
        self.play_song(self.all_songs[index], index)
    
    def play_song(self, song_name, index=None):
        """Play the specified song"""
        try:
            song_path = os.path.join(self.app.download_dir, song_name)
            
            # Get song duration before playing
            self.song_length = self.get_song_duration(song_path)
            
            pygame.mixer.music.load(song_path)
            pygame.mixer.music.play()
            pygame.mixer.music.set_volume(self.volume)
            
            self.current_song = song_name
            self.current_song_index = index if index is not None else self.all_songs.index(song_name)
            self.is_playing = True
            self.play_btn.configure(text="⏸")
            
            # Update UI
            display_name = os.path.splitext(song_name)[0]
            self.song_title_label.configure(
                text=display_name[:35] + "..." if len(display_name) > 35 else display_name
            )
            
            # Update album art color
            color = get_color_from_name(song_name)
            self.album_frame.configure(fg_color=color)
            self.album_icon.configure(text_color="#FFFFFF")
            
            # Reset progress
            self.progress_slider.set(0)
            self.time_current_label.configure(text="0:00")
            self.time_total_label.configure(text=self.format_time(self.song_length))
            
            # FAST: Just update highlight, don't rebuild
            self._update_current_highlight()
            
        except Exception as e:
            print(f"Error: {e}")
    
    def play_pause(self):
        """Toggle play/pause"""
        if self.current_song is None:
            if self.all_songs:
                self.app.selected_song_index = 0
                self.play_song(self.all_songs[0], 0)
            return
        
        if self.is_playing:
            pygame.mixer.music.pause()
            self.is_playing = False
            self.play_btn.configure(text="▶")
        else:
            pygame.mixer.music.unpause()
            self.is_playing = True
            self.play_btn.configure(text="⏸")
        
        self._update_current_highlight()
    
    def stop_song(self):
        """Stop playback"""
        prev_index = self.current_song_index
        pygame.mixer.music.stop()
        self.current_song = None
        self.current_song_index = -1
        self.is_playing = False
        self.song_length = 0
        self.play_btn.configure(text="▶")
        self.song_title_label.configure(text="Selecciona una canción")
        self.album_frame.configure(fg_color=COLORS["bg_hover"])
        self.album_icon.configure(text_color=COLORS["text_tertiary"])
        self.progress_slider.set(0)
        self.time_current_label.configure(text="0:00")
        self.time_total_label.configure(text="0:00")
        
        # FAST: Just update highlight
        self._update_current_highlight()
    
    def next_song(self):
        """Next song"""
        if self.all_songs:
            new_index = (self.current_song_index + 1) % len(self.all_songs)
            self.app.selected_song_index = new_index
            self.play_song(self.all_songs[new_index], new_index)
    
    def prev_song(self):
        """Previous song"""
        if self.all_songs:
            new_index = (self.current_song_index - 1) % len(self.all_songs)
            self.app.selected_song_index = new_index
            self.play_song(self.all_songs[new_index], new_index)
    
    def on_volume_change(self, value):
        """Volume change - Controls System Volume too"""
        self.volume = value / 100
        pygame.mixer.music.set_volume(self.volume)
        
        # Try to control system volume (Linux/PulseAudio)
        try:
            # Run in thread to not block UI
            threading.Thread(target=lambda: subprocess.run(
                ["amixer", "-D", "pulse", "sset", "Master", f"{int(value)}%"], 
                stdout=subprocess.DEVNULL, 
                stderr=subprocess.DEVNULL
            ), daemon=True).start()
        except:
            pass
    
    def on_seek(self, value):
        """Called while dragging the progress slider"""
        if self.song_length > 0:
            seek_time = (value / 100) * self.song_length
            self.time_current_label.configure(text=self.format_time(seek_time))
    
    def on_seek_release(self, event):
        """Called when releasing the progress slider - use set_pos for proper seeking"""
        self.is_seeking = False
        if self.current_song and self.song_length > 0:
            value = self.progress_slider.get()
            seek_pos = (value / 100) * self.song_length
            try:
                # Use set_pos instead of reloading - works better for mp3
                pygame.mixer.music.set_pos(seek_pos)
                self.seek_start_pos = seek_pos
            except:
                # Fallback: reload and play from position
                song_path = os.path.join(self.app.download_dir, self.current_song)
                pygame.mixer.music.load(song_path)
                pygame.mixer.music.play()
                pygame.mixer.music.set_volume(self.volume)
                try:
                    pygame.mixer.music.set_pos(seek_pos)
                except:
                    pass
                self.seek_start_pos = seek_pos
                if not self.is_playing:
                    pygame.mixer.music.pause()
    
    def toggle_loop(self):
        """Toggle loop mode: off -> single -> all -> off"""
        self.loop_mode = (self.loop_mode + 1) % 3
        if self.loop_mode == 0:
            self.loop_btn.configure(text="🔁", text_color=COLORS["text_tertiary"])
        elif self.loop_mode == 1:
            self.loop_btn.configure(text="🔂", text_color=COLORS["accent"])  # Single
        else:
            self.loop_btn.configure(text="🔁", text_color=COLORS["accent"])  # All
    
    def format_time(self, seconds):
        """Format seconds to M:SS"""
        if seconds < 0:
            seconds = 0
        mins = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{mins}:{secs:02d}"
    
    def get_song_duration(self, song_path):
        """Get song duration in seconds"""
        try:
            # Try using pygame's sound for duration (works for some formats)
            sound = pygame.mixer.Sound(song_path)
            return sound.get_length()
        except:
            return 180  # Default to 3 minutes if can't get duration
    
    def start_progress_update(self):
        """Update progress slider and time labels"""
        if self.is_playing and pygame.mixer.music.get_busy():
            if not self.is_seeking:
                # Calculate real current time: elapsed time since play started + start offset
                elapsed = pygame.mixer.music.get_pos() / 1000
                current_time = elapsed + self.seek_start_pos
                
                if self.song_length > 0:
                    # Protect against overshooting
                    if current_time > self.song_length:
                        current_time = self.song_length
                        
                    progress = (current_time / self.song_length) * 100
                    self.progress_slider.set(min(progress, 100))
                    self.time_current_label.configure(text=self.format_time(current_time))
        
        # Handle song end
        if self.is_playing and not pygame.mixer.music.get_busy():
            if self.loop_mode == 1:  # Loop single
                self.play_song(self.current_song, self.current_song_index)
            elif self.loop_mode == 2:  # Loop all
                self.next_song()
            elif self.loop_mode == 0:  # No loop
                if self.current_song_index < len(self.all_songs) - 1:
                    self.next_song()
                else:
                    self.stop_song()  # Stop at end of list
        
        self.after(200, self.start_progress_update)


class DownloadTab(ctk.CTkFrame):
    """Download tab"""
    
    def __init__(self, parent, app):
        super().__init__(parent, fg_color=COLORS["bg_dark"], corner_radius=0)
        self.app = app
        self.setup_ui()
    
    def setup_ui(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=25, pady=25)
        
        # Header
        ctk.CTkLabel(
            main, text="⬇️ Descargar Música",
            font=ctk.CTkFont(size=28, weight="bold"),
            text_color=COLORS["text_primary"]
        ).pack(anchor="w", pady=(0, 5))
        
        ctk.CTkLabel(
            main, text="Descarga canciones de YouTube",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_secondary"]
        ).pack(anchor="w", pady=(0, 20))
        
        # URL Card
        card = ctk.CTkFrame(main, fg_color=COLORS["bg_card"], corner_radius=15)
        card.pack(fill="x", pady=(0, 15))
        
        card_inner = ctk.CTkFrame(card, fg_color="transparent")
        card_inner.pack(fill="x", padx=20, pady=20)
        
        # URL Entry
        entry_frame = ctk.CTkFrame(card_inner, fg_color=COLORS["bg_hover"], corner_radius=10)
        entry_frame.pack(fill="x", pady=(0, 12))
        
        self.url_entry = ctk.CTkEntry(
            entry_frame,
            placeholder_text="🔗 Pega el enlace de YouTube aquí...",
            font=ctk.CTkFont(size=14),
            fg_color="transparent",
            border_width=0,
            height=45
        )
        self.url_entry.pack(fill="x", padx=15)
        
        # Download button
        self.download_btn = ctk.CTkButton(
            card_inner,
            text="⬇️  Descargar",
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            corner_radius=10,
            height=45,
            command=self.start_download
        )
        self.download_btn.pack(fill="x")
        
        # Progress
        progress_card = ctk.CTkFrame(main, fg_color=COLORS["bg_card"], corner_radius=15)
        progress_card.pack(fill="x", pady=(0, 15))
        
        progress_inner = ctk.CTkFrame(progress_card, fg_color="transparent")
        progress_inner.pack(fill="x", padx=20, pady=15)
        
        self.status_label = ctk.CTkLabel(
            progress_inner, text="Listo",
            font=ctk.CTkFont(size=13),
            text_color=COLORS["text_secondary"]
        )
        self.status_label.pack(anchor="w", pady=(0, 8))
        
        self.progress_bar = ctk.CTkProgressBar(
            progress_inner, height=6,
            progress_color=COLORS["accent"],
            fg_color=COLORS["progress_bg"]
        )
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0)
        
        # Log
        ctk.CTkLabel(
            main, text="Registro",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS["text_primary"]
        ).pack(anchor="w", pady=(0, 8))
        
        self.log_textbox = ctk.CTkTextbox(
            main, fg_color=COLORS["bg_card"],
            text_color=COLORS["text_secondary"],
            corner_radius=10,
            font=ctk.CTkFont(size=11),
            state="disabled"
        )
        self.log_textbox.pack(fill="both", expand=True)
    
    def start_download(self):
        """Start download"""
        self.download_btn.configure(state="disabled", text="⏳ Descargando...")
        self.progress_bar.set(0)
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("1.0", "end")
        self.log_textbox.configure(state="disabled")
        
        self.app.download_queue = queue.Queue()
        thread = threading.Thread(target=self.download_music, daemon=True)
        thread.start()
        
        if not self.app.processing_queue:
            self.app.processing_queue = True
            self.process_queue()
    
    def download_music(self):
        """Download from YouTube"""
        url = self.url_entry.get()
        if not url:
            self.app.download_queue.put({"status": "finished", "message": "⚠️ Ingresa una URL", "error": True})
            return
        
        self.app.download_queue.put({"status": "downloading", "message": "🚀 Iniciando..."})
        
        ydl_opts = {
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'outtmpl': os.path.join(self.app.download_dir, '%(title)s.%(ext)s'),
            'progress_hooks': [lambda d: self.app.download_queue.put(d)],
            'logger': QueueLogger(self.app.download_queue),
            'ignoreerrors': True,
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            self.app.download_queue.put({"status": "finished", "message": "✅ Completado"})
        except Exception as e:
            self.app.download_queue.put({"status": "finished", "message": f"❌ Error: {e}", "error": True})
    
    def process_queue(self):
        """Process download queue"""
        try:
            while True:
                msg = self.app.download_queue.get_nowait()
                if msg["status"] == 'downloading':
                    total = msg.get('total_bytes') or msg.get('total_bytes_estimate')
                    if total:
                        progress = msg.get('downloaded_bytes', 0) / total
                        self.progress_bar.set(progress)
                    if "message" in msg:
                        self.status_label.configure(text=msg["message"])
                elif msg["status"] == 'log':
                    self.log_textbox.configure(state="normal")
                    self.log_textbox.insert("end", msg['message'] + '\n')
                    self.log_textbox.see("end")
                    self.log_textbox.configure(state="disabled")
                elif msg["status"] == 'finished':
                    self.finish_download(msg["message"], msg.get("error", False))
                    self.app.processing_queue = False
                    return
        except queue.Empty:
            pass
        
        if self.app.processing_queue:
            self.after(100, self.process_queue)
    
    def finish_download(self, message, is_error):
        """Finish download"""
        self.status_label.configure(text=message)
        self.download_btn.configure(state="normal", text="⬇️  Descargar")
        if not is_error:
            self.progress_bar.set(1)
            if hasattr(self.app, 'music_player'):
                self.app.music_player.update_songs_list(force=True)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        pygame.mixer.init()
        
        self.title("Music Downloader")
        self.geometry("700x800")
        self.configure(fg_color=COLORS["bg_dark"])
        
        self.download_dir = 'descargas'
        self.song_list = []
        self.selected_song_index = -1
        self.download_queue = queue.Queue()
        self.processing_queue = False
        
        # Tabs
        self.tab_view = ctk.CTkTabview(
            self,
            fg_color=COLORS["bg_dark"],
            segmented_button_fg_color=COLORS["bg_card"],
            segmented_button_selected_color=COLORS["accent"],
            segmented_button_unselected_color=COLORS["bg_card"],
            corner_radius=12
        )
        self.tab_view.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Add tabs
        download_frame = self.tab_view.add("⬇️ Descargar")
        songs_frame = self.tab_view.add("🎵 Canciones")
        
        # Setup tabs
        self.download_tab = DownloadTab(download_frame, self)
        self.download_tab.pack(fill="both", expand=True)
        
        self.music_player = MusicPlayer(songs_frame, self)
        self.music_player.pack(fill="both", expand=True)
        
        self.tab_view.configure(command=self.on_tab_change)
        
        # Initial load in background
        self.after(100, lambda: self.music_player.update_songs_list())
        
        self.protocol("WM_DELETE_WINDOW", self.on_closing)
    
    def on_tab_change(self):
        """Tab change"""
        if self.tab_view.get() == "🎵 Canciones":
            self.music_player.update_songs_list()
    
    def on_closing(self):
        """Handle window closing"""
        pygame.mixer.music.stop()
        self.destroy()


if __name__ == "__main__":
    app = App()
    app.mainloop()
