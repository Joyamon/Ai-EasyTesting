"""执行器基类：独立模块，避免注册表与具体执行器之间产生循环导入。"""
from typing import Dict


class BaseExecutor:
    def execute(self, step: Dict, variables: Dict, base_url: str = '',
                timeout: float = 10.0, headers: Dict = None, session=None) -> Dict:
        raise NotImplementedError
