"""
修复已追踪UP主状态 — 从 init_db 的锁定列表重新标记追踪状态
同时检查现有UP主数据情况
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.database.init_db import LOCKED_UP_OWNERS, lock_tracked_owners
from src.database.models import get_session, UpOwner
from src.database.repository import list_all_owners

if __name__ == "__main__":
    # 先检查当前状态
    owners = list_all_owners()
    tracked = [o for o in owners if o.is_tracked]
    print(f"当前UP主总数: {len(owners)}")
    print(f"追踪中: {len(tracked)}")
    for o in tracked:
        print(f"  🟢 {o.name} (mid={o.mid}, tier={o.tier}, 粉丝={o.follower_count})")
    print()

    # 执行锁定
    lock_tracked_owners()
    print("✅ lock_tracked_owners() 执行完毕")

    # 确认结果
    owners = list_all_owners()
    tracked = [o for o in owners if o.is_tracked]
    print(f"现在追踪中: {len(tracked)}")
    for o in tracked:
        print(f"  🟢 {o.name} (mid={o.mid}, tier={o.tier}, 粉丝={o.follower_count})")

    # 显示未追踪的
    untracked = [o for o in owners if not o.is_tracked]
    if untracked:
        print(f"\n未追踪: {len(untracked)}")
        for o in untracked:
            print(f"  ⚪ {o.name} (mid={o.mid}, 粉丝={o.follower_count})")
