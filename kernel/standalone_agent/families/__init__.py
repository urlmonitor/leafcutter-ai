"""
MODULE: kernel.standalone_agent.families
GOAL: The role table and one adapter per role family behind the shared runner.
BUSINESS CONTEXT: DK-700a-5. A further role of an existing family is data; a new output shape
    is a new family here, never another runner.
ARCHITECTURE: kernel.standalone_agent.runner and providers import from this package.
"""
