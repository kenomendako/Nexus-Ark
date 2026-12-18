"""Build model inputs from original chat attachments without changing their bytes."""
import base64
from io import BytesIO
import mimetypes

import filetype


def legacy_attachment_type(path) -> str:
    kind = filetype.guess(str(path))
    if kind:
        return kind.mime
    return mimetypes.guess_type(str(path))[0] or "text/plain"


def build_attachment_part(
    data: bytes,
    filename: str,
    media_type: str,
    *,
    native_pdf: bool = True,
) -> dict:
    if media_type.startswith("image/"):
        from utils import chat_image_data_url, resize_image_for_api

        if media_type in {"image/png", "image/jpeg", "image/webp"}:
            url = chat_image_data_url(data, media_type)
        else:
            from PIL import Image

            with Image.open(BytesIO(data)) as image:
                resized = resize_image_for_api(image.convert("RGBA"), max_size=768, return_image=False)
            if not resized:
                raise ValueError("画像をモデル向けに変換できませんでした。")
            encoded, image_format = resized
            url = f"data:image/{image_format};base64,{encoded}"
        return {"type": "image_url", "image_url": {"url": url}}

    if media_type.startswith(("audio/", "video/")) or (media_type == "application/pdf" and native_pdf):
        return {
            "type": "file",
            "source_type": "base64",
            "mime_type": media_type,
            "data": base64.b64encode(data).decode("ascii"),
        }

    if media_type == "application/pdf":
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data))
        body = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        if not body:
            raise ValueError("PDFから本文を読み取れませんでした。")
    else:
        body = data.decode("utf-8", errors="ignore")

    return {"type": "text", "text": f"[ATTACHED_FILE: {filename}]\n{body}\n[/ATTACHED_FILE]"}
