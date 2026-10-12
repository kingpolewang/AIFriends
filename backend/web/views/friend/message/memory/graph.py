import os
from typing import TypedDict, Annotated, Sequence

from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI
from langgraph.constants import START, END
from langgraph.graph import add_messages, StateGraph


class MemoryGraph:
    @staticmethod
    def create_graph():
        llm = ChatOpenAI(
            model='deepseek-chat',
            openai_api_key=os.getenv('API_KEY'),
            openai_api_base=os.getenv('API_BASE'),
            streaming=True,
        )
        class AgentState(TypedDict):
            messages: Annotated[Sequence[BaseMessage], add_messages]
        def model_call(state: AgentState) -> AgentState:
            chunks = llm.stream(state['messages'])
            content = ''.join(str(chunk.content or '') for chunk in chunks)
            from langchain_core.messages import AIMessage
            res = AIMessage(content=content)
            return {
                'messages': [res],
            }
        graph = StateGraph(AgentState)
        graph.add_node('agent',model_call)
        # 添加边
        graph.add_edge(START,'agent')
        graph.add_edge('agent',END)
        return graph.compile()
