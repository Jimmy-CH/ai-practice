import re
import unicodedata

_SEGMENT = re.compile(r"[0-9a-z\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """先 NFKC 归一化全角字符，再按非字母数字汉字切段，段内取相邻 2-gram；单字段保留自身。"""
    tokens: list[str] = []
    normalized = unicodedata.normalize("NFKC", text).lower()
    for segment in _SEGMENT.findall(normalized):
        if len(segment) == 1:
            tokens.append(segment)
        else:
            tokens.extend(segment[i : i + 2] for i in range(len(segment) - 1))
    return tokens