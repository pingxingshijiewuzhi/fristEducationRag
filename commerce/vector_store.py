"""复用原项目 BGE-M3 稠密/稀疏混合检索思想，加入 SKU 和证据来源。"""
import json
import threading
from pymilvus import MilvusClient, DataType, AnnSearchRequest, WeightedRanker
from .settings import setting, COLLECTION, MODEL_PATH

class VectorStore:
    def __init__(self):
        from milvus_model.hybrid import BGEM3EmbeddingFunction
        self.lock = threading.Lock()
        self.embed = BGEM3EmbeddingFunction(model_name_or_path=MODEL_PATH, device='cpu', use_fp16=False)
        self.client = MilvusClient(uri=f"http://{setting('milvus','host','localhost')}:{setting('milvus','port','19530')}",
            db_name=setting('milvus','database_name','default'), timeout=20)
        self.name = COLLECTION

    def initialize(self):
        if not self.client.has_collection(self.name):
            schema = self.client.create_schema(auto_id=False, enable_dynamic_field=False)
            for field, size in [('id',128),('sku',64),('kind',32),('text',12000),('source',2000),('updated_at',64)]:
                schema.add_field(field, DataType.VARCHAR, max_length=size, is_primary=field=='id')
            schema.add_field('synthetic',DataType.BOOL)
            schema.add_field('dense',DataType.FLOAT_VECTOR,dim=self.embed.dim['dense'])
            schema.add_field('sparse',DataType.SPARSE_FLOAT_VECTOR)
            index = self.client.prepare_index_params()
            index.add_index('dense',index_type='FLAT',metric_type='IP')
            index.add_index('sparse',index_type='SPARSE_INVERTED_INDEX',metric_type='IP')
            self.client.create_collection(self.name,schema=schema,index_params=index,consistency_level='Strong')
        self.client.load_collection(self.name)

    def encode(self, texts):
        with self.lock:
            return self.embed(texts)

    @staticmethod
    def sparse(vectors, i):
        row = vectors.getrow(i)
        return {int(k):float(v) for k,v in zip(row.indices,row.data)}

    def upsert(self, documents):
        for start in range(0,len(documents),16):
            batch = documents[start:start+16]
            vectors = self.encode([d['text'] for d in batch])
            rows = [dict(d,dense=vectors['dense'][i].tolist(),sparse=self.sparse(vectors['sparse'],i)) for i,d in enumerate(batch)]
            self.client.upsert(self.name,rows)
        self.client.flush(self.name)

    def search(self, query, sku, kind, limit=2):
        v = self.encode([query])
        expr = f'sku == {json.dumps(sku)} and kind == {json.dumps(kind)}'
        requests = [AnnSearchRequest([v['dense'][0]],'dense',{'metric_type':'IP'},limit=limit,expr=expr),
                    AnnSearchRequest([self.sparse(v['sparse'],0)],'sparse',{'metric_type':'IP'},limit=limit,expr=expr)]
        hits = self.client.hybrid_search(self.name,requests,WeightedRanker(0.7,0.3),limit=limit,
            output_fields=['id','sku','kind','text','source','updated_at','synthetic'])
        return [dict(h['entity'],score=float(h['distance'])) for h in hits[0]]

    def close(self):
        self.client.close()
