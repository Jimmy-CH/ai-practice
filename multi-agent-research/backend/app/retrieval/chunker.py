from dataclasses import dataclass


@dataclass(frozen=True)
class Piece:
    text: str
    start: int
    end: int


class TextChunker:
    def __init__(self, size: int = 800, overlap: int = 100):
        if size <= 0:
            raise ValueError("size must be positive")
        if overlap < 0 or overlap >= size:
            raise ValueError("overlap must satisfy 0 <= overlap < size")
        self.size = size
        self.overlap = overlap

    def split(self, text: str) -> list[Piece]:
        step = self.size - self.overlap
        pieces: list[Piece] = []
        start = 0
        length = len(text)
        while start < length:
            end = min(start + self.size, length)
            chunk = text[start:end].strip()
            if chunk:
                pieces.append(Piece(text=chunk, start=start, end=end))
            start += step
        return pieces