"""pipeline.py - wires the nodes into a LangGraph with a retry loop and an interrupt."""
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver
import config
from state import RAGState
from agents import (input_guardrail, research_agent, rerank_node, grade_context,
                    generate, output_guardrail, human_review, finalise)
def after_input(state: RAGState) -> str:
    return "allowed" if state["input_allowed"] else "blocked"
def after_grade(state: RAGState) -> str:
    # TODO 11.1: "retry" when the grade is INSUFFICIENT and attempts < MAX_RESEARCH_ROUNDS,
    #            otherwise "answer". What happens to the graph if you forget the attempts check?
    if state["grade"] == "INSUFFICIENT" and state["attempts"] < config.MAX_RESEARCH_ROUNDS:
        return "retry"
    return "answer"
def after_output(state: RAGState) -> str:
    return "needs_review" if state["needs_review"] else "passed"
def build_graph():
    g = StateGraph(RAGState)
    for name, fn in [("input_guardrail", input_guardrail), ("research_agent", research_agent),
                     ("rerank", rerank_node), ("grade_context", grade_context),
                     ("generate", generate), ("output_guardrail", output_guardrail),
                     ("human_review", human_review), ("finalise", finalise)]:
        g.add_node(name, fn)
    g.add_edge(START, "input_guardrail")
    g.add_conditional_edges("input_guardrail", after_input,
                            {"allowed": "research_agent", "blocked": END})
    g.add_edge("research_agent", "rerank")
    g.add_edge("rerank", "grade_context")
    # TODO 11.2: conditional edge from grade_context using after_grade:
    #            "retry" -> research_agent, "answer" -> generate
    g.add_conditional_edges("grade_context", after_grade,
                            {"retry": "research_agent", "answer": "generate"})
    # TODO 11.3: generate -> output_guardrail, then a conditional edge using after_output:
    #            "passed" -> finalise, "needs_review" -> human_review
    g.add_edge("generate", "output_guardrail")
    g.add_conditional_edges("output_guardrail", after_output,
                            {"passed": "finalise", "needs_review": "human_review"})
    # TODO 11.4: finalise -> END and human_review -> END
    g.add_edge("finalise", END)
    g.add_edge("human_review", END)
    # TODO 11.5: add a MemorySaver checkpoint to the graph so you can resume it after a human review
    return g.compile(checkpointer=MemorySaver(), interrupt_before=["human_review"])