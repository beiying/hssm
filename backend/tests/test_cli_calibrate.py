"""Knowledge-embedding 卡 B：阈值标定 CLI（calibrate-knowledge）。

对固定相关 / 无关查询跑 min_score=-1 的全量召回，打印分数分布辅助选定
KNOWLEDGE_MIN_SCORE；离线（conftest 钉 local_hash），不写库。
"""
import io
from contextlib import redirect_stdout

from app import cli

RELATED = ("总胆固醇升高的机制与血管健康", "尿酸排泄与饮水的关系", "低密度脂蛋白胆固醇的作用")
UNRELATED = ("量子纠缠与夸克碰撞实验", "股票市场波动与利率", "Python 异步编程与事件循环")


def test_calibrate_prints_score_distribution(capsys):
    rc = cli.main(["calibrate-knowledge", "--top-k", "3"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "embedding_provider=local_hash" in out
    assert "相关查询" in out and "无关查询" in out
    # 每条查询列出 top-k 原始分数（含被默认阈值滤掉的低分）
    assert "score=" in out
    # 汇总给出两侧极值，作为选阈值依据
    assert "相关最低" in out and "无关最高" in out


def test_calibrate_runs_without_writing(capsys):
    """标定只读：不改变任何文档向量空间（复核 ai-config 的 pending 口径不变）。"""
    from app.db.base import SessionLocal
    from app.services.admin_knowledge_service import pending_reembed_count

    with SessionLocal() as db:
        before = pending_reembed_count(db)
    with redirect_stdout(io.StringIO()):
        assert cli.main(["calibrate-knowledge", "--top-k", "2"]) == 0
    with SessionLocal() as db:
        assert pending_reembed_count(db) == before
