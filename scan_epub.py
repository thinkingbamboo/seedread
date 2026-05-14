"""
scan_epub.py — 扫描 EPUB 电子书，标注生词，生成 HTML 和 CSV。

用法:
    python scan_epub.py

输入 (同一目录):
    *.epub             电子书文件（修改 EPUB_PATH 变量以支持不同文件）
    known_words.txt    已知词汇库（每行一个词，小写）

输出:
    annotated_book.html  生词红色加粗标注的 HTML（离线也用）
    index.html           同 annotated_book.html，但含 PWA meta/Manifest/Service Worker
    new_words.csv        生词表（word, count）
"""

import os
import re
import csv
from collections import Counter

try:
    import ebooklib
    from ebooklib import epub
except ImportError:
    print("❌ 缺少 ebooklib，请执行: pip install ebooklib")
    exit(1)

try:
    from bs4 import BeautifulSoup
except ImportError:
    print("❌ 缺少 beautifulsoup4，请执行: pip install beautifulsoup4")
    exit(1)

# ── 路径配置 ──────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

EPUB_PATH = os.path.join(BASE_DIR, "Neuromancer_-_William_Gibson.epub")
KNOWN_WORDS_PATH = os.path.join(BASE_DIR, "known_words.txt")
ANNOTATED_HTML_PATH = os.path.join(BASE_DIR, "annotated_book.html")
INDEX_HTML_PATH = os.path.join(BASE_DIR, "index.html")
CSV_OUTPUT = os.path.join(BASE_DIR, "new_words.csv")


# ── 1. 加载已知词汇 ──────────────────────────────────
def load_known_words(path: str) -> set[str]:
    words: set[str] = set()
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            word = line.strip().lower()
            if word:
                words.add(word)
    return words


# ── 2. 解析 EPUB ──────────────────────────────────────
def extract_texts(epub_path: str) -> list[tuple[str, str]]:
    """
    返回 [(展示文本, 分析文本)]，每章节一对。
    展示文本：保留原文标点、大小写、段落
    分析文本：小写、去标点、排除数字 & 单字母词
    """
    book = epub.read_epub(epub_path)

    chapters: list[tuple[str, str]] = []
    for item in book.get_items():
        if item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue

        soup = BeautifulSoup(item.get_content(), "html.parser")

        for tag in soup(["script", "style"]):
            tag.decompose()

        body = soup.find("body")
        if body is None:
            continue

        raw_text = body.get_text()

        # ── 展示文本：保留段落结构 ──
        paragraphs = [p.strip() for p in raw_text.split("\n") if p.strip()]
        display_text = "\n\n".join(paragraphs)

        # ── 分析文本：小写去标点，过滤 ──
        analysis_paragraphs: list[str] = []
        for para in paragraphs:
            cleaned = re.sub(r"[^a-z\s]", "", para.lower())
            tokens = [t for t in cleaned.split() if len(t) > 1]
            if tokens:
                analysis_paragraphs.append(" ".join(tokens))

        analysis_text = "\n".join(analysis_paragraphs)
        chapters.append((display_text, analysis_text))

    return chapters


# ── 3. 生词扫描 ──────────────────────────────────────
def scan_new_words(chapters: list[tuple[str, str]], known: set[str]) -> Counter:
    counter: Counter = Counter()
    for _, analysis in chapters:
        for token in analysis.split():
            if token not in known:
                counter[token] += 1
    return counter


# ── 4. 生成标注版 HTML ──────────────────────────────
def build_annotated_html(
    chapters: list[tuple[str, str]], new_words: set[str]
) -> str:
    word_pattern = re.compile(r"(\b[^\s]+\b)")

    body_parts: list[str] = []

    for display_text, _ in chapters:
        if not display_text.strip():
            continue

        paragraphs = display_text.split("\n\n")
        for para in paragraphs:
            def _replace(m: re.Match) -> str:
                token = m.group(1)
                cleaned = re.sub(r"[^a-z]", "", token.lower())
                if cleaned in new_words:
                    return f'<span style="color:red;font-weight:bold">{token}</span>'
                return token

            processed = word_pattern.sub(_replace, para)
            body_parts.append(f"<p>{processed}</p>")

    return "\n".join(body_parts)


def assemble_html(body_html: str, *, pwa: bool = False) -> str:
    """Wrap body_html in full <html> with optional PWA additions."""
    lines: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
    ]

    if pwa:
        lines.extend([
            '<meta name="mobile-web-app-capable" content="yes">',
            '<meta name="apple-mobile-web-app-capable" content="yes">',
            '<meta name="apple-mobile-web-app-status-bar-style" content="black">',
            '<meta name="apple-mobile-web-app-title" content="SeedRead">',
            '<link rel="manifest" href="manifest.json">',
            '<link rel="icon" sizes="152x152" href="icon.png">',
            '<link rel="apple-touch-icon" sizes="152x152" href="icon.png">',
        ])

    lines.extend([
        "<title>SeedRead — New Words Highlighted</title>",
        "<style>",
        "  * { box-sizing: border-box; }",
        "  body { max-width: 720px; margin: 2em auto; line-height: 1.8; font-size: 16px; padding: 0 1em; }",
        "  p { margin: 0.8em 0; }",
        "</style>",
        "</head>",
        "<body>",
    ])

    lines.append(body_html)

    if pwa:
        lines.extend([
            "<script>",
            "if ('serviceWorker' in navigator) {",
            "  window.addEventListener('load', () => {",
            "    navigator.serviceWorker.register('sw.js')",
            "      .then(() => console.log('SW registered'))",
            "      .catch((e) => console.warn('SW failed:', e));",
            "  });",
            "}",
            "</script>",
        ])

    lines.extend(["</body>", "</html>"])
    return "\n".join(lines)


# ── 5. 导出词汇表 CSV ──────────────────────────────
def export_csv(counter: Counter, path: str) -> None:
    sorted_words = sorted(counter.items(), key=lambda x: (-x[1], x[0]))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["word", "count"])
        for word, count in sorted_words:
            writer.writerow([word, count])


# ── 6. 统计 & 输出 ──────────────────────────────────
def print_stats(total_tokens: int, counter: Counter) -> None:
    unique_new = len(counter)
    rate = unique_new / total_tokens * 100 if total_tokens > 0 else 0
    print(f"总词数（分析文本去标点后） : {total_tokens:,}")
    print(f"生词数（去重）           : {unique_new:,}")
    print(f"生词率                   : {rate:.2f}%")
    print()
    print("前 20 高频生词:")
    print(f"{'#':>3} {'word':<20} {'count':>6}")
    print("-" * 31)
    for i, (word, cnt) in enumerate(counter.most_common(20), 1):
        print(f"{i:>3} {word:<20} {cnt:>6}")


# ── Main ────────────────────────────────────────────
def main() -> None:
    if not os.path.exists(EPUB_PATH):
        print(f"❌ 未找到 EPUB 文件: {EPUB_PATH}")
        exit(1)

    if not os.path.exists(KNOWN_WORDS_PATH):
        print(f"❌ 未找到已知词汇文件: {KNOWN_WORDS_PATH}")
        exit(1)

    print("📖 加载已知词汇 ...")
    known = load_known_words(KNOWN_WORDS_PATH)
    print(f"   已知词汇数: {len(known)}")

    print("📖 解析 EPUB ...")
    chapters = extract_texts(EPUB_PATH)
    print(f"   章节数: {len(chapters)}")

    total_tokens = sum(len(analysis.split()) for _, analysis in chapters)
    print(f"   分析文本总词数: {total_tokens:,}")

    print("🔍 扫描生词 ...")
    new_words_counter = scan_new_words(chapters, known)
    print(f"   生词数量: {len(new_words_counter)}")

    print()
    print_stats(total_tokens, new_words_counter)

    # ── 生成 HTML body ──
    print()
    print("📝 生成标注版 HTML ...")
    new_words_set = set(new_words_counter.keys())
    body_html = build_annotated_html(chapters, new_words_set)

    # 保留 annotated_book.html（无 PWA）
    plain_html = assemble_html(body_html, pwa=False)
    with open(ANNOTATED_HTML_PATH, "w", encoding="utf-8") as f:
        f.write(plain_html)
    print(f"   → {ANNOTATED_HTML_PATH}")

    # 生成/覆盖 index.html（含 PWA header + SW 注册）
    pwa_html = assemble_html(body_html, pwa=True)
    with open(INDEX_HTML_PATH, "w", encoding="utf-8") as f:
        f.write(pwa_html)
    print(f"   → {INDEX_HTML_PATH}")

    # ── 导出 CSV ──
    print("📝 导出新词汇表 CSV ...")
    export_csv(new_words_counter, CSV_OUTPUT)
    print(f"   → {CSV_OUTPUT}")

    print()
    print("✅ 完成！")


if __name__ == "__main__":
    main()
