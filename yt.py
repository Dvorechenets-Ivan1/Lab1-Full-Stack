import requests
import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox
import webbrowser
import threading
from io import BytesIO
from urllib.parse import quote

# Optional imports
try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import webview
    WEBVIEW_AVAILABLE = True
except ImportError:
    WEBVIEW_AVAILABLE = False

# 🔑 Вставте ваш YouTube API ключ тут
API_KEY = "AIzaSyDrCrN41YFGyXft2Wcidx9-eXSMAX5xMw8"
SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
DB_NAME = "youtube_videos.db"

# --- База даних ---
def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS videos
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  title TEXT,
                  url TEXT,
                  channel TEXT,
                  thumbnail TEXT,
                  description TEXT,
                  published_at TEXT,
                  search_query TEXT,
                  saved_date DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    conn.commit()
    conn.close()

def save_to_db(title, url, channel, thumbnail, description, published_at, search_query):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''INSERT INTO videos 
                 (title, url, channel, thumbnail, description, published_at, search_query) 
                 VALUES (?, ?, ?, ?, ?, ?, ?)''',
              (title, url, channel, thumbnail, description, published_at, search_query))
    conn.commit()
    conn.close()

def get_all_from_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''SELECT title, url, channel, thumbnail, description, published_at, search_query, saved_date 
                 FROM videos ORDER BY saved_date DESC''')
    rows = c.fetchall()
    conn.close()
    return rows

def delete_from_db(video_url):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM videos WHERE url = ?", (video_url,))
    conn.commit()
    conn.close()

# --- YouTube API ---
def search_youtube(query, max_results=10, order="relevance"):
    """Пошук відео на YouTube з різними параметрами"""
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": max_results,
        "key": API_KEY,
        "order": order  # Параметр, який впливає на результат
    }
    
    try:
        resp = requests.get(SEARCH_URL, params=params, timeout=10)
        data = resp.json()
        
        if "error" in data:
            error_msg = data["error"].get("message", "Unknown API error")
            raise Exception(f"YouTube API Error: {error_msg}")
        
        if resp.status_code != 200:
            raise Exception(f"HTTP Error: {resp.status_code}")
        
        results = []
        for item in data.get("items", []):
            vid_id = item["id"].get("videoId")
            if not vid_id:
                continue
                
            snippet = item["snippet"]
            title = snippet.get("title", "No title")
            channel = snippet.get("channelTitle", "Unknown channel")
            description = snippet.get("description", "")[:200] + "..."  # Обрізаємо довгий опис
            
            # Отримуємо найкращий thumbnail
            thumbs = snippet.get("thumbnails", {})
            thumb_url = ""
            for quality in ["maxres", "high", "medium", "default"]:
                if quality in thumbs:
                    thumb_url = thumbs[quality].get("url", "")
                    break
            
            url = f"https://www.youtube.com/watch?v={vid_id}"
            published_at = snippet.get("publishedAt", "")
            
            results.append({
                "title": title,
                "url": url,
                "channel": channel,
                "thumbnail": thumb_url,
                "description": description,
                "published_at": published_at,
                "query": query
            })
        
        return results
        
    except requests.exceptions.RequestException as e:
        raise Exception(f"Network error: {str(e)}")
    except Exception as e:
        raise Exception(f"Search error: {str(e)}")

# --- GUI ---
class YouTubeApp:
    def __init__(self, root):
        self.root = root
        self.root.title("YouTube Search & Save")
        self.root.geometry("1000x700")
        
        # Змінні
        self.current_results = []
        self._current_photo = None
        self.selected_video = None
        
        self.setup_gui()
        
    def setup_gui(self):
        # Головний контейнер
        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Верхня панель пошуку
        search_frame = ttk.LabelFrame(main_frame, text="YouTube Search", padding="10")
        search_frame.pack(fill="x", pady=(0, 10))
        
        # Рядок пошуку
        search_row = ttk.Frame(search_frame)
        search_row.pack(fill="x")
        
        ttk.Label(search_row, text="Search:").pack(side="left", padx=(0, 5))
        self.search_entry = ttk.Entry(search_row, width=50)
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.insert(0, "Python programming")
        self.search_entry.bind("<Return>", lambda e: self.search_videos())
        
        ttk.Label(search_row, text="Order:").pack(side="left", padx=(20, 5))
        self.order_var = tk.StringVar(value="relevance")
        order_combo = ttk.Combobox(search_row, textvariable=self.order_var,
                                  values=["relevance", "date", "viewCount", "rating", "title"],
                                  state="readonly", width=12)
        order_combo.pack(side="left", padx=5)
        
        ttk.Label(search_row, text="Results:").pack(side="left", padx=(20, 5))
        self.max_results_var = tk.StringVar(value="10")
        results_combo = ttk.Combobox(search_row, textvariable=self.max_results_var,
                                    values=["5", "10", "15", "20"], state="readonly", width=5)
        results_combo.pack(side="left", padx=5)
        
        self.search_btn = ttk.Button(search_row, text="Search", command=self.search_videos)
        self.search_btn.pack(side="left", padx=10)
        
        # Прогрес бар
        self.progress = ttk.Progressbar(search_frame, mode='indeterminate')
        self.progress.pack(fill="x", pady=(10, 0))
        
        # Основний контент
        content_frame = ttk.Frame(main_frame)
        content_frame.pack(fill="both", expand=True)
        
        # Ліва панель - результати
        left_frame = ttk.Frame(content_frame)
        left_frame.pack(side="left", fill="both", expand=True, padx=(0, 10))
        
        # Список результатів
        results_label = ttk.Label(left_frame, text="Search Results:")
        results_label.pack(anchor="w")
        
        # Treeview для результатів
        columns = ("#", "Title", "Channel")
        self.results_tree = ttk.Treeview(left_frame, columns=columns, show="headings", height=12)
        
        self.results_tree.heading("#", text="#")
        self.results_tree.heading("Title", text="Video Title")
        self.results_tree.heading("Channel", text="Channel")
        
        self.results_tree.column("#", width=40)
        self.results_tree.column("Title", width=300)
        self.results_tree.column("Channel", width=150)
        
        # Прокрутка для Treeview
        tree_scroll = ttk.Scrollbar(left_frame, orient="vertical", command=self.results_tree.yview)
        self.results_tree.configure(yscrollcommand=tree_scroll.set)
        
        self.results_tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")
        
        self.results_tree.bind("<<TreeviewSelect>>", self.on_video_select)
        
        # Права панель - прев'ю та кнопки
        right_frame = ttk.Frame(content_frame, width=350)
        right_frame.pack(side="right", fill="y")
        right_frame.pack_propagate(False)
        
        # Прев'ю
        preview_frame = ttk.LabelFrame(right_frame, text="Preview", padding="10")
        preview_frame.pack(fill="x", pady=(0, 10))
        
        self.thumbnail_label = ttk.Label(preview_frame, text="Thumbnail will appear here\n\nSelect a video from search results", 
                                        background="white", anchor="center", relief="solid")
        self.thumbnail_label.pack(fill="both", padx=5, pady=5)
        self.thumbnail_label.configure(background="white")
        
        # Інформація про відео
        info_frame = ttk.Frame(preview_frame)
        info_frame.pack(fill="x", pady=(10, 0))
        
        self.title_var = tk.StringVar(value="No video selected")
        self.channel_var = tk.StringVar(value="")
        self.published_var = tk.StringVar(value="")
        
        title_label = ttk.Label(info_frame, textvariable=self.title_var, wraplength=300, foreground="blue", cursor="hand2")
        title_label.pack(anchor="w")
        title_label.bind("<Button-1>", lambda e: self.open_in_browser())
        
        ttk.Label(info_frame, textvariable=self.channel_var, foreground="green").pack(anchor="w")
        ttk.Label(info_frame, textvariable=self.published_var, foreground="gray", font=("Arial", 8)).pack(anchor="w")
        
        # Кнопки дій
        buttons_frame = ttk.LabelFrame(right_frame, text="Actions", padding="10")
        buttons_frame.pack(fill="x", pady=(0, 10))
        
        self.save_btn = ttk.Button(buttons_frame, text="💾 Save Video", command=self.save_video, state="disabled")
        self.save_btn.pack(fill="x", pady=2)
        
        self.browser_btn = ttk.Button(buttons_frame, text="🌐 Open in Browser", command=self.open_in_browser, state="disabled")
        self.browser_btn.pack(fill="x", pady=2)
        
        if WEBVIEW_AVAILABLE:
            self.webview_btn = ttk.Button(buttons_frame, text="▶️ Open in App", command=self.open_in_app, state="disabled")
            self.webview_btn.pack(fill="x", pady=2)
        
        # Керування збереженими
        saved_frame = ttk.LabelFrame(right_frame, text="Saved Videos", padding="10")
        saved_frame.pack(fill="x")
        
        ttk.Button(saved_frame, text="📂 Show Saved Videos", command=self.show_saved).pack(fill="x", pady=2)
        ttk.Button(saved_frame, text="🔄 Refresh List", command=self.refresh_saved).pack(fill="x", pady=2)
        ttk.Button(saved_frame, text="🗑️ Clear All Saved", command=self.clear_saved).pack(fill="x", pady=2)
        
        # Статус бар
        self.status_var = tk.StringVar(value="Ready to search YouTube videos")
        status_bar = ttk.Label(main_frame, textvariable=self.status_var, relief="sunken", padding="5")
        status_bar.pack(fill="x", pady=(10, 0))
    
    def search_videos(self):
        query = self.search_entry.get().strip()
        if not query:
            messagebox.showwarning("Warning", "Please enter a search query!")
            return
        
        if API_KEY == "YOUR_YOUTUBE_API_KEY_HERE":
            messagebox.showerror("API Key Required", 
                               "Please set your YouTube API key in the code!\n\n"
                               "Get one from: https://console.cloud.google.com/")
            return
        
        self.search_btn.state(['disabled'])
        self.progress.start(10)
        self.status_var.set("Searching YouTube...")
        
        # Очистити попередні результати
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        
        # Пошук у фоні
        thread = threading.Thread(target=self._search_thread, args=(query,))
        thread.daemon = True
        thread.start()
    
    def _search_thread(self, query):
        try:
            max_results = int(self.max_results_var.get())
            order = self.order_var.get()
            
            results = search_youtube(query, max_results, order)
            self.root.after(0, self._display_results, results, query)
            
        except Exception as e:
            self.root.after(0, self._display_error, str(e))
    
    def _display_results(self, results, query):
        self.current_results = results
        self.search_btn.state(['!disabled'])
        self.progress.stop()
        self.status_var.set(f"Found {len(results)} videos for '{query}'")
        
        for i, video in enumerate(results, 1):
            self.results_tree.insert("", "end", values=(
                i, 
                video["title"][:80] + "..." if len(video["title"]) > 80 else video["title"],
                video["channel"]
            ))
    
    def _display_error(self, error_msg):
        self.search_btn.state(['!disabled'])
        self.progress.stop()
        self.status_var.set("Search failed")
        messagebox.showerror("Search Error", error_msg)
    
    def on_video_select(self, event):
        selection = self.results_tree.selection()
        if not selection:
            return
        
        index = self.results_tree.index(selection[0])
        if 0 <= index < len(self.current_results):
            self.selected_video = self.current_results[index]
            self._update_preview()
    
    def _update_preview(self):
        if not self.selected_video:
            return
        
        video = self.selected_video
        
        # Оновити текст
        self.title_var.set(video["title"])
        self.channel_var.set(f"Channel: {video['channel']}")
        self.published_var.set(f"Published: {video['published_at'][:10] if video['published_at'] else 'Unknown'}")
        
        # Активувати кнопки
        self.save_btn.state(['!disabled'])
        self.browser_btn.state(['!disabled'])
        if WEBVIEW_AVAILABLE:
            self.webview_btn.state(['!disabled'])
        
        # Завантажити thumbnail
        if PIL_AVAILABLE and video["thumbnail"]:
            try:
                response = requests.get(video["thumbnail"], timeout=10)
                img = Image.open(BytesIO(response.content))
                img.thumbnail((320, 180))
                photo = ImageTk.PhotoImage(img)
                self._current_photo = photo
                self.thumbnail_label.configure(image=photo, text="")
            except Exception as e:
                self.thumbnail_label.configure(image="", text="Thumbnail load failed")
                self._current_photo = None
        else:
            self.thumbnail_label.configure(image="", text="No thumbnail available")
            self._current_photo = None
    
    def save_video(self):
        if not self.selected_video:
            messagebox.showwarning("Warning", "Please select a video first!")
            return
        
        video = self.selected_video
        try:
            save_to_db(
                video["title"],
                video["url"], 
                video["channel"],
                video["thumbnail"],
                video["description"],
                video["published_at"],
                video["query"]
            )
            messagebox.showinfo("Success", f"Video saved to database!\n\n{video['title']}")
            self.status_var.set("Video saved successfully")
        except Exception as e:
            messagebox.showerror("Database Error", f"Failed to save video: {str(e)}")
    
    def open_in_browser(self):
        if not self.selected_video:
            return
        webbrowser.open(self.selected_video["url"])
    
    def open_in_app(self):
        if not self.selected_video or not WEBVIEW_AVAILABLE:
            messagebox.showinfo("Info", "pywebview not available - opening in browser")
            self.open_in_browser()
            return
        
        def _open_webview():
            try:
                webview.create_window(
                    f"{self.selected_video['title'][:50]}...",
                    self.selected_video["url"],
                    width=1024,
                    height=768
                )
                webview.start()
            except Exception as e:
                messagebox.showerror("Webview Error", f"Cannot open webview: {str(e)}")
                self.open_in_browser()
        
        thread = threading.Thread(target=_open_webview, daemon=True)
        thread.start()
    
    def show_saved(self):
        try:
            saved_videos = get_all_from_db()
            if not saved_videos:
                messagebox.showinfo("Info", "No saved videos in database!")
                return
            
            # Створюємо вікно для відображення збережених відео
            top = tk.Toplevel(self.root)
            top.title("Saved YouTube Videos")
            top.geometry("900x600")
            
            # Frame для Treeview
            tree_frame = ttk.Frame(top)
            tree_frame.pack(fill="both", expand=True, padx=10, pady=10)
            
            # Treeview
            columns = ("Title", "Channel", "URL", "Saved Date")
            tree = ttk.Treeview(tree_frame, columns=columns, show="headings", height=20)
            
            tree.heading("Title", text="Video Title")
            tree.heading("Channel", text="Channel")
            tree.heading("URL", text="URL")
            tree.heading("Saved Date", text="Saved Date")
            
            tree.column("Title", width=300)
            tree.column("Channel", width=150)
            tree.column("URL", width=200)
            tree.column("Saved Date", width=120)
            
            # Додаємо прокрутку
            scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=scrollbar.set)
            
            # Додаємо дані
            for video in saved_videos:
                title, url, channel, _, _, _, _, saved_date = video
                tree.insert("", "end", values=(title, channel, url, saved_date[:16]))
            
            tree.pack(side="left", fill="both", expand=True)
            scrollbar.pack(side="right", fill="y")
            
            # Кнопки дій
            button_frame = ttk.Frame(top)
            button_frame.pack(fill="x", padx=10, pady=10)
            
            ttk.Button(button_frame, text="Open Selected", 
                      command=lambda: self._open_selected_saved(tree)).pack(side="left", padx=5)
            ttk.Button(button_frame, text="Delete Selected", 
                      command=lambda: self._delete_selected_saved(tree, top)).pack(side="left", padx=5)
            ttk.Button(button_frame, text="Close", 
                      command=top.destroy).pack(side="right", padx=5)
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load saved videos: {str(e)}")
    
    def _open_selected_saved(self, tree):
        selection = tree.selection()
        if not selection:
            return
        item = tree.item(selection[0])
        url = item["values"][2]  # URL знаходиться в третьому стовпці
        webbrowser.open(url)
    
    def _delete_selected_saved(self, tree, window):
        selection = tree.selection()
        if not selection:
            return
        
        item = tree.item(selection[0])
        url = item["values"][2]
        title = item["values"][0]
        
        if messagebox.askyesno("Confirm Delete", f"Delete saved video?\n\n{title}"):
            delete_from_db(url)
            tree.delete(selection[0])
            messagebox.showinfo("Success", "Video deleted from database")
    
    def refresh_saved(self):
        self.show_saved()
    
    def clear_saved(self):
        if messagebox.askyesno("Confirm Clear", "Delete ALL saved videos from database?"):
            try:
                conn = sqlite3.connect(DB_NAME)
                c = conn.cursor()
                c.execute("DELETE FROM videos")
                conn.commit()
                conn.close()
                messagebox.showinfo("Success", "All saved videos deleted")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to clear database: {str(e)}")

def main():
    # Ініціалізація бази даних
    init_db()
    
    # Перевірка API ключа
    if API_KEY == "YOUR_YOUTUBE_API_KEY_HERE":
        print("⚠️  WARNING: Please set your YouTube API key in the API_KEY variable!")
        print("Get one from: https://console.cloud.google.com/")
        print("Enable YouTube Data API v3 for your project")
    
    # Запуск GUI
    root = tk.Tk()
    app = YouTubeApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()