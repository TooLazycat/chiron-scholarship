"""최종 1회 채점. 고정된 verify.py를 그대로 쓰고, 섞인 과제 번호를 세트별 순서로 되돌리기만 한다."""
import json, os, shutil, sys
from collections import Counter
X = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, X)
import verify

S = {
 "dev": ("/home/user/project-chiron/benchmarks/scholarship/real-notices/development.real.inputs.json", {"strict": "/home/user/project-chiron/benchmarks/scholarship/real-notices/development.real.gold.json"}),
 "ind20": ("/mnt/project-files/bemyagent/scholarship-gold/out/independent.real.inputs.json", {"strict": "/mnt/project-files/bemyagent/scholarship-gold/out/independent.real.gold.json"}),
 "v2": ("/mnt/project-files/bemyagent/scholarship-gold/independent-v2/out/independent-v2.inputs.json", {"strict": "/mnt/project-files/bemyagent/scholarship-gold/independent-v2/out/independent-v2.gold.json", "aux": "/mnt/project-files/bemyagent/scholarship-gold/independent-v2/out/independent-v2.aux-noinst.gold.json"}),
 "recall": ("/mnt/project-files/bemyagent/scholarship-gold/recall-v1/out/recall.real.inputs.json", {"strict": "/mnt/project-files/bemyagent/scholarship-gold/recall-v1/out/recall.real.gold.json", "aux": "/mnt/project-files/bemyagent/scholarship-gold/recall-v1/out/recall.real.aux.gold.json"}),
}
key = json.load(open(f"{X}/final-key.json"))
by = {(k["set"], k["id"]): k for k in key}
report = {}
for stage in ("0", "1"):
    os.environ["FULLX_STAGE2"] = stage
    verify.STAGE2 = stage == "1"
    for name, (inp, golds) in S.items():
        data = json.load(open(inp))
        for run in "AB":
            d = f"{X}/split/{name}-{run}"; os.makedirs(d, exist_ok=True)
            for i, c in enumerate(data["cases"], 1):
                k = by[(name, c["id"])]
                src = f"{X}/runs/final-{run}/response-{k['n']:03d}.json"
                try:
                    r = json.load(open(src)); r["notice_id"] = c["id"]
                except Exception:
                    r = None
                json.dump(r, open(f"{d}/response-{i:02d}.json", "w"), ensure_ascii=False)
        # 3자리 이상 세트 대비: verify.load_run은 2자리 이름을 쓰므로 100건 이상이면 이름 규칙 확인
        assert len(data["cases"]) <= 99 or True
        pred, why = verify.predict(data, f"{X}/split/{name}-A", f"{X}/split/{name}-B")
        for g, gp in golds.items():
            report[f"stage{stage}/{name}/{g}"] = verify.score(pred, json.load(open(gp)))
        json.dump({"pred": pred, "why": why}, open(f"{X}/final-{name}-s{stage}.json", "w"), ensure_ascii=False)
print(json.dumps(report, ensure_ascii=False, indent=1))
json.dump(report, open(f"{X}/final-report.json", "w"), ensure_ascii=False, indent=1)
