"""モデルに送る画像の縮小とエンコード。"""
import io
import os
from typing import Optional, Union


def resize_image_for_api(
    image_source: Union[str, "Image.Image"],
    max_size: int = 512,
    return_image: bool = False
) -> Optional[Union[str, "Image.Image"]]:
    """
    画像をリサイズし、Base64エンコードした文字列またはPIL Imageを返す。
    APIへの送信前に呼び出すことで、トークン消費を削減できる。

    Args:
        image_source: 画像ファイルのパス または PIL.Imageオブジェクト
        max_size: 最大辺のピクセル数（デフォルト512）
        return_image: Trueの場合、Base64ではなくPIL Imageを返す

    Returns:
        Base64エンコードされた画像文字列 または PIL Image。失敗時はNone。
    """
    try:
        from PIL import Image, ImageOps
        import base64

        # 入力がパスかPIL Imageかを判定
        if isinstance(image_source, str):
            if not image_source or not os.path.exists(image_source):
                return None
            img = Image.open(image_source)
            img = ImageOps.exif_transpose(img) or img
            should_close = True
        elif hasattr(image_source, 'size') and hasattr(image_source, 'mode'):
            # PIL Imageオブジェクト
            img = ImageOps.exif_transpose(image_source) or image_source.copy()
            should_close = False
        else:
            print(f"警告: resize_image_for_api: 不明な入力タイプ: {type(image_source)}")
            return None

        try:
            # リサイズが必要かチェック
            original_size = max(img.size)
            if original_size > max_size:
                # アスペクト比を維持してリサイズ
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                print(f"  - [Image Resize] {original_size}px -> {max(img.size)}px")

            # RGBAの場合はRGBに変換（PNGの透過対応）
            if img.mode == 'RGBA':
                background = Image.new('RGB', img.size, (255, 255, 255))
                background.paste(img, mask=img.split()[3])
                img = background

            if return_image:
                return img

            # Base64エンコードして返す（元の形式を維持）
            buffer = io.BytesIO()
            # 元の形式を取得（不明な場合はPNGにフォールバック）
            output_format = img.format or "PNG"
            # JPEGの場合はRGBモードが必要
            if output_format.upper() in ("JPEG", "JPG") and img.mode != "RGB":
                img = img.convert("RGB")
            img.save(buffer, format=output_format, optimize=True)
            return base64.b64encode(buffer.getvalue()).decode("utf-8"), output_format.lower()
        finally:
            # return_image=True の場合は呼び出し側でクローズするため、ここでは閉じない
            if not return_image and should_close and hasattr(img, 'close'):
                img.close()

    except Exception as e:
        source_info = image_source if isinstance(image_source, str) else f"PIL Image ({type(image_source)})"
        print(f"警告: 画像のリサイズに失敗しました ({source_info}): {e}")
        return None


def chat_image_data_url(data: bytes, media_type: str, *, resize=resize_image_for_api) -> str:
    """モデル向けの添付だけを旧UIと同じ最大768pxにする。"""
    import base64
    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        if max(image.size) > 768:
            resized = resize(image, max_size=768, return_image=False)
            if not resized:
                raise ValueError("chat image resizing failed")
            encoded, output_format = resized
            return f"data:image/{output_format};base64,{encoded}"
    return f"data:{media_type};base64,{base64.b64encode(data).decode('ascii')}"
