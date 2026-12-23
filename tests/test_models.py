"""The real embedding, reranking and OCR models. Run with: pytest -m models"""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from legalmind.config import Settings
from legalmind.ingestion.ocr import OcrEngine
from legalmind.retrieval.local_models import CrossEncoderReranker, FastEmbedder

pytestmark = pytest.mark.models
SETTINGS = Settings(_env_file=None)


def test_embedding_ranks_related_text_first():
    model = FastEmbedder(SETTINGS.embedding_model, SETTINGS.model_dir)
    query, near, far = np.array(
        model.embed(
            [
                "How can the contract be ended?",
                "Either party may terminate this agreement with 30 days notice.",
                "The seller delivers two hundred chairs to the warehouse.",
            ]
        )
    )
    assert len(query) == SETTINGS.embedding_dimensions
    assert query @ near > query @ far


def test_reranker_ranks_the_answer_first():
    scores = CrossEncoderReranker(SETTINGS.reranker_model, SETTINGS.model_dir).score(
        "What is the notice period?",
        ["The office is painted white.", "Termination requires 30 days written notice."],
    )
    assert scores[1] > scores[0]


def test_ocr_reads_an_image():
    image = Image.new("RGB", (900, 120), "white")
    font = ImageFont.load_default(size=36)
    ImageDraw.Draw(image).text((20, 30), "Monthly rent is 1200 dollars", "black", font=font)
    assert "1200" in OcrEngine()(image)
