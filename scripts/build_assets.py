"""Build two content-addressed browser assets without a Node toolchain."""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
CSS = ["styles", "product-polish", "insights", "lens", "desk", "review", "analyst", "navigator", "theme", "market", "periodic", "reading-guide", "statistics-demo", "table-layout", "research"]
JS = ["review", "analyst", "navigator", "diagnosis", "insights", "lens", "brief", "market", "business-case", "market-screen", "periodic", "reading-guide", "tracking", "statistics-demo", "research", "app", "stage"]


def build(web=WEB):
    generated = web / "assets"
    generated.mkdir(exist_ok=True)
    paths = {}
    for extension, names in [("css", CSS), ("js", JS)]:
        parts = []
        for name in names:
            content = (web / f"{name}.{extension}").read_text(encoding="utf-8-sig")
            content = re.sub(r'@charset\s+"[^"]+";', "", content)
            parts.append(f"/* Source: {name}.{extension} */\n{content}")
        content = ("\n" if extension == "css" else "\n;\n").join(parts)
        digest = hashlib.sha256(content.encode()).hexdigest()[:12]
        filename = f"app.{digest}.{extension}"
        (generated / filename).write_text(content, encoding="utf-8")
        paths[extension] = f"/static/assets/{filename}"
    index = web / "index.html"
    html = index.read_text(encoding="utf-8")
    html = re.sub(r'  <link rel="stylesheet"[^>]+>\n', "", html)
    html = re.sub(r'  <script defer src="[^"]+"></script>\n', "", html)
    html = html.replace("</head>", f'  <link rel="stylesheet" href="{paths["css"]}">\n  <script defer src="{paths["js"]}"></script>\n</head>')
    index.write_text(html, encoding="utf-8")
    print("Built", *paths.values())


if __name__ == "__main__":
    build()
