"""Agent 注册表。"""
from .implementations import (
    AnalyzerAgent, GeneratorAgent, HealerAgent, OptimizerAgent,
    PlannerAgent, RunnerAgent,
)

AGENTS = {
    'generator': GeneratorAgent,
    'planner': PlannerAgent,
    'runner': RunnerAgent,
    'analyzer': AnalyzerAgent,
    'healer': HealerAgent,
    'optimizer': OptimizerAgent,
}


def get_agent(name: str):
    cls = AGENTS.get(name)
    if cls is None:
        raise KeyError(f'未知 Agent: {name}')
    return cls()
