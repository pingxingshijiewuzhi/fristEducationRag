import os
import sys

rag_qa_path = os.path.dirname(os.path.abspath(__file__))
core_path = os.path.join(rag_qa_path, "core")
project_root = os.path.dirname(rag_qa_path)
for path in (rag_qa_path, core_path, project_root):
    if path not in sys.path:
        sys.path.insert(0, path)


from core.vector_store import VectorStore
# from core.rag_system import RAGSystem  # old_main.py 使用（无历史/流式）
from core.rag_system_new import RAGSystem  # new_main.py 使用（含历史/流式）
