"""从已脱敏的行为日志挖掘高频问句，只生成待审核候选。"""
import argparse
import json
from collections import Counter
from pathlib import Path
from .ingest import clean
from .repository import normalize

def mine(rows, minimum=3):
    counts=Counter()
    examples={}
    for row in rows:
        if row.get('approved') is not True: continue
        text=clean(row.get('query',''))
        key=normalize(text)
        if not key: continue
        counts[key]+=1
        examples[key]=text
    return [dict(question=examples[k],count=n,status='needs_human_review')
            for k,n in counts.most_common() if n>=minimum]

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('path'); args=parser.parse_args()
    rows=[json.loads(line) for line in Path(args.path).read_text(encoding='utf-8').splitlines() if line.strip()]
    print(json.dumps(mine(rows),ensure_ascii=False,indent=2))
