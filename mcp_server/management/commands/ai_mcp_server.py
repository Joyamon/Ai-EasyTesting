"""stdio MCP 服务：python manage.py ai_mcp_server。"""
import json
import sys

from django.core.management.base import BaseCommand

from mcp_server.protocol import handle_request


class Command(BaseCommand):
    help = '启动 Ai-EasyTesting MCP Server（stdio JSON-RPC 2.0）'

    def handle(self, *args, **options):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError:
                response = {'jsonrpc': '2.0', 'id': None,
                            'error': {'code': -32700, 'message': 'Parse error'}}
            else:
                if isinstance(request, list):
                    response = [handle_request(item) for item in request]
                elif isinstance(request, dict):
                    response = handle_request(request)
                else:
                    response = {'jsonrpc': '2.0', 'id': None,
                                'error': {'code': -32600, 'message': 'Invalid Request'}}
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
            sys.stdout.flush()
