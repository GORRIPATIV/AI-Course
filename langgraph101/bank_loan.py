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