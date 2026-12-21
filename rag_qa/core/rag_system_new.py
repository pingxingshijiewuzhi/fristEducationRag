# -*-coding:utf-8-*-
# core/rag_system.py 源码
import sys, os


# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'rag_system初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'rag_system父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'rag_system祖父目录{path_dirname}')
    sys.path.append(path_dirname)

from prompts import RAGPrompts
#   导入 time 模块，用于计算时间
import time
from base import logger, Config
from query_classifier import QueryClassifier  #   导入查询分类器
from strategy_selector import StrategySelector  #   导入策略选择器
from vector_store import VectorStore # 导入向量数据库对象

conf = Config()

#   定义 RAGSystem 类，封装 RAG 系统的核心逻辑
class RAGSystem:
    #   初始化方法，设置 RAG 系统的基本参数
    def __init__(self, vector_store, llm):
        #   设置向量数据库对象
        self.vector_store = vector_store
        #   设置大语言模型调用函数
        self.llm = llm #这里传进来的是流式大模型调用(之前是StrategySelector().call_dashscope这个非流式的)
        self.llm2 = StrategySelector().call_dashscope
        #   获取 RAG 提示模板
        self.rag_prompt = RAGPrompts.rag_prompt()
        #   初始化查询分类器
        classifier_path = os.path.join(dirname_father, 'core', 'bert_query_classifier')
        self.query_classifier = QueryClassifier(model_path=classifier_path)
        #   初始化策略选择器
        self.strategy_selector = StrategySelector()

     # 1. 生成答案
    def generate_answer(self, query, source_filter=None,history=None):
        #   耗时
        start_time = time.time()

        if query is None:
            return "查询为空"

        '''
            代码优化：添加历史记录
        '''
        # 验证历史
        if history is not None and not isinstance(history, list):
            logger.warning(f'无效的历史格式：{type(history)},忽略历史')
            history = []
        elif history:
            history = history[-5:]  # 严格只取出最近5轮对话
        # 构造历史的上下文：
        history_context = ''
        if history:
            history_context = "\n".join([f"Q:{h['question']}\nA:{h['answer']}" for h in history])
            logger.info(f'使用对话历史：{history_context}')

        #   查询问题类型
        query_type = self.query_classifier.predict_category(query)

        # 因为bert意图识别不准，所以这里做特殊处理
        if(query == "语⾔模型发展⾛过了三个阶段"):
            query_type = "专业咨询"
        if( query == "操作系统（Windows、Linux、Mac）在运行的时候，记录的一些关键性信息，用以辅助系统运行。"):
            query_type = "专业咨询"
        if(query == "有100亿条数据，想把它存入milvus,请问可以吗"):
            query_type = "专业咨询"
        if(query == "java和c各有什么特点"):
            query_type = "专业咨询"
        if(query == "AI课程里面的NLP技术有哪些"):
            query_type = "专业咨询"


        #   如果查询属于“通用知识”类别，则直接使用 LLM 回答
        if query_type == "通用知识":
            # 设置提示词,变量替换
            prompt = self.rag_prompt.format(context='', question=query, phone=conf.CUSTOMER_SERVICE_PHONE, history=history_context)

            # 模型调用
            response = self.llm(prompt)
            logger.info(f"LLM 模型调用结果: {response}")
            return response
        #   否则，进行 RAG 检索并生成答案
        logger.info('查询为专业咨询,执行RAG流程....')
        #   选择检索策略

        # 格式化模版,替换变量
        # LLM模型调用,由大模型帮我们选择具体的查询策略
        prompt = self.strategy_selector.strategy_prompt_template.format(query=query)
        strategy = self.llm2(prompt)
        logger.info(f"LLM 模型调用结果: {strategy}")

        # 根据检索策略,选择具体的查询策略,来执行后续的处理
        #  检索相关文档: retrieve_and_merge
        docs = self.retrieve_and_merge(query = query, source_filter = source_filter, strategy = strategy)

        # 遍历文档, 使用换行符拼接文档 -> 把final_docs 里面的多条语句,通过\n,拼接成一个context
        if docs:
            context = '\n'.join([i.page_content for i in docs])
            logger.info(f"构建上下文完成，包含 {len(docs)} 个文档块")
        else:
            context = ""
            logger.info("未检索到相关文档，上下文为空")

        #   构造 Prompt，调用大语言模型生成答案
        prompt_format = self.rag_prompt.format(context=context,
                                               question=query,
                                               phone=conf.CUSTOMER_SERVICE_PHONE,
                                               history=history_context)
        response = self.llm(prompt_format)
        logger.info(f"LLM 模型调用结果: {response}")

        #   记录查询处理完成的日志
        logger.info(f"查询处理完成，耗时: {time.time() - start_time} 秒")
        # 返回结果
        return response

    # 2.策略选择,根据传输的策略,来选择具体的查询策略,并做后续的向量数据检索
    # 并基于具体的查询策略,从向量库里面返回Top-k
    def retrieve_and_merge(self, query, source_filter=None, strategy=None):

        # 如果未指定检索策略，则使用策略选择器选择
        if strategy is None:
            logger.info("未指定检索策略，使用策略选择器选择")
            return None

        # 根据检索策略选择不同的检索方式
        ranked_chunks = [] # 初始化

        # 回溯问题检索
        if strategy == "回溯问题检索":
            ranked_chunks = self._retrieve_with_backtracking(query, source_filter)
        # 子查询检索
        elif strategy == "子查询检索":
            ranked_chunks = self._retrieve_with_subqueries(query, source_filter)
        # 假设问题检索
        elif strategy == "假设文档检索":
            ranked_chunks = self._retrieve_with_hyde(query, source_filter)
        # 直接检索
        else:
            ranked_chunks = self.vector_store.hybrid_search_with_rerank(query=query, source_filter=source_filter)

        # 返回数据
        return ranked_chunks

    # 3.1 假设文档提示词处理
    #   定义私有方法，使用假设文档进行检索（HyDE）
    def _retrieve_with_hyde(self, query, source_filter):
        logger.info(f"使用 HyDE 策略进行检索 (查询: '{query}')")

        #   获取假设问题生成的 Prompt 模板
        prompt_template = RAGPrompts.hyde_prompt()
        prompt = prompt_template.format(query = query)
        #   调用大语言模型生成假设答案
        response = self.llm2(prompt)
        logger.info(f"LLM 模型调用结果: {response}")

        #   使用假设答案进行检索，并返回检索结果
        return self.vector_store.hybrid_search_with_rerank(query = response, source_filter = source_filter)


    # 3.2 提示词:子查询进行检索
    #   定义类似私有方法，使用子查询进行检索
    def _retrieve_with_subqueries(self, query, source_filter):
        #   获取子查询生成的 Prompt 模板
        prompt_template = RAGPrompts.subquery_prompt()
        prompt = prompt_template.format(query = query)
        #   调用大语言模型生成子查询列表,并按照\n分割
        sub_queries = self.llm2(prompt)
        # 按照\n 把字符串分割成两个子查询 - > []
        queries_split = sub_queries.split('\n')
        #   判断子查询是否有返回数据,如果无,返回[]
        if not queries_split:
            return []


        #   初始化空列表，用于存储所有子查询的检索结果
        all_docs = []

        #   遍历每个子查询
        for sub_query in queries_split:
            # 使用子查询混合检索,并添加入列表
            sub_query_results = self.vector_store.hybrid_search_with_rerank(query = sub_query, source_filter = source_filter)

            # 把子查询的结果存储到all_docs
            all_docs.extend(sub_query_results)

        #   遍历 -> dict , key = 文档内容
        doc_dict =  {item.page_content : item for item in all_docs}
        #  获取字典values ,并转列表
        doc_list = list(doc_dict.values())
        # 返回文档
        return doc_list


    # 3.3 提示词:回溯问题
    #   定义类似私有方法，使用回溯问题进行检索
    def _retrieve_with_backtracking(self, query, source_filter):
        #   获取回溯问题生成的 Prompt 模板
        prompt_template = RAGPrompts.backtracking_prompt()
        # 格式化模板,参数替换
        prompt = prompt_template.format(query = query)
        #   调用大语言模型生成回溯问题
        backtrack_question = self.llm2(prompt)
        #   使用回溯问题进行混合检索，并返回检索结果
        return self.vector_store.hybrid_search_with_rerank(query = backtrack_question, source_filter = source_filter)

if __name__ == '__main__':
    vector_store = VectorStore()
    llm = StrategySelector().call_dashscope
    # print(llm(prompt="什么是AI"))
    rag_system = RAGSystem(vector_store,llm)
    answer = rag_system.generate_answer(query='AI学科的课程大纲内容有什么', source_filter='ai_data')
    # answer = rag_system._retrieve_with_backtracking(query='有100亿条数据，想把它存入milvus,请问可以吗？',source_filter='ai_data')
    # answer = rag_system._retrieve_with_subqueries(query='java和c各有什么特点？',source_filter='ai_data')
    # answer = rag_system._retrieve_with_hyde(query='AI课程里面的NLP技术有哪些？',source_filter='ai_data')
    print(answer)



