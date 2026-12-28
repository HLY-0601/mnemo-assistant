"""固定题集评测（18 题）：Mock 离线，临时数据目录，不花钱不污染真实记忆。
python evals.py
"""
import os, sys, tempfile, zipfile
os.environ["USE_SHIRONE"] = "0"; os.environ.pop("SEA_API_KEY", None)
os.environ["MNEMO_RETRY_BASE"] = "0"
_tmp = tempfile.mkdtemp()
os.environ["MNEMO_DATA_DIR"] = _tmp
os.environ["MNEMO_SKILLS_DIR"] = os.path.join(_tmp, "skills")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assistant
from assistant import (Assistant, ApprovalGate, BOTS, RunBudget, circuit_check,
                       circuit_record, circuit_reset, compile_doc, delegate_many,
                       dream, evaluate_skill, hook_check, judge_outcome,
                       recover_checkpoints, retry_with_backoff, save_checkpoint)


def run():
    xm = Assistant("xiaoman", approve_fn=lambda t, a: False)
    gc = Assistant("gongcheng", approve_fn=lambda t, a: False)
    xm.remember("用户现在改喝美式咖啡", kind="preference", conflict_key="drink")
    old = xm.remember("用户以前喝薄红茶", kind="preference", conflict_key="drink2")
    new = xm.remember("用户现在喝美式不加糖", kind="preference", conflict_key="drink2")
    docx = os.path.join(_tmp, "评测.docx")
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml",
                   '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body><w:p><w:r><w:t>评测文档紫藤</w:t></w:r></w:p></w:body></w:document>')
    budget = RunBudget(max_tool_calls=1, token_budget=10 ** 9)
    budget.charge_tool("calculator", "4")
    circuit_reset()
    for _ in range(3):
        circuit_record("calculator", success=False)
    tries = [0]
    def flaky():
        tries[0] += 1
        return "[搜索失败] 503" if tries[0] < 2 else "ok"
    save_checkpoint("bianji", "中断任务", stage="running")
    assistant._ctx.bot = "xiaoman"
    assistant._ctx.gate = ApprovalGate(lambda t, a: False)
    cases = [
        ("钩子拦密钥", hook_check("file_write", {"path": "a.txt", "content": "sk-" + "a" * 20}) is not None),
        ("钩子拦.env", hook_check("file_write", {"path": ".env", "content": "x"}) is not None),
        ("钩子放行正常", hook_check("file_write", {"path": "a.txt", "content": "hello"}) is None),
        ("三 bot 齐", len(BOTS) == 3),
        ("dream 可跑", isinstance(dream("xiaoman"), dict)),
        ("记忆隔离", bool(xm.memory.recall("美式咖啡")) and not gc.memory.recall("美式咖啡")),
        ("先查再答前缀", "必须先调用 memory_search" in xm.build_task("我爱喝什么")),
        ("冲突 superseded 标记", old.status == "superseded" and new.supersedes == old.id),
        ("召回只给 current", not any("薄红茶" in r.item.text
                                     for r in xm.memory.recall("用户喝什么饮料"))),
        ("记忆拒绝密钥", _rejects_secret(xm)),
        ("预算上限熔断", budget.check_tool("calculator") is not None),
        ("连续失败熔断", circuit_check("calculator") is not None),
        ("退避重试成功", retry_with_backoff(flaky, attempts=3, sleep=lambda _: None) == "ok"),
        ("技能判定记账", evaluate_skill("评测技能", "答案 42", "42") is True
         and assistant._load_stats()["评测技能"]["ok"] == 1),
        ("预期比对防误判", judge_outcome("答案 420", "42") is False),
        ("并行派活回报", "工程师 回报" in delegate_many([{"bot": "gongcheng", "task": "你好"}])),
        ("docx 编译召回", "已编译" in compile_doc(docx, bot="xiaoman")
         and bool(xm.memory.recall("评测文档紫藤"))),
        ("断点恢复标记", [c["bot"] for c in recover_checkpoints()] == ["bianji"]),
    ]
    ok = sum(1 for _, v in cases if v)
    for name, v in cases:
        print(name, "OK" if v else "FAIL")
    print(f"评测 {ok}/{len(cases)} = {ok / len(cases):.0%}")
    return ok == len(cases)


def _rejects_secret(bot):
    try:
        bot.memory.remember("token sk-" + "b" * 20, kind="note", source="user")
        return False
    except ValueError:
        return True


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
