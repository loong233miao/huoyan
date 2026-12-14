"""Render immutable uploaded PDF pages locally, preserving the original layout."""

import io
import threading

import pypdfium2 as pdfium
from fastapi import HTTPException

# PDFium is not thread-safe, including calls on independent documents.
RENDER_LOCK = threading.Lock()


def render_page(data, index):
    with RENDER_LOCK:
        try:
            with pdfium.PdfDocument(data) as document:
                if index > len(document):
                    raise HTTPException(404, "该 PDF 页面不存在。")
                page = document[index - 1]
                try:
                    width, height = page.get_size()
                    if width <= 0 or height <= 0 or max(width, height) > 20000:
                        raise HTTPException(422, "页面尺寸异常，无法预览；请下载原件查看。")
                    scale = min(2, 1800 / width, 2600 / height)
                    bitmap = page.render(scale=scale, rev_byteorder=True)
                    try:
                        image = bitmap.to_pil()
                        try:
                            output = io.BytesIO()
                            image.save(output, format="PNG")
                            return output.getvalue()
                        finally:
                            image.close()
                    finally:
                        bitmap.close()
                finally:
                    page.close()
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "页面预览失败，请打开原始 PDF 或切换提取文字。")
