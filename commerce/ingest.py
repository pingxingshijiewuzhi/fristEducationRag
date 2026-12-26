"""将授权网站导出/评价库 CDC 的统一 JSONL 记录清洗为 Milvus 文档。"""
import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

def clean(text):
    text=re.sub(r'<[^>]+>',' ',text)
    text=re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)','[手机号已移除]',text)
    text=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','[邮箱已移除]',text)
    return ' '.join(text.split())

def normalize_review(row, valid_skus):
    if row.get('consent') is not True or row.get('approved') is not True:
        raise ValueError('评价必须已获采集授权并经过隐私/内容审核')
    if row.get('sku') not in valid_skus: raise ValueError('未知 SKU，禁止混入其他型号评价')
    for key in ['source','review_id','updated_at','text']:
        if not isinstance(row.get(key),str) or not row[key].strip(): raise ValueError('缺少字段：'+key)
    datetime.fromisoformat(row['updated_at'].replace('Z','+00:00'))
    if type(row.get('synthetic')) is not bool: raise ValueError('必须明确 synthetic=true/false')
    text=clean(row['text'])
    if len(text)<8: raise ValueError('评价内容太短')
    if len(text.encode('utf-8'))>10000: raise ValueError('评价过长，请先按语义分块')
    identity=row['source']+'|'+row['review_id']
    return dict(id='review-'+hashlib.sha256(identity.encode()).hexdigest(),sku=row['sku'],kind='review',
                text=text,source=row['source'],updated_at=row['updated_at'],synthetic=row['synthetic'])

def read_reviews(path,valid_skus):
    documents={}
    for line_number,line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(),1):
        if not line.strip(): continue
        try:
            d=normalize_review(json.loads(line),valid_skus)
            documents[d['id']]=d
        except (ValueError,TypeError) as exc: raise ValueError(f'第 {line_number} 行：{exc}') from exc
    return list(documents.values())

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('path')
    parser.add_argument('--apply',action='store_true',help='实际写入 Milvus；默认只预览计数')
    args=parser.parse_args()
    from .repository import Repository
    docs=read_reviews(args.path,{p['sku'] for p in Repository().products()})
    print(f'校验通过：{len(docs)} 条已审核评价')
    if args.apply:
        from .vector_store import VectorStore
        store=VectorStore()
        try:
            store.initialize()
            store.upsert(docs)
        finally: store.close()

if __name__=='__main__': main()
