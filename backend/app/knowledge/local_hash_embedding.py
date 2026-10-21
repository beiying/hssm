"""本地确定性演示嵌入（G5）：字符二元组特征哈希 + L2 归一。

- 仅标准库（hashlib），离线、免费、零数据外发；
- 同一文本任何时刻产出完全相同的向量（md5 跨平台稳定，不依赖内置 hash()）；
- 采用 1024 维 + 仅二元组：实测 256 维/含一元组时哈希碰撞基线过高
  （无关文本余弦可达 ~0.14，与相关文本 0.2+ 难以分离）；当前方案实测
  相关查询 ≥0.19、无关查询 ≤0.05，检索阈值 0.1 两侧余量约 2 倍；
- 检索质量仍为演示级（词面重叠近似），不承诺语义检索效果；
- 正式 Provider（OpenAI 兼容）接入后经配置切换，检索业务代码不变。
"""
import hashlib
import math
import re

_TOKEN_SPLIT = re.compile(r"[\s，。；、：,.;:！？!?（）()【】\[\]「」·—…\-/]+")


def _bigrams(text: str) -> list[str]:
    """中文无分词依赖：以相邻字符二元组作为词面特征（一元组噪声大，弃用）。"""
    tokens: list[str] = []
    for word in _TOKEN_SPLIT.split(text.lower()):
        chars = list(word)
        tokens.extend(chars[i] + chars[i + 1] for i in range(len(chars) - 1))
    return tokens


def _hash_token(token: str) -> tuple[int, int]:
    digest = hashlib.md5(token.encode("utf-8")).digest()
    index = int.from_bytes(digest[:4], "big")
    sign = 1 if digest[4] & 1 else -1
    return index, sign


class LocalHashEmbedding:
    name = "local_hash"
    dimension = 1024

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dimension
        for token in _bigrams(text):
            index, sign = _hash_token(token)
            vec[index % self.dimension] += sign
        norm = math.sqrt(sum(x * x for x in vec))
        if norm == 0.0:
            return vec  # 无二元组的文本（如单字）：零向量，不参与有效匹配
        return [x / norm for x in vec]
