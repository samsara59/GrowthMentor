from pathlib import Path
from functools import lru_cache

import numpy as np
from PIL import Image, UnidentifiedImageError

from app.ingestion.schema import DocumentRecord


# 1. 延迟加载并缓存 OCR 模型
@lru_cache(maxsize=2)
def get_ocr_reader(*, offline=False):
    import easyocr

    return easyocr.Reader(["ch_sim", "en"], gpu=False, download_enabled=not offline)


def ocr_text(image_array: np.ndarray, reader) -> str:
    """按识别顺序拼接图片和扫描 PDF 页中的非空文本。"""
    results = reader.readtext(image_array, detail=1, paragraph=False)
    return "\n".join(line for _, text, _ in results if (line := text.strip()))


def read_image(file_path: str | Path, *, offline=False) -> list[DocumentRecord]:
    path = Path(file_path)

    # 检查文件是否存在
    if not path.is_file():
        raise FileNotFoundError(f"图片不存在: {path}")

    # 读取图像，并转换为 RGB 数组
    try:
        with Image.open(path) as image:
            if offline and image.width * image.height > 30_000_000:
                raise ValueError("图片分辨率过大，请先分割扫描件。")
            image_array = np.asarray(image.convert("RGB"))

    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"无法解析图片: {path}") from exc

    full_text = ocr_text(image_array, get_ocr_reader(offline=offline))
    if not full_text:
        return []

    # 转换为统一数据结构
    record = DocumentRecord(source=path.name, location="整张图片", text=full_text, method="ocr")

    return [record]
