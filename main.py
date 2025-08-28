import json
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from tkinter import ttk
import datetime
import sys
import certifi

from firecrawl_client import FirecrawlClient
from tts import TTSPlayer

# 为打包后的 HTTPS 请求配置证书路径（requests/edge-tts）
try:
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except Exception:
    pass

def get_config_path() -> str:
    base = os.path.join(os.getenv("APPDATA") or os.path.expanduser("~"), "ArticleReader")
    os.makedirs(base, exist_ok=True)
    return os.path.join(base, "config.json")

CONFIG_PATH = get_config_path()

# 常用中文发音人
CHINESE_VOICES = [
    "zh-CN-XiaoxiaoNeural",
    "zh-CN-YunxiNeural",
    "zh-CN-XiaoyiNeural",
    "zh-CN-YunjianNeural",
    "zh-HK-HiuMaanNeural",
    "zh-HK-HiuGaaiNeural",
    "zh-TW-HsiaoChenNeural",
    "zh-TW-YunJheNeural",
]


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


class ArticleData:
    """存储抓取的文章数据"""
    def __init__(self, url: str, title: str, content: str, format_type: str):
        self.url = url
        self.title = title
        self.content = content
        self.format = format_type  # "html" 或 "markdown"
        self.timestamp = datetime.datetime.now()

    def get_display_text(self) -> str:
        """获取用于显示的文本"""
        return f"{self.title}\n\n{self.content}"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("ArticleReader - Firecrawl 朗读器")
        self.root.geometry("1080x680")

        self.config = load_config()
        api_key = os.getenv("FIRECRAWL_API_KEY") or self.config.get("firecrawl_api_key") or ""
        self.client = FirecrawlClient(api_key=api_key if api_key else None)
        self.tts = TTSPlayer()

        # 存储抓取的文章
        self.articles = {}  # url -> ArticleData
        self.current_url = None  # 当前显示的文章URL

        # 自动播放下一篇
        self.auto_play_next = tk.BooleanVar(value=self.config.get("auto_play_next", False))

        self._build_menu()
        self._build_ui()

        if not api_key:
            self._prompt_api_key_if_missing()

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        
        # 文件菜单
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="导入URL列表", command=self._import_urls)
        file_menu.add_command(label="导出当前文章", command=self._export_current_article)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self.root.quit)
        menubar.add_cascade(label="文件", menu=file_menu)
        
        # 设置菜单
        settings_menu = tk.Menu(menubar, tearoff=0)
        settings_menu.add_command(label="设置 Firecrawl API Key", command=self._set_api_key_dialog)
        settings_menu.add_checkbutton(label="自动播放下一篇", variable=self.auto_play_next, 
                                     command=self._toggle_auto_play)
        menubar.add_cascade(label="设置", menu=settings_menu)
        
        self.root.config(menu=menubar)

    def _toggle_auto_play(self):
        """切换自动播放设置"""
        self.config["auto_play_next"] = self.auto_play_next.get()
        save_config(self.config)

    def _build_ui(self):
        # 左侧面板：URL列表和操作按钮
        left_panel = tk.Frame(self.root, width=320)
        left_panel.pack(side=tk.LEFT, fill=tk.Y)

        # URL输入和抓取按钮
        url_frame = tk.Frame(left_panel)
        url_frame.pack(fill=tk.X, padx=8, pady=8)

        tk.Label(url_frame, text="URL:").pack(side=tk.LEFT)
        self.url_entry = tk.Entry(url_frame)
        self.url_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 4))
        tk.Button(url_frame, text="抓取", command=self._crawl_single_from_entry).pack(side=tk.LEFT)

        # URL列表操作按钮
        btn_frame = tk.Frame(left_panel)
        btn_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        tk.Button(btn_frame, text="导入URL", command=self._import_urls).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="抓取所选", command=self._crawl_selected).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="抓取全部", command=self._crawl_all).pack(side=tk.LEFT, padx=4)
        tk.Button(btn_frame, text="清空列表", command=self._clear_urls).pack(side=tk.LEFT, padx=4)

        # URL列表
        list_frame = tk.Frame(left_panel)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        
        # 使用Treeview替代Listbox，以便显示更多信息
        self.url_tree = ttk.Treeview(list_frame, columns=("状态",), show="tree headings")
        self.url_tree.heading("#0", text="URL")
        self.url_tree.heading("状态", text="状态")
        self.url_tree.column("#0", width=200)
        self.url_tree.column("状态", width=80)
        
        # 添加滚动条
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.url_tree.yview)
        self.url_tree.configure(yscrollcommand=scrollbar.set)
        
        self.url_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # 绑定双击事件
        self.url_tree.bind("<Double-1>", self._on_url_double_click)

        # 右侧面板：文章内容和TTS控制
        right_panel = tk.Frame(self.root)
        right_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # 状态栏
        status_frame = tk.Frame(right_panel)
        status_frame.pack(fill=tk.X, padx=10, pady=(8, 0))
        
        self.status_var = tk.StringVar(value="就绪")
        tk.Label(status_frame, textvariable=self.status_var, fg="#555").pack(side=tk.RIGHT)

        # TTS参数控制
        tts_params = tk.LabelFrame(right_panel, text="语音参数", padx=10, pady=8)
        tts_params.pack(fill=tk.X, padx=10, pady=(8, 8))

        # 发音人选择
        voice_row = tk.Frame(tts_params)
        voice_row.pack(fill=tk.X, pady=2)
        tk.Label(voice_row, text="发音人：").pack(side=tk.LEFT)
        self.voice_combo = ttk.Combobox(voice_row, values=CHINESE_VOICES, state="normal")
        self.voice_combo.set(self.config.get("tts_voice", "zh-CN-XiaoxiaoNeural"))
        self.voice_combo.pack(side=tk.LEFT, padx=6, fill=tk.X, expand=True)
        tk.Button(voice_row, text="应用", command=self._apply_voice).pack(side=tk.LEFT, padx=6)

        # 语速滑块
        rate_row = tk.Frame(tts_params)
        rate_row.pack(fill=tk.X, pady=2)
        tk.Label(rate_row, text="语速(-50..50)：").pack(side=tk.LEFT)
        self.rate_scale = tk.Scale(rate_row, from_=-50, to=50, orient=tk.HORIZONTAL, length=260,
                                   command=self._on_rate_change)
        self.rate_scale.set(int(self.config.get("tts_rate", 0)))
        self.rate_scale.pack(side=tk.LEFT, padx=6)

        # 音量滑块
        vol_row = tk.Frame(tts_params)
        vol_row.pack(fill=tk.X, pady=2)
        tk.Label(vol_row, text="音量(-50..50)：").pack(side=tk.LEFT)
        self.vol_scale = tk.Scale(vol_row, from_=-50, to=50, orient=tk.HORIZONTAL, length=260,
                                  command=self._on_volume_change)
        self.vol_scale.set(int(self.config.get("tts_volume", 0)))
        self.vol_scale.pack(side=tk.LEFT, padx=6)

        # 文章标题
        self.title_var = tk.StringVar(value="标题将显示在这里")
        title_lbl = tk.Label(right_panel, textvariable=self.title_var, font=("Microsoft YaHei", 14, "bold"))
        title_lbl.pack(fill=tk.X, padx=10, pady=(0, 6))

        # 文章内容
        content_frame = tk.Frame(right_panel)
        content_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        
        self.text = tk.Text(content_frame, wrap=tk.WORD)
        text_scroll = ttk.Scrollbar(content_frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=text_scroll.set)
        
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        text_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        # TTS控制按钮
        tts_frame = tk.Frame(right_panel)
        tts_frame.pack(fill=tk.X, padx=10, pady=(0, 10))
        
        tk.Button(tts_frame, text="朗读", command=self._speak).pack(side=tk.LEFT, padx=4)
        tk.Button(tts_frame, text="停止", command=self._stop_speak).pack(side=tk.LEFT, padx=4)
        tk.Button(tts_frame, text="导出文本", command=self._export_current_article).pack(side=tk.LEFT, padx=4)
        
        # 导航按钮
        nav_frame = tk.Frame(tts_frame)
        nav_frame.pack(side=tk.RIGHT)
        tk.Button(nav_frame, text="上一篇", command=self._prev_article).pack(side=tk.LEFT, padx=4)
        tk.Button(nav_frame, text="下一篇", command=self._next_article).pack(side=tk.LEFT, padx=4)

        # 应用初始TTS参数
        self.tts.set_voice(self.voice_combo.get().strip())
        self.tts.set_rate(self.rate_scale.get())
        self.tts.set_volume(self.vol_scale.get())

        # 关闭窗口处理
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_url_double_click(self, event):
        """双击URL列表项时显示对应文章"""
        selection = self.url_tree.selection()
        if not selection:
            return
        
        item_id = selection[0]
        url = self.url_tree.item(item_id, "text")
        
        if url in self.articles:
            self._display_article(url)
        else:
            # 如果文章未抓取，则抓取它
            self._crawl_one(url)

    def _display_article(self, url: str):
        """显示指定URL的文章"""
        if url not in self.articles:
            return
        
        article = self.articles[url]
        self.current_url = url
        
        # 更新UI
        self.title_var.set(article.title)
        self.text.delete("1.0", tk.END)
        self.text.insert(tk.END, article.get_display_text())
        
        # 更新树状图选中状态
        for item_id in self.url_tree.get_children():
            if self.url_tree.item(item_id, "text") == url:
                self.url_tree.selection_set(item_id)
                self.url_tree.see(item_id)
                break

    def _prev_article(self):
        """显示上一篇文章"""
        if not self.current_url or not self.articles:
            return
            
        # 获取所有URL的排序列表
        urls = sorted(self.articles.keys(), key=lambda u: self.articles[u].timestamp)
        if self.current_url not in urls:
            return
            
        idx = urls.index(self.current_url)
        if idx > 0:
            self._display_article(urls[idx - 1])

    def _next_article(self):
        """显示下一篇文章"""
        if not self.current_url or not self.articles:
            return
            
        # 获取所有URL的排序列表
        urls = sorted(self.articles.keys(), key=lambda u: self.articles[u].timestamp)
        if self.current_url not in urls:
            return
            
        idx = urls.index(self.current_url)
        if idx < len(urls) - 1:
            self._display_article(urls[idx + 1])

    def _export_current_article(self):
        """导出当前文章到文本文件"""
        if not self.current_url or self.current_url not in self.articles:
            messagebox.showinfo("提示", "没有可导出的文章。")
            return
            
        article = self.articles[self.current_url]
        
        # 生成默认文件名
        safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in article.title)
        safe_title = safe_title[:50]  # 限制长度
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"{safe_title}_{timestamp}.txt"
        
        # 弹出保存对话框
        file_path = filedialog.asksaveasfilename(
            title="导出文章",
            defaultextension=".txt",
            initialfile=default_name,
            filetypes=[("Text Files", "*.txt"), ("Markdown Files", "*.md"), ("All Files", "*.*")]
        )
        
        if not file_path:
            return
            
        try:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(f"{article.title}\n\n{article.content}")
            self._set_status(f"文章已导出到 {os.path.basename(file_path)}")
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def _apply_voice(self):
        voice = (self.voice_combo.get() or "").strip()
        if not voice:
            messagebox.showinfo("提示", "请输入发音人名称。")
            return
        self.tts.set_voice(voice)
        self.config["tts_voice"] = voice
        save_config(self.config)
        self._set_status(f"发音人已设置为 {voice}")

    def _on_rate_change(self, _val):
        try:
            v = int(float(_val))
        except Exception:
            v = 0
        self.tts.set_rate(v)
        self.config["tts_rate"] = v
        save_config(self.config)

    def _on_volume_change(self, _val):
        try:
            v = int(float(_val))
        except Exception:
            v = 0
        self.tts.set_volume(v)
        self.config["tts_volume"] = v
        save_config(self.config)

    def _prompt_api_key_if_missing(self):
        messagebox.showinfo("提示", "首次使用需要设置 Firecrawl API Key。您可在设置菜单中进行配置，或设置环境变量 FIRECRAWL_API_KEY。")

    def _set_api_key_dialog(self):
        current = ""
        try:
            current = self.client.api_key
        except Exception:
            current = self.config.get("firecrawl_api_key", "")
        key = simpledialog.askstring("设置 API Key", "请输入 Firecrawl API Key：", initialvalue=current, show="*")
        if key:
            self.client.set_api_key(key)
            self.config["firecrawl_api_key"] = key
            save_config(self.config)
            self._set_status("API Key 已更新")

    def _set_status(self, msg: str):
        self.status_var.set(msg)
        self.root.update_idletasks()

    def _add_url_to_tree(self, url: str, status: str = "未抓取"):
        """添加URL到树状图"""
        # 检查URL是否已存在
        for item_id in self.url_tree.get_children():
            if self.url_tree.item(item_id, "text") == url:
                self.url_tree.item(item_id, values=(status,))
                return item_id
                
        # 添加新URL
        return self.url_tree.insert("", "end", text=url, values=(status,))

    def _update_url_status(self, url: str, status: str):
        """更新URL的状态"""
        for item_id in self.url_tree.get_children():
            if self.url_tree.item(item_id, "text") == url:
                self.url_tree.item(item_id, values=(status,))
                break

    def _import_urls(self):
        path = filedialog.askopenfilename(
            title="选择包含URL的TXT文件",
            filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                lines = [ln.strip() for ln in f.readlines()]
            urls = [u for u in lines if u and not u.startswith("#")]
            if not urls:
                messagebox.showwarning("提示", "文件中未发现有效URL。")
                return
            for u in urls:
                self._add_url_to_tree(u)
            self._set_status(f"已导入 {len(urls)} 个URL")
        except Exception as e:
            messagebox.showerror("错误", f"读取文件失败：{e}")

    def _clear_urls(self):
        """清空URL列表"""
        if messagebox.askyesno("确认", "确定要清空URL列表和已抓取的文章吗？"):
            self.url_tree.delete(*self.url_tree.get_children())
            self.articles.clear()
            self.current_url = None
            self.title_var.set("标题将显示在这里")
            self.text.delete("1.0", tk.END)
            self._set_status("URL列表已清空")

    def _crawl_selected(self):
        """抓取选中的URL"""
        selection = self.url_tree.selection()
        if not selection:
            messagebox.showinfo("提示", "请在左侧列表选择至少一个URL。")
            return
        
        urls = [self.url_tree.item(item_id, "text") for item_id in selection]
        self._crawl_batch(urls)

    def _crawl_all(self):
        """抓取所有URL"""
        items = self.url_tree.get_children()
        if not items:
            messagebox.showinfo("提示", "URL列表为空。")
            return
        
        urls = [self.url_tree.item(item_id, "text") for item_id in items]
        self._crawl_batch(urls)

    def _crawl_single_from_entry(self):
        """从输入框抓取单个URL"""
        url = (self.url_entry.get() or "").strip()
        if not url:
            messagebox.showinfo("提示", "请输入URL。")
            return
        
        # 添加到URL列表
        self._add_url_to_tree(url)
        self._crawl_one(url)

    def _crawl_one(self, url: str):
        """抓取单个URL"""
        def worker():
            self._update_url_status(url, "抓取中...")
            self._set_status(f"正在抓取: {url}")
            
            try:
                title, content, format_type = self.client.scrape(url)
                
                # 保存文章数据
                article = ArticleData(url, title, content, format_type)
                self.articles[url] = article
                
                # 更新UI
                self.root.after(0, lambda: self._update_url_status(url, format_type))
                self.root.after(0, lambda: self._display_article(url))
                self.root.after(0, lambda: self._set_status(f"抓取完成: {url}"))
                
            except Exception as e:
                self.root.after(0, lambda: self._update_url_status(url, "失败"))
                self.root.after(0, lambda: self._set_status(f"抓取失败: {url}"))
                self.root.after(0, lambda: messagebox.showerror("抓取失败", f"{url}\n{str(e)}"))
        
        threading.Thread(target=worker, daemon=True).start()

    def _crawl_batch(self, urls):
        """批量抓取URL"""
        def worker():
            ok = 0
            first_success = None
            
            for idx, url in enumerate(urls, start=1):
                self._update_url_status(url, "抓取中...")
                self._set_status(f"抓取中 ({idx}/{len(urls)}): {url}")
                
                try:
                    title, content, format_type = self.client.scrape(url)
                    
                    # 保存文章数据
                    article = ArticleData(url, title, content, format_type)
                    self.articles[url] = article
                    
                    # 更新UI
                    self.root.after(0, lambda u=url, f=format_type: self._update_url_status(u, f))
                    
                    ok += 1
                    if first_success is None:
                        first_success = url
                        
                except Exception as e:
                    self.root.after(0, lambda u=url: self._update_url_status(u, "失败"))
                    self.root.after(0, lambda u=url, err=e: messagebox.showwarning("警告", f"{u}\n{err}"))
            
            # 完成后显示第一篇成功抓取的文章
            if first_success:
                self.root.after(0, lambda: self._display_article(first_success))
                
            self.root.after(0, lambda: self._set_status(f"完成：成功 {ok}/{len(urls)}"))
            
        threading.Thread(target=worker, daemon=True).start()

    def _speak(self):
        """朗读当前文章"""
        content = self.text.get("1.0", tk.END).strip()
        if not content:
            messagebox.showinfo("提示", "没有可朗读的内容。")
            return
            
        # 设置朗读完成后的回调
        def on_speech_done():
            # 如果启用了自动播放下一篇，且当前有文章在显示
            if self.auto_play_next.get() and self.current_url:
                # 获取所有URL的排序列表
                urls = sorted(self.articles.keys(), key=lambda u: self.articles[u].timestamp)
                if self.current_url in urls:
                    idx = urls.index(self.current_url)
                    if idx < len(urls) - 1:
                        next_url = urls[idx + 1]
                        self.root.after(1000, lambda: self._display_article(next_url))
                        self.root.after(1500, self._speak)
        
        self.tts.speak(content, on_speech_done)

    def _stop_speak(self):
        """停止朗读"""
        self.tts.stop()

    def _on_close(self):
        """关闭窗口时的处理"""
        try:
            self.tts.stop()
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    try:
        import multiprocessing
        multiprocessing.freeze_support()
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()