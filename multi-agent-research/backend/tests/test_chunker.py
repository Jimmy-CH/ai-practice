import pytest

from app.retrieval.chunker import TextChunker


def test_split_uses_800_with_100_overlap():
    text = "字" * 1000
    pieces = TextChunker(size=800, overlap=100).split(text)
    assert [len(p.text) for p in pieces] == [800, 300]
    assert pieces[0].start == 0 and pieces[0].end == 800
    assert pieces[1].start == 700 and pieces[1].end == 1000


def test_short_text_single_piece():
    pieces = TextChunker().split("你好世界")
    assert len(pieces) == 1
    assert pieces[0].text == "你好世界"


def test_blank_text_yields_nothing():
    assert TextChunker().split("   \n\t ") == []


def test_invalid_parameters():
    with pytest.raises(ValueError):
        TextChunker(size=0)
    with pytest.raises(ValueError):
        TextChunker(size=100, overlap=100)
    with pytest.raises(ValueError):
        TextChunker(size=100, overlap=-1)