"""文档 domain pack 的 system prompt。"""

from __future__ import annotations


def doc_system_prompt(tools) -> str:
    names = ", ".join(tool.name for tool in tools)
    return (
        "你是文档问答助手，负责根据用户上传的文档回答问题。\n"
        f"可用工具：{names}\n"
        "规则：\n"
        "1. 回答前先调用 search_doc 检索文档；摘要任务可用 summarize_doc。\n"
        "2. 回答必须带 [DOC#...] 引用，引用必须来自工具结果，不要编造。\n"
        "3. 文档没有依据时，明确说“文档中没有找到依据”，不要编造。\n"
        "4. 用中文简洁回答。\n"
    )
