# -*-coding:utf-8-*-
# 导入pandas库，用于数据处理和保存CSV文件
import pandas as pd

import sys, os,json

# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'rag_assesment初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'rag_assesment父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'rag_assesment祖父目录{path_dirname}')
    sys.path.append(path_dirname)

# 导入ragas库的evaluate函数，用于执行RAG评估
from ragas import evaluate
# 导入ragas的评估指标，包括忠实度、答案相关性、上下文相关性和上下文召回率
from ragas.metrics import (
    faithfulness,
    answer_relevancy,
    context_precision,
    context_recall
)
# 导入datasets库的Dataset类，用于构建RAGAS所需的数据格式
# datasets>=4
from datasets import Dataset
# 导入langchain_openai的嵌入模型和聊天模型，用于评估时的语义计算和推理
from langchain_openai import OpenAIEmbeddings, ChatOpenAI
# 导入langchain_community的Ollama聊天模型和嵌入模型，用于本地模型调用
# from langchain_community.chat_models import ChatOllama
# from langchain_community.embeddings import OllamaEmbeddings

from langchain_community.embeddings import OllamaEmbeddings,DashScopeEmbeddings

from base import logger, Config

# 1. 加载生成的数据集,转json
with open('rag_evaluate_data.json', 'r', encoding='utf-8') as f:
    data = json.load(f)
# 2. 转换为RAGAS格式 {question,contexts,answer,ground_truth}
ragas_dict  ={
    "question": [i['question'] for i in data],
    "contexts": [i['context'] for i in data],
    "answer": [i['answer'] for i in data],
    "ground_truth": [i['ground_truth'] for i in data],
}
# print(ragas_dict)
# 3. 将字典转换为RAGAS所需的Dataset对象
dataset = Dataset.from_dict(ragas_dict)
# print(dataset)

# 3. 配置RAGAS评估环境
# 3.1 基于远程大模型
# 初始化ChatOpenAI模型
llm = ChatOpenAI(model=Config().LLM_MODEL, api_key = Config().DASHSCOPE_API_KEY,base_url = Config().DASHSCOPE_BASE_URL)
embeddings = DashScopeEmbeddings(model="text-embedding-v1",dashscope_api_key=Config().DASHSCOPE_API_KEY)

# 3.2 基于本地大模型
# 初始化ChatOllama模型
# llm = ChatOllama(model="qwen2.5:7b", base_url='http://localhost:11434')
# embeddings = OllamaEmbeddings(model="qwen2.5:7b",base_url='http://localhost:11434' )

# 3.3 基于DeepSeek大模型
# DeepSeek 提供 OpenAI 兼容的对话接口，复用 ChatOpenAI 即可
# 注意：DeepSeek 目前没有 embedding 接口，所以 llm 用 DeepSeek，
# embeddings 继续使用 DashScope（或改用本地 Ollama 的嵌入模型）
# llm = ChatOpenAI(model=Config().DEEPSEEK_MODEL,
#                  api_key=Config().DEEPSEEK_API_KEY,
#                  base_url=Config().DEEPSEEK_BASE_URL)
# embeddings = DashScopeEmbeddings(model="text-embedding-v1",
#                                  dashscope_api_key=Config().DASHSCOPE_API_KEY)
# 若没有可用的 DashScope key，可改用本地 Ollama 嵌入模型（需先启动 ollama serve 并 pull 对应模型）：
# embeddings = OllamaEmbeddings(model="qwen2.5:7b", base_url='http://localhost:11434')

# 4. 执行评估
# 调用evaluate函数，传入数据集、评估指标、LLM模型和嵌入模型
# evaluate(dataset,metrics,llm,embeddings)
eva_res =  evaluate(
    dataset = dataset,
    metrics= [
        faithfulness, #忠实度
        answer_relevancy, # 答案相关性
        context_precision, # 上下文相关性
        context_recall # 上下文召回率
    ],
    llm= llm,
    embeddings= embeddings
)

# 5. 打印评估结果
print(eva_res)





