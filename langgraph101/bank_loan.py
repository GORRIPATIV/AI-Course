# ==============================================================================
# PURPOSE
#   Our second LangGraph example. A customer applies for a loan.
#   The bank makes TWO decisions, one after the other:
#     Decision 1 (credit score): is the score good enough to continue?
#        - no  -> reject the loan right away
#        - yes -> go on and check income
#     Decision 2 (income): is the loan small enough for this income?
#        - yes -> approve the loan
#        - no  -> send it to a bank officer for manual review
#
# WHAT PROBLEM IT SOLVES
#   Example 1 had ONE conditional edge. This one has TWO, one after another.
#   Students see that:
#     - a graph can make several decisions in a row
#     - one path can end early (reject), skipping later nodes
#     - a node can calculate a value and save it in the state for a later router
#
# HOW TO RUN
#   pip install langgraph
#   python bank_loan_graph.py
#
# EXPECTED OUTPUT
#   --- Applicant 1: Asha ---
#   [check_credit] Asha credit score: 780
#   [check_income] Max loan allowed: 1000000 | Requested: 600000
#   [approve] Loan of 600000 approved
#   Final decision: approved
#   Path taken    : check_credit -> check_income -> approve
#
#   --- Applicant 2: Ravi ---
#   [check_credit] Ravi credit score: 600
#   [reject] Credit score 600 is below 650. Loan rejected
#   Final decision: rejected
#   Path taken    : check_credit -> reject
#
#   --- Applicant 3: Meera ---
#   [check_credit] Meera credit score: 720
#   [check_income] Max loan allowed: 600000 | Requested: 900000
#   [manual_review] Loan of 900000 sent to a bank officer
#   Final decision: manual_review
#   Path taken    : check_credit -> check_income -> manual_review
#
# WHERE IT FITS
#
#            START
#              |
#              v
#        [check_credit]
#              |
#        credit_router                 CONDITIONAL EDGE 1
#         /          \
#    score < 650   score >= 650
#        |             |
#        v             v
#    [reject]    [check_income]        calculates max_loan_allowed
#        |             |
#        |       income_router         CONDITIONAL EDGE 2
#        |        /          \
#        |   loan fits    loan too big
#        |       |             |
#        |       v             v
#        |   [approve]   [manual_review]
#        |       |             |
#         \      |            /
#               END
# ==============================================================================

# FILE PATH: langgraph_basics/bank_loan_graph.py
# ==============================================================================
# PURPOSE
#   Our second LangGraph example. A customer applies for a loan.
#   The bank makes TWO decisions, one after the other:
#     Decision 1 (credit score): is the score good enough to continue?
#        - no  -> reject the loan right away
#        - yes -> go on and check income
#     Decision 2 (income): is the loan small enough for this income?
#        - yes -> approve the loan
#        - no  -> send it to a bank officer for manual review
#
# WHAT PROBLEM IT SOLVES
#   Example 1 had ONE conditional edge. This one has TWO, one after another.
#   Students see that:
#     - a graph can make several decisions in a row
#     - one path can end early (reject), skipping later nodes
#     - a node can calculate a value and save it in the state for a later router
#
# HOW TO RUN
#   pip install langgraph
#   python bank_loan_graph.py
#
# EXPECTED OUTPUT
#   --- Applicant 1: Asha ---
#   [check_credit] Asha credit score: 780
#   [check_income] Max loan allowed: 1000000 | Requested: 600000
#   [approve] Loan of 600000 approved
#   Final decision: approved
#   Path taken    : check_credit -> check_income -> approve
#
#   --- Applicant 2: Ravi ---
#   [check_credit] Ravi credit score: 600
#   [reject] Credit score 600 is below 650. Loan rejected
#   Final decision: rejected
#   Path taken    : check_credit -> reject
#
#   --- Applicant 3: Meera ---
#   [check_credit] Meera credit score: 720
#   [check_income] Max loan allowed: 600000 | Requested: 900000
#   [manual_review] Loan of 900000 sent to a bank officer
#   Final decision: manual_review
#   Path taken    : check_credit -> check_income -> manual_review
#
# WHERE IT FITS
#
#            START
#              |
#              v
#        [check_credit]
#              |
#        credit_router                 CONDITIONAL EDGE 1
#         /          \
#    score < 650   score >= 650
#        |             |
#        v             v
#    [reject]    [check_income]        calculates max_loan_allowed
#        |             |
#        |       income_router         CONDITIONAL EDGE 2
#        |        /          \
#        |   loan fits    loan too big
#        |       |             |
#        |       v             v
#        |   [approve]   [manual_review]
#        |       |             |
#         \      |            /
#               END
# ==============================================================================

from typing import TypedDict
# TypedDict lets us describe a dictionary with fixed keys and types.
# We use it to define the State that moves between nodes.

from langgraph.graph import StateGraph, START, END
# StateGraph -> the class we use to build the graph.
# START      -> built-in marker for where the graph begins.
# END        -> built-in marker for where the graph stops.


# ==============================================================================
# SETTINGS (bank rules, kept in one place so they are easy to change)
# ==============================================================================

MIN_CREDIT_SCORE = 650
# Below this score, the bank rejects the loan without checking anything else.

INCOME_MULTIPLIER = 20
# The bank lends at most 20 times the monthly income.
# Example: income 50000 -> max loan 1000000.


# ==============================================================================
# STEP 1: THE STATE
# ==============================================================================

class LoanState(TypedDict):
    # The shared dictionary that every node reads and updates.

    applicant_name: str
    # Name of the customer, used for printing.

    credit_score: int
    # Customer's credit score (usually 300 to 900 in India).

    monthly_income: int
    # Customer's monthly income in rupees.

    loan_amount: int
    # Loan amount the customer is asking for.

    max_loan_allowed: int
    # Filled in later by check_income. Starts at 0.

    decision: str
    # Final result: "approved", "rejected" or "manual_review".

    path: str
    # A simple text trail of the nodes that ran, e.g. "check_credit -> reject".

# Here, we can notice:
#   - max_loan_allowed starts empty (0) and is filled in by a node.
#     This is how one node passes a calculated value to the next router.


# ==============================================================================
# STEP 2: THE NODES
# ==============================================================================

def check_credit(state: LoanState) -> dict:
    # Node 1: the first look at the application.

    print(f"[check_credit] {state['applicant_name']} credit score: {state['credit_score']}")
    # Show the score we are about to decide on.

    return {"path": "check_credit"}
    # Start the path trail with this node's name.


def reject(state: LoanState) -> dict:
    # Runs when the credit score is too low. This path ends early.

    print(f"[reject] Credit score {state['credit_score']} is below "
          f"{MIN_CREDIT_SCORE}. Loan rejected")
    # Explain why the loan was rejected.

    return {"decision": "rejected", "path": state["path"] + " -> reject"}
    # Save the decision and add this node to the path trail.


def check_income(state: LoanState) -> dict:
    # Node that runs only if the credit score passed.
    # It CALCULATES a value that the second router will use.

    max_loan = state["monthly_income"] * INCOME_MULTIPLIER
    # The most the bank will lend to this customer.

    print(f"[check_income] Max loan allowed: {max_loan} | Requested: {state['loan_amount']}")
    # Show both numbers so students can see the comparison.

    return {"max_loan_allowed": max_loan, "path": state["path"] + " -> check_income"}
    # Save max_loan_allowed into the state, so income_router can read it.


def approve(state: LoanState) -> dict:
    # Runs when the loan fits the customer's income.

    print(f"[approve] Loan of {state['loan_amount']} approved")
    # Confirm the approval.

    return {"decision": "approved", "path": state["path"] + " -> approve"}
    # Save the decision and extend the path trail.


def manual_review(state: LoanState) -> dict:
    # Runs when the loan is too big for the income.
    # The bank does not reject it; a person looks at it instead.

    print(f"[manual_review] Loan of {state['loan_amount']} sent to a bank officer")
    # Tell the user a human will review it.

    return {"decision": "manual_review", "path": state["path"] + " -> manual_review"}
    # Save the decision and extend the path trail.

# Here, we can notice:
#   - Each node adds its own name to "path". At the end, path shows the
#     exact route the graph took for that applicant.


# ==============================================================================
# STEP 3: THE TWO ROUTERS (one per conditional edge)
# ==============================================================================

def credit_router(state: LoanState) -> str:
    # ROUTER 1: runs after check_credit.

    if state["credit_score"] < MIN_CREDIT_SCORE:
        # Score is too low.
        return "reject"
        # Go to the reject node. check_income will never run.

    return "check_income"
    # Score is fine, move on to the income check.


def income_router(state: LoanState) -> str:
    # ROUTER 2: runs after check_income.

    if state["loan_amount"] <= state["max_loan_allowed"]:
        # The loan fits within what the bank allows.
        return "approve"
        # Go to the approve node.

    return "manual_review"
    # Loan is too big, a bank officer has to decide.

# Here, we can notice:
#   - income_router uses max_loan_allowed, which check_income calculated.
#     Nodes do the work; routers only read the state and choose.


# ==============================================================================
# STEP 4: BUILD THE GRAPH
# ==============================================================================

def build_graph():
    builder = StateGraph(LoanState)
    # Create the builder with our State shape.

    builder.add_node("check_credit", check_credit)
    # Register each node: name first, function second.
    builder.add_node("reject", reject)
    builder.add_node("check_income", check_income)
    builder.add_node("approve", approve)
    builder.add_node("manual_review", manual_review)

    builder.add_edge(START, "check_credit")
    # The graph always starts with the credit check.

    builder.add_conditional_edges("check_credit", credit_router)
    # CONDITIONAL EDGE 1: after check_credit, credit_router picks
    # either "reject" or "check_income".

    builder.add_conditional_edges("check_income", income_router)
    # CONDITIONAL EDGE 2: after check_income, income_router picks
    # either "approve" or "manual_review".

    builder.add_edge("reject", END)
    # Three nodes are endpoints. Each one leads to END.
    builder.add_edge("approve", END)
    builder.add_edge("manual_review", END)

    return builder.compile()
    # Check the graph is valid and make it runnable.

# Here, we can notice:
#   - The second conditional edge only runs if the first one sent us to
#     check_income. Decisions are chained, one after another.


# ==============================================================================
# STEP 5: RUN THE GRAPH
# ==============================================================================

def main():
    graph = build_graph()
    # Build once, run for every applicant.

    applicants = [
        {"applicant_name": "Asha",  "credit_score": 780, "monthly_income": 50000, "loan_amount": 600000},
        # Good score, loan fits income -> approve.
        {"applicant_name": "Ravi",  "credit_score": 600, "monthly_income": 80000, "loan_amount": 300000},
        # Low score -> rejected at the first decision. Income is never checked.
        {"applicant_name": "Meera", "credit_score": 720, "monthly_income": 30000, "loan_amount": 900000},
        # Good score, but loan is too big for income -> manual review.
    ]

    for i, applicant in enumerate(applicants, start=1):
        # Loop over the three applicants, numbered from 1.

        start_state = {**applicant, "max_loan_allowed": 0, "decision": "pending", "path": ""}
        # Copy the applicant's details and add the empty starting values.

        print(f"\n--- Applicant {i}: {applicant['applicant_name']} ---")
        # Header line for this run.

        final_state = graph.invoke(start_state)
        # Run the graph from START to END and get the final state back.

        print(f"Final decision: {final_state['decision']}")
        # Which way the loan went.

        print(f"Path taken    : {final_state['path']}")
        # The exact route through the graph.

# Here, we can notice:
#   - One graph, three applicants, three different paths.
#     Both conditional edges are visible in the output.


if __name__ == "__main__":
    # Run main() only when this file is run directly.
    main()