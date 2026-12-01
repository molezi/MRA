"""Controlled recognition results for native IPC tests, never shipped in Agent."""
import json
from maa.agent.agent_server import AgentServer
from maa.custom_recognition import CustomRecognition


@AgentServer.custom_recognition('smoke_values')
class Values(CustomRecognition):
    def analyze(self, context, argv):
        return CustomRecognition.AnalyzeResult(box=[0,0,1,1],
            detail=json.loads(argv.custom_recognition_param or '{}'))
