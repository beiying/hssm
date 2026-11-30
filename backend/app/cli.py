"""运维小工具：创建用户 / 数据库连通检查 / 知识检索阈值标定。

用法：
  uv run python -m app.cli create-user --username alice --display-name 张医生 --password '...'
  uv run python -m app.cli check-db
  uv run python -m app.cli calibrate-knowledge [--top-k 10]
"""
import argparse
import sys

from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.base import SessionLocal
from app.models.user import User

# 阈值标定查询（Knowledge-embedding 卡 B）：按当前 embedding 跑全量召回（min_score=-1），
# 观察相关 / 无关查询的分数分布，取分隔点写入 .env KNOWLEDGE_MIN_SCORE
RELATED_QUERIES = (
    "总胆固醇升高的机制与血管健康",
    "低密度脂蛋白与高密度脂蛋白的作用差异",
    "尿酸排泄与饮水的关系",
    "空腹血糖升高与胰岛素抵抗",
    "肝功能转氨酶升高的常见原因",
)
UNRELATED_QUERIES = (
    "量子纠缠与夸克碰撞实验",
    "股票市场波动与利率政策",
    "Python 异步编程与事件循环",
    "明代家具的榫卯结构",
    "马拉松训练配速策略",
)


def check_db() -> int:
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
        count = len(db.scalars(select(User)).all())
    print(f"数据库连接正常，当前用户数：{count}")
    return 0


def create_user(args: argparse.Namespace) -> int:
    with SessionLocal() as db:
        exists = db.scalar(select(User).where(User.username == args.username))
        if exists is not None:
            print(f"用户 {args.username} 已存在，未做修改")
            return 1
        db.add(
            User(
                username=args.username,
                display_name=args.display_name or args.username,
                password_hash=hash_password(args.password),
                role=args.role,
            )
        )
        db.commit()
        print(f"用户 {args.username} 创建成功（角色：{args.role}）")
        return 0


def calibrate_knowledge(args: argparse.Namespace) -> int:
    """只读：对固定查询打印 top-k 原始分数（含被阈值滤掉的低分）与两侧极值。"""
    from app.knowledge.provider import get_embedding_provider
    from app.knowledge.search_service import search_chunks

    provider = get_embedding_provider()
    related_top: list[float] = []
    unrelated_top: list[float] = []
    print(f"embedding_provider={provider.name}  top_k={args.top_k}  （min_score=-1 全量召回，只读）")
    with SessionLocal() as db:
        for label, queries, tops in (
            ("相关查询", RELATED_QUERIES, related_top),
            ("无关查询", UNRELATED_QUERIES, unrelated_top),
        ):
            print(f"\n== {label} ==")
            for query in queries:
                hits = search_chunks(db, query, args.top_k, min_score=-1.0)
                tops.append(hits[0].score if hits else -1.0)
                scores = ", ".join(f"{h.score:.3f}" for h in hits) or "（无命中）"
                print(f"  {query}  →  score={scores}")
    print(
        f"\n汇总：相关最低 top1={min(related_top):.3f}  无关最高 top1={max(unrelated_top):.3f}"
        f"  → 建议取两侧之间的分隔点写入 KNOWLEDGE_MIN_SCORE（默认 0.1 按 local_hash 标定）"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hssm-cli")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check-db", help="检查数据库连通")

    p_user = sub.add_parser("create-user", help="创建登录用户")
    p_user.add_argument("--username", required=True)
    p_user.add_argument("--display-name", dest="display_name", default=None)
    p_user.add_argument("--password", required=True)
    p_user.add_argument(
        "--role",
        choices=["doctor", "health_manager", "admin"],
        default="doctor",
        help="admin=最小管理台管理员（D14 登记，无注册接口，仅此 CLI 创建）",
    )

    p_cal = sub.add_parser(
        "calibrate-knowledge", help="知识检索阈值标定（只读；按当前 embedding 打印分数分布）"
    )
    p_cal.add_argument("--top-k", dest="top_k", type=int, default=10)

    args = parser.parse_args(argv)
    if args.command == "check-db":
        return check_db()
    if args.command == "create-user":
        return create_user(args)
    if args.command == "calibrate-knowledge":
        return calibrate_knowledge(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
