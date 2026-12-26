"""启动：python app.py，或 python -m uvicorn app:app --port 8005。"""
from contextlib import asynccontextmanager
from threading import Lock
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from commerce.repository import Repository
from commerce.service import ShoppingAssistant
from commerce.settings import ROOT, setting

@asynccontextmanager
async def lifespan(app):
    yield
    if getattr(app.state,'assistant',None):
        app.state.assistant.store.close()

app=FastAPI(title='电商导购与商品对比 RAG',lifespan=lifespan)
lock=Lock()

class QueryRequest(BaseModel):
    query: str=Field(min_length=1,max_length=1500)
    product_ids: list[str]=Field(default_factory=list,max_length=3)
    budget: float | None=Field(default=None,gt=0,le=1000000)
    preferences: list[str]=Field(default_factory=list,max_length=10)

def assistant():
    with lock:
        if not getattr(app.state,'assistant',None):
            from commerce.vector_store import VectorStore
            store=VectorStore()
            store.initialize()
            app.state.assistant=ShoppingAssistant(Repository(),store,use_llm=setting('commerce','use_llm','true').lower()=='true')
        return app.state.assistant

@app.get('/')
def index():
    return FileResponse(ROOT/'static/index.html')

@app.get('/health')
def health():
    return {'status':'alive','note':'进程存活；依赖由 /api/products 和查询验证'}

@app.get('/api/products')
def products():
    try: return Repository().products()
    except Exception as exc: raise HTTPException(503,'商品库不可用，请检查配置并运行 python -m commerce.seed') from exc

@app.post('/api/query')
def query(body: QueryRequest):
    if not body.query.strip(): raise HTTPException(422,'问题不能为空')
    try:
        return assistant().query(body.query,body.product_ids,body.budget,body.preferences)
    except ValueError as exc: raise HTTPException(422,str(exc)) from exc
    except Exception as exc: raise HTTPException(503,'检索服务暂不可用，请检查数据库、模型及入库状态。') from exc


if __name__ == '__main__':
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description='启动电商导购与商品对比 RAG 服务')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8005)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)
