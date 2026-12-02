"""smolagents (Hugging Face) with executor_type="e2b": the agent's Python runs in a getrollouts sandbox.

smolagents uses the official E2B SDK, so E2B_DOMAIN=getrollouts.dev is all it takes.
Without ANTHROPIC_API_KEY the script only checks the executor, so you can test the sandbox part on its own.
"""
import os

from smolagents.monitoring import AgentLogger, LogLevel
from smolagents.remote_executors import E2BExecutor

# 1) The executor on its own: packages are installed in the sandbox, code runs there, the result comes back.
executor = E2BExecutor(additional_imports=["numpy"], logger=AgentLogger(level=LogLevel.OFF))
try:
    out = executor("import numpy as np\nfloat(np.mean([3, 4, 5]))")
    print("executor check:", out.output)
finally:
    executor.cleanup()

# 2) A full agent, if a model key is set.
if os.environ.get("ANTHROPIC_API_KEY"):
    from smolagents import CodeAgent, LiteLLMModel

    agent = CodeAgent(
        model=LiteLLMModel(model_id="anthropic/claude-sonnet-5-5"),
        tools=[],
        executor_type="e2b",
        additional_authorized_imports=["numpy"],
    )
    try:
        print(agent.run("Use numpy to compute the standard deviation of the first 20 prime numbers."))
    finally:
        agent.cleanup()
else:
    print("set ANTHROPIC_API_KEY to run the agent as well")
