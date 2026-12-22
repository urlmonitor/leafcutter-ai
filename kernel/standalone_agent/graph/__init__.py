"""
MODULE: kernel.standalone_agent.graph
GOAL: Group the generic specialist-graph factory with its hook resolution.
BUSINESS CONTEXT: DK-700f-4 builds one runnable graph for any role from one factory.
ARCHITECTURE: factory.py builds the graph around the shared runner; hooks.py resolves trusted hooks.
"""
