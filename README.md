# ArticleReader

一个基于 Python 的桌面应用，使用 Firecrawl 抓取网页内容，并通过 edge-tts 在线中文 TTS 朗读。

## 功能特点

- **智能抓取**：优先尝试解析 HTML 中的 `<title>` 与 `<article>` 标签，失败后尝试 markdown 格式
- **URL 列表管理**：支持从 txt 文件导入 URL 列表，双击列表项可查看对应文章
- **文章导航**：支持上一篇/下一篇切换，可设置自动播放下一篇
- **语音参数调整**：可选择不同发音人，调整语速和音量
- **文本导出**：支持将抓取的文章导出为文本文件
- **PyInstaller 兼容**：可打包为独立 exe 文件

## 环境要求

- Windows 10/11，Python 3.9+
- 需要 Firecrawl API Key（https://www.firecrawl.dev/）
- TTS 需联网（edge-tts）

## 安装

在项目根目录执行：

```
pip install -r requirements.txt
```

## 运行

```
python main.py
```

## 使用说明

1. **导入 URL**：
   
   - 在左侧输入框输入单个 URL 并点击"抓取"
   - 或点击"导入 URL"从 txt 文件导入多个 URL（每行一个）

2. **抓取文章**：
   
   - 单个 URL：在输入框输入并点击"抓取"
   - 批量抓取：选择左侧列表中的 URL，点击"抓取所选"或"抓取全部"

3. **阅读文章**：
   
   - 双击左侧列表中的 URL 可查看对应文章
   - 使用"上一篇"/"下一篇"按钮在已抓取文章间导航

4. **朗读控制**：
   
   - 点击"朗读"开始朗读当前文章
   - 点击"停止"结束朗读
   - 在"设置"菜单中可启用"自动播放下一篇"

5. **语音设置**：
   
   - 从下拉列表选择发音人并点击"应用"
   - 调整语速/音量滑块（-50..+50）

6. **导出文章**：
   
   - 点击"导出文本"或从"文件"菜单选择"导出当前文章"

## 打包为 exe

使用 PyInstaller 打包：

```
pyinstaller -F -w main.py --name ArticleReader --collect-all edge_tts --collect-all aiohttp --hidden-import aiosignal
```

## 备注

- 抓取逻辑：优先尝试解析 HTML 中的 `<title>` 与 `<article>` 标签，失败后尝试 markdown 格式
- 若公司网络拦截，可能需要设置代理：`$env:HTTPS_PROXY="http://user:pass@host:port"`