"""CrewAI with the E2B sandbox tools: shell, Python and files run in a getrollouts sandbox.

The tools read E2B_DOMAIN (their `domain` argument falls back to it), so E2B_DOMAIN=getrollouts.dev is all it takes.
Without ANTHROPIC_API_KEY the script only checks the tools, so you can test the sandbox part on its own.

Install in its own virtualenv: pip install -r requirements-crewai.txt && pip install -U "e2b-code-interpreter>=2.11"
(crewai-tools pins e2b-code-interpreter 2.6, which fails with the e2b it installs: '_transport' error.)
"""
import os

from crewai_tools import E2BExecTool, E2BFileTool, E2BPythonTool

# 1) The tools on their own. Exec and Python are ephemeral: one sandbox per call, removed afterwards.
print("exec:", E2BExecTool().run(command="uname -sr && python3 --version")["stdout"].strip())
print("python:", "".join(E2BPythonTool().run(code="print(sum(range(10)))")["stdout"]).strip())

# Persistent: one sandbox for several calls, so files survive between them. Removed when the process exits.
files = E2BFileTool(persistent=True)
files.run(action="write", path="/home/user/notes/todo.txt", content="ship the crew")
print("file:", files.run(action="read", path="/home/user/notes/todo.txt")["content"])

# 2) A small crew, if a model key is set.
if os.environ.get("ANTHROPIC_API_KEY"):
    from crewai import Agent, Crew, Task

    coder = Agent(
        role="Python developer",
        goal="Write small, correct Python and prove it by running it",
        backstory="You test everything you write in the sandbox before you answer.",
        tools=[E2BPythonTool(), E2BExecTool()],
        llm="anthropic/claude-sonnet-5-5",
    )
    task = Task(
        description="Write a function that returns the first n Fibonacci numbers, run it for n=15 and report the output.",
        expected_output="The code and the printed result.",
        agent=coder,
    )
    print(Crew(agents=[coder], tasks=[task]).kickoff())
else:
    print("set ANTHROPIC_API_KEY to run the crew as well")
