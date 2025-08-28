import os
import re
import json
import html as htmllib
import requests
from typing import Optional, Tuple, Dict, Any


class FirecrawlError(Exception):
    pass


def extract_between_article(html: str) -> Optional[str]:
    """Extract the first <article>...</article> inner HTML."""
    if not html:
        return None
    m = re.search(r"(?is)<article\b[^>]*>(.*?)</article>", html)
    return m.group(1) if m else None


def extract_title_html(html: str) -> Optional[str]:
    """Extract the content of <title> for page title."""
    if not html:
        return None
    m = re.search(r"(?is)<title[^>]*>(.*?)</title>", html)
    if not m:
        return None
    # Strip any inner tags (rare) and unescape
    t = re.sub(r"(?is)<[^>]+>", "", m.group(1))
    t = htmllib.unescape(t)
    return t.strip() or None


def html_to_text(fragment_html: str) -> str:
    """Convert an HTML fragment (e.g., inside <article>) into readable text."""
    if not fragment_html:
        return ""

    s = fragment_html

    # Remove scripts/styles entirely
    s = re.sub(r"(?is)<script[^>]*>.*?</script>", "", s)
    s = re.sub(r"(?is)<style[^>]*>.*?</style>", "", s)

    # Block-level tags to newlines for structure
    block_tags = [
        "p", "div", "section", "article", "header", "footer", "nav",
        "ul", "ol", "li", "table", "tr", "td", "th",
        "h1", "h2", "h3", "h4", "h5", "h6",
        "blockquote", "pre", "figure", "figcaption", "main"
    ]
    for tag in block_tags:
        s = re.sub(rf"(?is)</{tag}\s*>", "\n", s)
        s = re.sub(rf"(?is)<{tag}\b[^>]*>", "", s)

    # Line breaks
    s = re.sub(r"(?is)<br\s*/?>", "\n", s)

    # Images -> alt text
    s = re.sub(r'(?is)<img[^>]*alt="([^"]+)"[^>]*>', r"\1", s)
    s = re.sub(r"(?is)<img[^>]*>", "", s)

    # Links: keep inner text
    s = re.sub(r"(?is)<a\b[^>]*>(.*?)</a>", r"\1", s)

    # Remove remaining tags
    s = re.sub(r"(?is)<[^>]+>", "", s)

    # Unescape entities
    s = htmllib.unescape(s)

    # Normalize whitespace
    s = re.sub(r"[ \t\r\f]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    s = s.strip()
    return s


class FirecrawlClient:
    def __init__(self, api_key: Optional[str] = None):
        self._api_key = api_key or os.getenv("FIRECRAWL_API_KEY")

    @property
    def api_key(self) -> str:
        if not self._api_key:
            raise FirecrawlError("缺少 Firecrawl API Key。请设置环境变量 FIRECRAWL_API_KEY，或在应用内设置。")
        return self._api_key

    def set_api_key(self, key: str):
        self._api_key = key

    def scrape(self, url: str, timeout: int = 60) -> Tuple[str, str, str]:
        """
        使用 Firecrawl 抓取内容，优先尝试 HTML 解析，失败后尝试 markdown。
        返回 (title_text, content_text, format)，其中 format 为 'html' 或 'markdown'
        """
        if not url or not isinstance(url, str):
            raise FirecrawlError("URL 无效。")

        # 先尝试 HTML 格式
        try:
            title, content = self._scrape_html(url, timeout)
            return title, content, "html"
        except Exception as e:
            if "未找到 <article> 正文内容" in str(e):
                # 尝试 markdown 格式
                try:
                    title, content = self._scrape_markdown(url, timeout)
                    return title, content, "markdown"
                except Exception as md_err:
                    # 如果 markdown 也失败，抛出原始 HTML 错误
                    raise e
            else:
                # 其他错误直接抛出
                raise

    def _scrape_html(self, url: str, timeout: int = 60) -> Tuple[str, str]:
        """
        使用 Firecrawl 抓取 HTML，并解析：
        - <title>...</title> 作为标题
        - 第一个 <article>...</article> 内的文本作为正文
        返回 (title_text, article_text)
        """
        response = self._make_request(url, ["html"], timeout)
        html = self._extract_html_from_response(response)

        title = extract_title_html(html) or "未命名文章"

        article_fragment = extract_between_article(html)
        if not article_fragment:
            raise FirecrawlError("未找到 <article> 正文内容。")

        article_text = html_to_text(article_fragment)
        if not article_text:
            raise FirecrawlError("解析 <article> 正文失败或为空。")

        return title, article_text

    def _scrape_markdown(self, url: str, timeout: int = 60) -> Tuple[str, str]:
        """
        使用 Firecrawl 抓取 markdown 格式内容。
        返回 (title, markdown_content)
        """
        response = self._make_request(url, ["markdown"], timeout)
        
        # 尝试从响应中提取 markdown
        node = response.get("data") if isinstance(response, dict) else None
        if node is None and isinstance(response, dict):
            node = response

        if not isinstance(node, dict):
            raise FirecrawlError("未找到有效的数据字段。")

        # 提取标题和 markdown 内容
        title = node.get("title")
        markdown = node.get("markdown") or node.get("content") or node.get("text") or ""

        if not title:
            # 尝试从 markdown 中提取标题
            lines = markdown.splitlines()
            for line in lines:
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
            if not title:
                title = "未命名文章"

        if not markdown:
            raise FirecrawlError("未能获取到 markdown 内容。")

        return title, markdown

    def _make_request(self, url: str, formats: list, timeout: int) -> Dict[str, Any]:
        """发送请求到 Firecrawl API 并返回响应数据"""
        endpoint = "https://api.firecrawl.dev/v1/scrape"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        payload = {
            "url": url,
            "formats": formats
        }

        try:
            resp = requests.post(endpoint, headers=headers, json=payload, timeout=timeout)
        except requests.RequestException as e:
            raise FirecrawlError(f"网络错误：{e}")

        if not (200 <= resp.status_code < 300):
            try:
                err = resp.json()
                err_msg = err.get("error") or err.get("message") or str(err)
            except Exception:
                err_msg = resp.text
            raise FirecrawlError(f"抓取失败（HTTP {resp.status_code}）：{err_msg}")

        try:
            return resp.json()
        except json.JSONDecodeError:
            raise FirecrawlError("响应解析失败（不是有效的 JSON）。")

    def _extract_html_from_response(self, response: Dict[str, Any]) -> str:
        """从响应中提取 HTML 内容"""
        node = response.get("data") if isinstance(response, dict) else None
        if node is None and isinstance(response, dict):
            node = response

        if not isinstance(node, dict):
            raise FirecrawlError("未找到有效的数据字段。")

        html = node.get("html") or ""
        if not html:
            # 有些版本可能返回 content 为 HTML
            maybe_html = node.get("content") or node.get("text") or ""
            if "<html" in str(maybe_html).lower() or "<article" in str(maybe_html).lower():
                html = str(maybe_html)

        if not html:
            raise FirecrawlError("未能获取到 HTML 内容。")

        return html