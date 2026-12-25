"""agents.py - one function per node: state in, partial update out."""
import json
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
import config
from state import RAGState
from tools import search_product_docs
from rerank import rerank
from guardrails import check_input, mask_pii, grounding_score
# ---------------------------------------------------------------- 1. input guardrail
def input_guardrail(state: RAGState) -> dict:
    v = check_input(state["question"])
    if not v.get("allowed"):
        return {"input_allowed": False, "block_reason": v.get("reason", ""),
                "final_answer": "Sorry, I can only answer questions about FlowDesk.",
                "steps": [f"INPUT_GUARDRAIL: blocked ({v.get('reason')})"]}
    return {"input_allowed": True, "sensitive_intent": v.get("sensitive_intent", "none"),
            "steps": [f"INPUT_GUARDRAIL: allowed, intent={v.get('sensitive_intent')}"]}
# ---------------------------------------------------------------- 2. research agent (ReAct)
RESEARCH_PROMPT = """You are a research agent for FlowDesk's internal documents.
Plan the searches needed to answer the question. Call search_product_docs one or more
times with short, specific queries and the right doc_type. Questions that combine a
target with an actual, or a request with a roadmap date, need searches in more than one
document. Stop calling tools when you have searched everything needed."""
def research_agent(state: RAGState) -> dict:
    llm = ChatOpenAI(model=config.AGENT_MODEL, temperature=0).bind_tools([search_product_docs])
    task = f"Question: {state['question']}"
    if state.get("grade_feedback"):
        # TODO 10.1: this is a RETRY. Tell the agent what the grader said was missing
        #            and which queries it already ran (state["search_log"]) so it
        #            does not repeat them.
        task += f"\nGrader feedback: {state['grade_feedback']}\nPrevious searches: {', '.join(state['search_log'])}"
    messages = [SystemMessage(RESEARCH_PROMPT), HumanMessage(task)]
    found, log = [], []
    for _ in range(config.MAX_TOOL_CALLS):        # safety limit, as in Assignment 1
        response = llm.invoke(messages)
        if not response.tool_calls:
            break
        messages.append(response)
        for call in response.tool_calls:
            chunks = search_product_docs.invoke(call["args"])
            found += chunks
            log.append(f"{call['args'].get('doc_type') or 'all'}: {call['args']['query']}")
            # send back short previews, not full chunks, to keep the loop cheap
            preview = [{"doc_type": c["doc_type"], "page": c["page"], "text": c["text"][:200]}
                       for c in chunks]
            messages.append(ToolMessage(json.dumps(preview), tool_call_id=call["id"]))
    attempts = state.get("attempts", 0) + 1
    return {"candidates": found, "search_log": log, "attempts": attempts,
            "steps": [f"RESEARCH_AGENT round {attempts}: {len(log)} searches, {len(found)} chunks"]}
# ---------------------------------------------------------------- 3. rerank
def rerank_node(state: RAGState) -> dict:
    top = rerank(state["question"], state["candidates"])
    return {"context": top,
            "steps": [f"RERANK: {len(state['candidates'])} candidates -> {len(top)} kept"]}
# ---------------------------------------------------------------- 4. grade context
GRADE_PROMPT = """Decide whether the CONTEXT contains enough information to fully answer
the QUESTION. Return JSON only: {"grade": "SUFFICIENT"|"INSUFFICIENT", "missing": "..."}"""
def grade_context(state: RAGState) -> dict:
    # TODO 10.2: format state["context"] as numbered blocks with doc_type, date and page,
    #            call the GUARD_MODEL with GRADE_PROMPT (JSON mode), and return
    #            {"grade": ..., "grade_feedback": ..., "steps": [...]}
    #            Fail OPEN here (treat parse errors as SUFFICIENT). Why is that safe here
    #            but not in the input guardrail?
    context_str = "\n".join([f"{i+1}. [{c['doc_type']} {c['doc_date']} p.{c['page']}] {c['text']}" for i, c in enumerate(state["context"])])
    llm = ChatOpenAI(model=config.GUARD_MODEL, temperature=0,
                     model_kwargs={"response_format": {"type": "json_object"}})
    prompt = f"QUESTION: {state['question']}\n\nCONTEXT:\n{context_str}"
    raw = llm.invoke([SystemMessage(GRADE_PROMPT), HumanMessage(prompt)]).content
    try:
        verdict = json.loads(raw)
        grade = "INSUFFICIENT" if verdict.get("grade") == "INSUFFICIENT" else "SUFFICIENT"
        missing = verdict.get("missing", "")
    except json.JSONDecodeError:
        # fail OPEN: a broken grader only means we answer with what we have
        grade, missing = "SUFFICIENT", ""
    return {"grade": grade, "grade_feedback": missing if grade == "INSUFFICIENT" else "",
            "steps": [f"GRADE_CONTEXT: {grade}" + (f" (missing: {missing})" if missing and grade == "INSUFFICIENT" else "")]}
# ---------------------------------------------------------------- 5. generate
ANSWER_PROMPT = """You answer questions about FlowDesk using ONLY the context.
Rules:
1. Cite every fact as [doc_type p.N].
2. If sources disagree, use the most recent doc_date and say that the older one is outdated.
3. If the context does not contain the answer, say so. Do not guess.
4. Never include personal contact details.
5. Roadmap items are plans unless the source says "Committed"."""
def generate(state: RAGState) -> dict:
    # TODO 10.3: build the context string (doc_type, doc_date, page, text for each chunk),
    #            call AGENT_MODEL with ANSWER_PROMPT, return {"draft_answer": ..., "steps": [...]}
    context_str = "\n\n".join(
        f"[{c['doc_type']} p.{c['page']}] (doc_date: {c['doc_date']})\n{c['text']}" for c in state["context"])
    llm = ChatOpenAI(model=config.AGENT_MODEL, temperature=0)
    prompt = f"QUESTION: {state['question']}\n\nCONTEXT:\n{context_str}"
    answer = llm.invoke([SystemMessage(ANSWER_PROMPT), HumanMessage(prompt)]).content
    return {"draft_answer": answer, "steps": ["GENERATE: draft written"]}
# ---------------------------------------------------------------- 6. output guardrail
def output_guardrail(state: RAGState) -> dict:
    answer, pii_hits = mask_pii(state["draft_answer"])
    score, ungrounded = grounding_score(answer, state["context"])
    # TODO 10.4: needs_review is True when the question had a sensitive intent
    #            OR score < config.GROUNDING_THRESHOLD
    needs_review = state.get("sensitive_intent", "none") != "none" or score < config.GROUNDING_THRESHOLD
    report = {"pii_masked": pii_hits, "grounding": round(score, 2),
              "ungrounded_numbers": ungrounded, "sensitive_intent": state["sensitive_intent"]}
    return {"draft_answer": answer, "guardrail_report": report, "needs_review": needs_review,
            "steps": [f"OUTPUT_GUARDRAIL: {report}"]}
# ---------------------------------------------------------------- 7. human review / finalise
def human_review(state: RAGState) -> dict:
    """Runs only AFTER the graph is resumed; state["review"] was set by main.py."""
    r = state.get("review") or {}
    # TODO 10.5: approve -> draft as-is; edit -> r["edited"]; reject -> a message saying
    #            the answer was withheld by a reviewer, including r["note"]
    decision = r.get("decision")
    if decision == "approve":
        final = state["draft_answer"]
    elif decision == "edit" and r.get("edited"):
        final = r["edited"]
    else:  # reject, or anything unexpected: never release an unreviewed draft
        final = f"This answer was withheld by a reviewer. Note: {r.get('note') or 'none'}"
    return {"final_answer": final, "steps": [f"HUMAN_REVIEW: {r.get('decision')}"]}
def finalise(state: RAGState) -> dict:
    return {"final_answer": state["draft_answer"], "steps": ["FINALISE: auto-approved"]}