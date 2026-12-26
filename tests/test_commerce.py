import copy
import unittest
from commerce.seed import dataset
from commerce.service import ShoppingAssistant, parse_budget
from commerce.ingest import normalize_review
from commerce.faq_candidates import mine

class Repo:
    def products(self): return copy.deepcopy(dataset()[0])
    def faq(self,q):
        return next((f for f in dataset()[2] if q==f['question']),None)

class Store:
    def __init__(self): self.calls=[]
    def search(self,q,sku,kind,limit=2):
        self.calls.append((sku,kind))
        return [copy.deepcopy(d) for d in dataset()[1] if d['sku']==sku and d['kind']==kind][:limit]

class ShoppingTests(unittest.TestCase):
    def setUp(self):
        self.store=Store(); self.bot=ShoppingAssistant(Repo(),self.store,use_llm=False)
    def test_budget_stock_and_pet_preference(self):
        r=self.bot.query('预算3000元，家里养猫，请推荐并比较')
        self.assertEqual(r['products'][0]['sku'],'SW-B2')
        self.assertTrue(all(p['price']<=3000 and p['stock']>0 for p in r['products']))
    def test_compare_balanced_evidence_and_over_budget(self):
        r=self.bot.query('B2和C3对比，预算3000')
        self.assertEqual(r['route'],'compare')
        self.assertEqual({e['sku'] for e in r['evidence']},{'SW-B2','SW-C3','GLOBAL'})
        self.assertTrue(r['products'][1]['over_budget'])
    def test_explicit_missing_stock_is_visible(self):
        r=self.bot.query('A1和D4对比')
        self.assertEqual(r['products'][1]['stock'],0)
    def test_no_match(self): self.assertEqual(self.bot.query('预算500以内')['route'],'no_match')
    def test_unknown_sku(self):
        with self.assertRaises(ValueError): self.bot.query('对比',['bad'])
    def test_clarify(self): self.assertEqual(self.bot.query('这两款哪个好')['route'],'clarify')
    def test_faq_avoids_vector_search(self):
        self.assertEqual(self.bot.query('自动集尘和自动洗拖布有什么区别')['route'],'faq')
        self.assertEqual(self.store.calls,[])
    def test_numeric_budget(self):
        self.assertEqual(parse_budget('预算3千'),3000)
        self.assertEqual(parse_budget('2500元以内'),2500)
    def test_review_privacy_stable_id(self):
        row=dict(consent=True,approved=True,sku='SW-B2',review_id='1',source='fixture://export',
                 text='家里猫毛清理方便，联系13812345678',updated_at='2026-12-24',synthetic=True)
        a=normalize_review(row,{'SW-B2'})
        self.assertNotIn('13812345678',a['text'])
        row['text']='更新后的评价，集尘声音较大'
        self.assertEqual(a['id'],normalize_review(row,{'SW-B2'})['id'])
        row['approved']=False
        with self.assertRaises(ValueError): normalize_review(row,{'SW-B2'})
    def test_faq_mining_does_not_publish_answers(self):
        result=mine([dict(query='吸力大一定好吗？',approved=True)]*3)
        self.assertEqual(result[0]['count'],3)
        self.assertNotIn('answer',result[0])

if __name__=='__main__': unittest.main()
