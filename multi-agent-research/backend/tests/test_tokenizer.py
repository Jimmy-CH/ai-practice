from app.retrieval.tokenizer import tokenize


def test_chinese_bigram():
    assert tokenize("多智能体") == ["多智", "智能", "能体"]


def test_single_char_kept():
    assert tokenize("A") == ["a"]


def test_punctuation_and_space_act_as_separators():
    assert tokenize("RAG，是 检索！") == ["ra", "ag", "是", "检索"]


def test_fullwidth_characters_normalized():
    assert tokenize("２０２４") == ["20", "02", "24"]
    assert tokenize("ＡＩ") == ["ai"]


def test_empty_text():
    assert tokenize("！！ ") == []