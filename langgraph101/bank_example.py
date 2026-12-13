
# FILE PATH: langgraph_basics/bank_withdrawal_graph.py
# ==============================================================================
# PURPOSE
#   Our first LangGraph example. A customer asks the bank to withdraw money.
#   The graph checks the balance, then takes ONE of two paths:
#     - enough money   -> withdraw it and reduce the balance
#     - not enough     -> decline the request
#
# WHAT PROBLEM IT SOLVES
#   It shows the 4 basic building blocks of LangGraph, and nothing else:
#     1. State  -> the data that travels through the graph
#     2. Nodes  -> plain Python functions that read state and return updates
#     3. Edges  -> the order in which nodes run
#     4. Conditional edge -> a function that picks the next node
#
# HOW TO RUN
#   pip install langgraph
#   python bank_example.py
#
# EXPECTED OUTPUT
#   --- Request 1: Asha withdraws 2000 from 5000 ---
#   [check_balance] Asha has 5000, wants 2000
#   [withdraw] Approved. New balance: 3000
#   Final status : approved
#   Final balance: 3000
#
#   --- Request 2: Ravi withdraws 8000 from 5000 ---
#   [check_balance] Ravi has 5000, wants 8000
#   [decline] Declined. Balance stays: 5000
#   Final status : declined
#   Final balance: 5000
#
# WHERE IT FITS
#
#        START
#          |
#          v
#   [check_balance]          reads balance and amount
#          |
#    balance_router          conditional edge: picks the next node
#      /        \
#  enough     not enough
#    |            |
#    v            v
# [withdraw]   [decline]     each one updates the state
#    |            |
#     \          /
#        END
# ==============================================================================

# FILE PATH: langgraph_basics/bank_withdrawal_graph.py
# ==============================================================================
# PURPOSE
#   Our first LangGraph example. A customer asks the bank to withdraw money.
#   The graph checks the balance, then takes ONE of two paths:
#     - enough money   -> withdraw it and reduce the balance
#     - not enough     -> decline the request
#
# WHAT PROBLEM IT SOLVES
#   It shows the 4 basic building blocks of LangGraph, and nothing else:
#     1. State  -> the data that travels through the graph
#     2. Nodes  -> plain Python functions that read state and return updates
#     3. Edges  -> the order in which nodes run
#     4. Conditional edge -> a function that picks the next node
#
# HOW TO RUN
#   pip install langgraph
#   python bank_withdrawal_graph.py
#
# EXPECTED OUTPUT
#   --- Request 1: Asha withdraws 2000 from 5000 ---
#   [check_balance] Asha has 5000, wants 2000
#   [withdraw] Approved. New balance: 3000
#   Final status : approved
#   Final balance: 3000
#
#   --- Request 2: Ravi withdraws 8000 from 5000 ---
#   [check_balance] Ravi has 5000, wants 8000
#   [decline] Declined. Balance stays: 5000
#   Final status : declined
#   Final balance: 5000
#
# WHERE IT FITS
#
#        START
#          |
#          v
#   [check_balance]          reads balance and amount
#          |
#    balance_router          conditional edge: picks the next node
#      /        \
#  enough     not enough
#    |            |
#    v            v
# [withdraw]   [decline]     each one updates the state
#    |            |
#     \          /
#        END
# ==============================================================================

from typing import TypedDict
# TypedDict lets us describe a dictionary with fixed keys and types.
# We use it to define the shape of our State, so LangGraph knows
# which keys exist in the data that moves between nodes.

from langgraph.graph import StateGraph, START, END
# StateGraph -> the class we use to build the graph (add nodes and edges).
# START      -> a special built-in marker for "where the graph begins".
# END        -> a special built-in marker for "where the graph stops".


# ==============================================================================
# STEP 1: THE STATE
# ==============================================================================

class BankState(TypedDict):
    # This class is the State: one dictionary shared by every node.
    # Every node receives it, and every node can update parts of it.

    customer_name: str
    # Name of the customer, used only for printing.

    balance: int
    # Money currently in the account.

    withdraw_amount: int
    # Money the customer wants to take out.

    status: str
    # Where the request stands: "pending" -> "checked" -> "approved" / "declined".

# Here, we can notice:
#   - The State is just a typed dictionary, nothing magical.
#   - It is the ONLY way nodes share information with each other.


# ==============================================================================
# STEP 2: THE NODES (plain Python functions)
# ==============================================================================

def check_balance(state: BankState) -> dict:
    # Node 1: look at the request before any money moves.
    # It receives the full state as input.

    print(f"[check_balance] {state['customer_name']} has {state['balance']}, "
          f"wants {state['withdraw_amount']}")
    # Print what we are checking, so students can follow the flow in the terminal.

    return {"status": "checked"}
    # A node returns ONLY the keys it wants to change.
    # LangGraph merges this into the state; all other keys stay as they were.


def withdraw(state: BankState) -> dict:
    # Node 2: runs only when the customer has enough money.

    new_balance = state["balance"] - state["withdraw_amount"]
    # Subtract the requested amount from the current balance.

    print(f"[withdraw] Approved. New balance: {new_balance}")
    # Show the result of this step.

    return {"balance": new_balance, "status": "approved"}
    # Update two keys: the reduced balance and the final status.


def decline(state: BankState) -> dict:
    # Node 3: runs only when the customer does NOT have enough money.

    print(f"[decline] Declined. Balance stays: {state['balance']}")
    # The balance is not touched, we only report it.

    return {"status": "declined"}
    # Only the status changes. The balance key is left as it is.

# Here, we can notice:
#   - Nodes are normal functions: state in, small dictionary of changes out.
#   - No node calls another node. The graph decides the order (next step).


# ==============================================================================
# STEP 3: THE ROUTER (used by the conditional edge)
# ==============================================================================

def balance_router(state: BankState) -> str:
    # This is NOT a node. It does not change the state.
    # It only reads the state and returns the NAME of the next node to run.

    if state["withdraw_amount"] <= state["balance"]:
        # The customer has enough money (or exactly enough).
        return "withdraw"
        # Go to the "withdraw" node.

    return "decline"
    # Otherwise, go to the "decline" node.

# Here, we can notice:
#   - The router returns a string, and that string must match a node name.
#   - This is how a graph makes a decision: plain if/else in Python.


# ==============================================================================
# STEP 4: BUILD THE GRAPH (connect nodes with edges)
# ==============================================================================

def build_graph():
    # Puts all the pieces together and returns a graph we can run.

    builder = StateGraph(BankState)
    # Create a graph builder and tell it which State shape to use.

    builder.add_node("check_balance", check_balance)
    # Register node 1. The string is its name; the function is what it does.

    builder.add_node("withdraw", withdraw)
    # Register node 2.

    builder.add_node("decline", decline)
    # Register node 3.

    builder.add_edge(START, "check_balance")
    # Normal edge: when the graph starts, run check_balance first.

    builder.add_conditional_edges("check_balance", balance_router)
    # Conditional edge: after check_balance, call balance_router.
    # Whatever name it returns ("withdraw" or "decline") runs next.

    builder.add_edge("withdraw", END)
    # After withdraw, the graph stops.

    builder.add_edge("decline", END)
    # After decline, the graph stops.

    return builder.compile()
    # compile() checks the graph is valid and turns it into a runnable object.

# Here, we can notice:
#   - add_edge       = "always go here next".
#   - add_conditional_edges = "ask the router where to go next".


# ==============================================================================
# STEP 5: RUN THE GRAPH
# ==============================================================================

def main():
    graph = build_graph()
    # Build the graph once. We can run it as many times as we like.

    requests = [
        {"customer_name": "Asha", "balance": 5000, "withdraw_amount": 2000, "status": "pending"},
        {"customer_name": "Ravi", "balance": 5000, "withdraw_amount": 8000, "status": "pending"},
    ]
    # Two sample requests: one that should pass, one that should fail.
    # Each dictionary is the starting State for one run.

    for i, request in enumerate(requests, start=1):
        # Loop over both requests, numbering them 1 and 2.

        print(f"\n--- Request {i}: {request['customer_name']} withdraws "
              f"{request['withdraw_amount']} from {request['balance']} ---")
        # Header line so each run is easy to tell apart.

        final_state = graph.invoke(request)
        # invoke() runs the graph from START to END with this starting state.
        # It returns the final state after every node has made its updates.

        print(f"Final status : {final_state['status']}")
        # Read the final status from the returned state.

        print(f"Final balance: {final_state['balance']}")
        # Read the final balance from the returned state.

# Here, we can notice:
#   - Same graph, different input, different path. Asha goes to withdraw,
#     Ravi goes to decline. The conditional edge made that choice.


if __name__ == "__main__":
    # Run main() only when this file is executed directly,
    # not when it is imported from another file.
    main()