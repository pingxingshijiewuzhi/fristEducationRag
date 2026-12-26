"""真实 MySQL + Milvus + BGE-M3 冒烟测试，结果保存到 docs/smoke-results.json。"""
import json
from datetime import datetime,timezone
from fastapi.testclient import TestClient
from app import app
from commerce.settings import ROOT

def main():
    cases=[('预算3000元，家里养猫，希望少打理','recommend'),
           ('对比B2和C3，预算3000元','compare'),
           ('自动集尘和自动洗拖布有什么区别','faq'),
           ('预算500元以内','no_match')]
    results=[]
    with TestClient(app) as client:
        assert client.get('/').status_code==200
        products=client.get('/api/products')
        assert products.status_code==200
        for query,route in cases:
            response=client.post('/api/query',json={'query':query})
            assert response.status_code==200,response.text
            result=response.json()
            assert result['route']==route,result
            if route=='recommend':
                assert result['products'][0]['sku']=='SW-B2'
                assert all(p['price']<=3000 and p['stock']>0 for p in result['products'])
            if route=='compare':
                for sku in ['SW-B2','SW-C3']:
                    assert any(e['sku']==sku and e['kind']=='review' for e in result['evidence'])
            results.append(dict(query=query,**result))
            print(route,result.get('generation','direct'),len(result['evidence']))
        assert client.post('/api/query',json={'query':'   '}).status_code==422
        assert client.post('/api/query',json={'query':'对比','product_ids':['bad']}).status_code==422
    (ROOT/'docs').mkdir(exist_ok=True)
    (ROOT/'docs/smoke-results.json').write_text(json.dumps(dict(tested_at=datetime.now(timezone.utc).isoformat(),results=results),ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__': main()
