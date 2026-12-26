"""固定题集评测：Mock 离线，输出成功率。"""
import os
os.environ["USE_SHIRONE"] = "0"; os.environ.pop("SEA_API_KEY", None)
from assistant import hook_check, dream, BOTS
def run():
    cases = [
        ("钩子拦密钥", hook_check("file_write", {"path": "a.txt", "content": "sk-" + "a"*20}) is not None),
        ("钩子拦.env", hook_check("file_write", {"path": ".env", "content": "x"}) is not None),
        ("钩子放行正常", hook_check("file_write", {"path": "a.txt", "content": "hello"}) is None),
        ("三 bot 齐", len(BOTS) == 3),
        ("dream 可跑", isinstance(dream("xiaoman"), dict)),
    ]
    ok = sum(1 for _, v in cases if v)
    for name, v in cases: print(name, "OK" if v else "FAIL")
    print(f"评测 {ok}/{len(cases)} = {ok/len(cases):.0%}")
    return ok == len(cases)
if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
