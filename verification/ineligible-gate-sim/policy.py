"""채택 규칙 시뮬레이션(엔진 코드는 바꾸지 않음). 엔진 evaluate_rule만 호출한다."""
import json,sys
from collections import Counter
sys.path.insert(0,"/home/user/chiron-main/src")
from chiron.eligibility import evaluate_rule, validate_rule

def leaves(t):
    if not isinstance(t,dict): return []
    if "kind" in t: return [t]
    return [x for c in t.get("conditions") or [] for x in leaves(c)]

def rule_of(rec):
    f=(rec["fields"].get("required_rule") or {}).get("value")
    if isinstance(f,str):
        try: f=json.loads(f)
        except ValueError: f=None
    return f if isinstance(f,dict) else None

def verified_extra(recA, recB, key, quote_ok):
    """두 실행이 같은 문장에서 같은 조건을 냈고, 원문 숫자가 인용에 있고, 엔진이 받는 종류인 required 조건."""
    def claims(r):
        p=(r["records"].get(key) or {}).get("proposal") or {}
        return {c["segment_id"]:c for c in p.get("claims",[])}
    a,b=claims(recA),claims(recB); out=[]
    for sid,c in a.items():
        if c.get("role")!="required" or sid not in b: continue
        bk={json.dumps(x,sort_keys=True,ensure_ascii=False) for x in leaves(b[sid]["rule"])}
        for l in leaves(c["rule"]):
            if l.get("kind")=="unparsed" or json.dumps(l,sort_keys=True,ensure_ascii=False) not in bk: continue
            try: validate_rule(l)
            except Exception: continue
            if quote_ok(l,c["quote"]): out.append(l)
    return out

def decide(rule, profile, has_exception, policy):
    if rule is None: return "NEEDS_VERIFICATION"
    r,_=evaluate_rule(rule,profile)
    if r=="unmet" and (policy=="P1" or not has_exception): return "INELIGIBLE"
    return "NEEDS_VERIFICATION"

def run(pred, gold, profiles, recA=None, recB=None, policy="P2", quote_ok=None):
    g={c["id"]:c for c in gold["cases"]}; conf=Counter(); per={}
    for k,rec in pred["records"].items():
        rule=rule_of(rec)
        if recA and recB:
            extra=verified_extra(recA,recB,k,quote_ok)
            have={json.dumps(x,sort_keys=True) for x in leaves(rule)} if rule else set()
            extra=[x for x in extra if json.dumps(x,sort_keys=True) not in have]
            if extra: rule={"operator":"all","conditions":([rule] if rule else [])+extra}
        exc=bool((rec["fields"].get("exception_conditions") or {}).get("value"))
        if recA and recB:
            ra=((recA["records"].get(k) or {}).get("proposal") or {}).get("claims",[])
            rb=((recB["records"].get(k) or {}).get("proposal") or {}).get("claims",[])
            exc = exc or any(c.get("role")=="exception" for c in ra+rb)
        for n,p in profiles.items():
            d=decide(rule,p,exc,policy); gd=g[k]["decisions"][n]; conf[(gd,d)]+=1
            per.setdefault(k,Counter())[(gd,d)]+=1
    acc=sum(v for (a,b),v in conf.items() if a==b); tot=sum(conf.values())
    fi=sum(v for (a,b),v in conf.items() if b=="INELIGIBLE" and a!="INELIGIBLE")
    fe=sum(v for (a,b),v in conf.items() if b=="ELIGIBLE" and a!="ELIGIBLE")
    return {"accuracy":f"{acc}/{tot}","false_ineligible":fi,"false_eligible":fe,"confusion":{f"{a}->{b}":v for (a,b),v in sorted(conf.items())},"per":per}
