from typing import TypedDict
# TypedDict lets us describe a dictionary with fixed keys and types.
# We use it to define the shape of our State, so LangGraph knows
# which keys exist in the data that moves between nodes.

from langgraph.graph import StateGraph, START, END
# StateGraph -> the class we use to build the graph (add nodes and edges).
# START      -> a special built-in marker for "where the graph begins".
# END        -> a special built-in marker for "where the graph stops".


class BankState(TypedDict):
    # This class is the State: one dictionary shared by every node.
    # Every node receives it, and every node can update parts of it.

    customer_name: str
    # Name of the customer, used only for printing.

    credit_score: int
    # Credit score of the customer.

    withdraw_amount: int
    # Money the customer wants to take out.

    status: str
    # Where the request stands: "pending" -> "checked" -> "approved" / "declined".