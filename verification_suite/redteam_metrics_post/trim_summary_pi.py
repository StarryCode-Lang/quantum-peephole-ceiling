import json
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[0]
jp = OUT_DIR / "data_metrics_redteam_post.json"
mp = OUT_DIR / "REDTEAM_POST_REPORT.md"
d = json.loads(jp.read_text(encoding="utf-8"))
old_s = d["summary_for_pi"]
new_s = (
    "终审冻结版（independent_equiv sha256=0a451667…）判 sound_with_caveats，integrity 组件通过。旧 FF_POST_1 的 1e-11 稠密回退已彻底删除，"
    "全部微扰探针（5e-11..1e-15、cp）均弃权 None。改造途中 17:21 版曾被我们独立抓到 cx/cy 张量序 bug（mpmath 证实 √2 残差假阳性），"
    "17:40 版已修复并经闭环验证：纯 Clifford 随机 2,400 对×双模态 4,800 次比较 FP=0/FN=0，n=11/12/16 对照 60/60，混合非 Clifford 与 measure/reset 全弃权。"
    "r5=25.6x（N=256）符号域抽检通过、JSON 哈希未变，pytest 16 全绿。口径 caveats 不变：官方 G=11.09x、4轴>=10x，对称 r4=3.16–4.25x 时 G≈6.55–7.57x、仅3轴>=10x，r2/r3 远不足 10x。"
)
assert len(new_s) <= 500, len(new_s)
d["summary_for_pi"] = new_s
d["summary_for_pi_char_count"] = len(new_s)
jp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
md = mp.read_text(encoding="utf-8")
assert old_s in md
md = md.replace(old_s, new_s)
mp.write_text(md, encoding="utf-8")
print("trimmed summary len:", len(new_s))
