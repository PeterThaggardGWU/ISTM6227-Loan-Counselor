"""Entry point for LangGraph Studio (`langgraph dev`, see langgraph.json).

Studio loads this file on its own, so it imports the graph through the `navigator` package:
pointing langgraph.json straight at navigator/graph.py fails, because that file uses
package-relative imports ("attempted relative import with no known parent package").
The server gives the graph its own checkpointer, so interrupts and resumes work in Studio.
"""
from navigator.graph import graph  # noqa: F401
