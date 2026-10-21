"""pgvector 列的 SQLAlchemy 类型映射（零第三方依赖）。

- DDL 渲染为 vector(N)；Python 侧以 list[float] 进出；
- 绑定值序列化为 pgvector 文本格式 "[1,2,...]"（psycopg3 以 unknown 类型
  传 str，由 PostgreSQL 依列/CAST 上下文解析为 vector）；
- 查询参数统一走 CAST(:param AS vector) 显式转换。
"""
from sqlalchemy.types import UserDefinedType


def vector_literal(vec: list[float]) -> str:
    """向量 → pgvector 文本字面量（定点 6 位小数，跨平台确定性）。"""
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


class VectorColumn(UserDefinedType):
    cache_ok = True

    def __init__(self, dimension: int) -> None:
        self.dimension = dimension

    def get_col_spec(self) -> str:
        return f"vector({self.dimension})"

    def bind_processor(self, dialect):
        def process(value):
            if value is None:
                return None
            if isinstance(value, str):  # 已是字面量文本，直接透传
                return value
            return vector_literal(value)

        return process

    def result_processor(self, dialect, coltype):
        def process(value):
            if value is None:
                return None
            inner = str(value).strip().strip("[]()")
            return [float(x) for x in inner.split(",") if x.strip()]

        return process
