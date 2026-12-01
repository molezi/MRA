try:
    from .project import configure_ocr_model
except ImportError:
    from project import configure_ocr_model


if __name__ == "__main__":
    print(f"OCR model configured: {configure_ocr_model()}")
