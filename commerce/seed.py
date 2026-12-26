"""可复现的虚构样本；不冒充真实品牌、评价或实时商城报价。"""
import json
from .settings import ROOT

def dataset():
    products = [
        dict(sku='SW-A1',name='清禾 A1',price=1599,stock=20,noise_db=62, suction_pa=4000,
             mop='基础拖布',dock='手动清理尘盒',height_cm=9.5,tags=['小户型','预算有限'],
             description='适合小户型日常浮尘清洁，基础拖布需要手动清洗，不支持自动集尘。'),
        dict(sku='SW-B2',name='清禾 B2',price=2499,stock=12,noise_db=58,suction_pa=6000,
             mop='旋转双拖布',dock='自动集尘',height_cm=9.8,tags=['养猫','毛发','省心'],
             description='配备防缠绕滚刷与自动集尘，适合宠物家庭；拖布仍需手动清洗。'),
        dict(sku='SW-C3',name='清禾 C3',price=3299,stock=8,noise_db=55,suction_pa=7000,
             mop='旋转双拖布',dock='自动集尘和洗拖布',height_cm=10.2,tags=['大户型','省心','安静'],
             description='支持自动清洗拖布及自动集尘，基站体积较大；需检查安装位置与家具底部高度。'),
        dict(sku='SW-D4',name='清禾 D4',price=1999,stock=0,noise_db=60,suction_pa=5000,
             mop='基础拖布',dock='自动集尘',height_cm=9.7,tags=['毛发'],
             description='自动集尘入门款，当前样例库存为零。')]
    reviews = {
        'SW-A1':['小房间打扫浮尘够用，价格合适。','长头发会缠滚刷，要经常手动清理。','夜间运行声音明显，拖布需要自己洗。'],
        'SW-B2':['家里两只猫，毛发清理比以前方便，偶尔仍需要清滚刷。','集尘时声音较大，建议白天运行。','不用每天倒尘盒了，但洗拖布还是费事。'],
        'SW-C3':['自动洗拖布省时间，大客厅用着方便。','基站占地方，买前要量好尺寸。','普通清扫较安静，集尘时还是能听到声音。'],
        'SW-D4':['自动集尘比较方便。','地毯上有时需要再清扫一遍。']}
    documents=[]
    for p in products:
        p['synthetic']=True
        p['source']=f"fixture://catalog/{p['sku']}"
        documents.append(dict(id=p['sku']+'-manual',sku=p['sku'],kind='manual',
            text=p['name']+'：'+p['description']+f" 吸力{p['suction_pa']}Pa，标准模式实验条件噪声{p['noise_db']}dB；不同环境不可直接推断实际噪声。",
            source=p['source'],updated_at='2026-12-24',synthetic=True))
        for i,text in enumerate(reviews[p['sku']]):
            documents.append(dict(id=f"{p['sku']}-review-{i}",sku=p['sku'],kind='review',
                text=p['name']+'，构造评价：'+text, source=f"fixture://reviews/{p['sku']}/{i}",
                updated_at='2026-12-24',synthetic=True))
    documents.append(dict(id='guide-01',sku='GLOBAL',kind='guide',text='选购扫地机器人应综合预算、宠物毛发、拖布维护、基站位置、家具高度。吸力数值不能单独代表实际清洁效果。评价是个人体验，少量样本不能推出好评率。',source='fixture://guides/buying',updated_at='2026-12-24',synthetic=True))
    faqs=[dict(id='faq-01',question='自动集尘和自动洗拖布有什么区别',aliases=['自动洗拖布与自动集尘的区别是什么'],answer='自动集尘处理尘盒里的垃圾；自动洗拖布清洗拖布。两者是不同功能，购买时分别核对商品参数。',source='fixture://guides/functions'),
          dict(id='faq-02',question='吸力越大就一定扫得越干净吗',aliases=['吸力大一定好吗'],answer='不一定。清洁效果还与滚刷结构、路线规划和地面环境有关，不能只按吸力数值选择。',source='fixture://guides/suction'),
          dict(id='faq-03',question='购买前需要测量哪些尺寸',aliases=['买扫地机器人要量什么'],answer='测量家具底部净高、基站摆放空间和进出通道，并根据所选型号说明书核对要求。',source='fixture://guides/size')]
    return products,documents,faqs

def main():
    from .repository import Repository
    from .vector_store import VectorStore
    products,documents,faqs=dataset()
    directory=ROOT/'data'
    directory.mkdir(exist_ok=True)
    (directory/'demo.json').write_text(json.dumps(dict(products=products,documents=documents,faqs=faqs),ensure_ascii=False,indent=2),encoding='utf-8')
    Repository().initialize(products,faqs)
    store=VectorStore()
    try:
        store.initialize()
        store.upsert(documents)
        print(json.dumps(dict(products=len(products),documents=len(documents),faqs=len(faqs),collection=store.name)))
    finally:
        store.close()

if __name__=='__main__':
    main()
