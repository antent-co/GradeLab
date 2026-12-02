"""离线二维码生成：优先用 OpenCV 自带的 QR 编码器。

不引入新依赖、不联网、不走 CDN；OpenCV 缺失或版本过旧时返回 None，桌面端
退化为只显示地址与口令。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap


def make_qr_pixmap(text: str, size: int = 240) -> QPixmap | None:
    if not str(text or "").strip():
        return None
    try:
        import cv2  # type: ignore

        encoder = cv2.QRCodeEncoder_create()
        matrix = encoder.encode(str(text))
        if matrix is None:
            return None
        height, width = matrix.shape[:2]
        if height <= 0 or width <= 0:
            return None
        image = QImage(
            matrix.data,
            width,
            height,
            int(matrix.strides[0]),
            QImage.Format.Format_Grayscale8,
        ).copy()
        # 用整数倍放大，避免二维码边缘发虚
        factor = max(1, int(size) // max(width, height))
        if factor > 1:
            image = image.scaled(
                width * factor,
                height * factor,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
        return QPixmap.fromImage(image)
    except Exception:
        return None
