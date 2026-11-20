"""运维小工具：创建用户 / 数据库连通检查。

用法：
  uv run python -m app.cli create-user --username alice --display-name 张医生 --password '...'
  uv run python -m app.cli check-db
"""
import argparse
import sys

from sqlalchemy import select, text

from app.core.security import hash_password
from app.db.base import SessionLocal
from app.models.user import User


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

    args = parser.parse_args(argv)
    if args.command == "check-db":
        return check_db()
    if args.command == "create-user":
        return create_user(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
