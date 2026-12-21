# 这个脚本讲义的代码架构图没有体现，需要进行补充
import os
from langchain_community.document_loaders import TextLoader
from datetime import datetime
import sys

# 添加环境变量
dirname = os.path.dirname(__file__)
if dirname not in sys.path:
    print(f'document_processor初始目录{dirname}')
    sys.path.append(dirname)
dirname_father= os.path.dirname(dirname)
if dirname_father not in sys.path:
    print(f'document_processor父目录{dirname_father}')
    sys.path.append(dirname_father)
path_dirname = os.path.dirname(dirname_father)
if path_dirname not in sys.path:
    print(f'document_processor祖父目录{path_dirname}')
    sys.path.append(path_dirname)

from edu_document_loaders import OCRPDFLoader, OCRDOCLoader, OCRPPTLoader, OCRIMGLoader
from edu_text_spliter import ChineseRecursiveTextSplitter
from base import logger, Config

conf = Config()

print("document_processor.py")

'''
    1. 解析器 -> 字典 ; 根据文件后缀获取指定的文档解析对象
    2. 加载文档 
        2.1 根据指定目录遍历文件夹
        2.2 获取文件后缀
        2.3 选择解析器,解析文档
    3. 父子切块
        3.1 先进行父块切分
        3.2 再基于父块进行子块切分
        3.3 最后封装数据(父块,子块,父块ID....)
'''

# 定义支持的文件类型及其对应的加载器字典
document_loaders = {
    # 文本文件使用 TextLoader
    ".txt": TextLoader,
    # PDF 文件使用 OCRPDFLoader
    ".pdf": OCRPDFLoader,
    # Word 文件使用 OCRDOCLoader
    ".docx": OCRDOCLoader,
    # PPT 文件使用 OCRPPTLoader
    ".ppt": OCRPPTLoader,
    # PPTX 文件使用 OCRPPTLoader
    ".pptx": OCRPPTLoader,
    # JPG 文件使用 OCRIMGLoader
    ".jpg": OCRIMGLoader,
    # PNG 文件使用 OCRIMGLoader
    ".png": OCRIMGLoader
}
# 定义函数，从指定文件夹加载多种类型文件并添加元数据
def load_documents_from_directory(directory_path):
    # 初始化空列表，用于存储加载的文档
    documents = []
    # 获取支持的文件扩展名集合
    keys = set(document_loaders.keys())
    # 获取文件夹数据源
    folder_path = os.path.basename(directory_path)
    print(f"加载文件夹:{folder_path}")

    # 这里要入库前把source修改一下,方便检索: 例如：data文件下 ai_data -> ai，test_data文件下 bigdata_data -> bigdata
    source = os.path.basename(directory_path).replace('_data', '')
    print(f"加载文件夹:{folder_path}, source:{source}")

    # 遍历指定目录及其子目录 #这里要用原始绝对路径交给 os.walk,用directory_path,不用是folder_path
    for root, dirs, files in os.walk(directory_path):
        # 遍历文件列表,并检查文件类型是否在支持的扩展名列表中
        for file in files:
            # 获取文件的绝对路径,并截取扩展名
            abs_path = os.path.join(root, file)
            file_extension = os.path.splitext(file)[1]
            if file_extension in keys:
                # 获取文件的绝对路径,并截取扩展名
                loader_class = document_loaders[file_extension]

                # 调用加载器加载文档内容，返回文档列表
                docs = loader_class(abs_path).load()
                # pdf可能包含多页(因为自定义,所以导致我们项目这个pdf加载就生成一个docs列表就一个元素)，每页都是一个文档对象，需要遍历
                # 遍历添加元数据: source,file_path,timestamp
                for line in docs:
                    # 为文档添加学科类别元数据
                    # line.metadata["source"] = folder_path
                    line.metadata["source"] = source

                    # 为文档添加文件路径元数据
                    line.metadata["file_path"] = abs_path

                    # 为文档添加当前时间戳元数据
                    line.metadata["timestamp"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    # documents.append(line)
                # 记录成功加载文件的日志
                documents.extend(docs)  # 存储解析成功的所有数据文档
                logger.info(f'成功加载文件:{abs_path}')
            else:
                logger.warning(f'不支持的文件类型:{file_extension},文件:{abs_path},支持的文件类型:{keys}')
    # 返回加载的所有文档列表
    return documents
# 定义函数，处理文档并进行分层切分，返回子块结果
def process_documents(directory_path, parent_chunk_size=conf.PARENT_CHUNK_SIZE,
                     child_chunk_size=conf.CHILD_CHUNK_SIZE,
                     chunk_overlap=conf.CHUNK_OVERLAP):
    # 从指定目录加载所有文档
    docs = load_documents_from_directory(directory_path)
    # 记录加载的文档总数日志
    logger.info(f'文档总数为:{len(docs)}')
    # 初始化父块和子块分割器
    parent_text_splitter = ChineseRecursiveTextSplitter(chunk_size=parent_chunk_size, chunk_overlap=chunk_overlap)
    child_text_splitter = ChineseRecursiveTextSplitter(chunk_size=child_chunk_size, chunk_overlap=chunk_overlap)
    # 初始化空列表，用于存储所有子块
    child_chunks = []
    #遍历每个原始文档，带上索引 i
    for i, doc in enumerate(docs):
        # 使用父块切分器将文档切分为父块
        parent_chunks = parent_text_splitter.split_documents([doc])

        # 遍历每个父块，带上索引 j
        for j, parent_chunk in enumerate(parent_chunks):
            # 为父块生成唯一 ID，格式为 "doc_i_parent_j"
            parent_chunk.metadata["parent_id"] = f"doc_{i}_parent_{j}"

            # 使用子块分词器将父块切分为子块
            child_doc = child_text_splitter.split_documents([parent_chunk])
            # 遍历每个子块，为子块主要添加对应的父块文档
            for k, child_chunk in enumerate(child_doc):

                # 为子块添加父块的ID
                # 这里父块添加一次，所有子块都应该有,上面已经添加，这里不用在重复添加
                # 为子块添加对应的父块文档
                child_chunk.metadata["parent_content"] = parent_chunk.page_content
                # 为子块生成一个唯一的ID,格式为 "parent_id_child_k"
                child_chunk.metadata["child_id"] = f'parent_{j}_child_{k}'

                # 将子块添加到子块列表中
                child_chunks.append(child_chunk)

    # 记录子块总数日志
    logger.info(f'子块总数为:{len(child_chunks)}')
    # 返回所有子块列表
    return child_chunks

if __name__ == '__main__':
    directory_path = r'D:\blackHorse\ragLearn\day261214\integrated_qa_system\rag_qa\data\ai_data'
    # load_documents_from_directory(directory_path)
    process_documents(directory_path)
    

