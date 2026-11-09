"""Django app model registry.

The project keeps its models under ``test_manager.model.*``. Django only treats an
app as a model provider when ``<app>/models.py`` exists, so every module has to be
imported here; otherwise ``post_migrate`` never creates content types for the app
and admin log entries reference missing rows.
"""

from test_manager.model.db_models import DatabaseConnection
from test_manager.model.email import EmailConfig
from test_manager.model.mockdata import MockData
from test_manager.model.models import (
    Environment, Notification, Project, TestCase, TestCaseGroup, TestReport,
    TestResult, TestRun, TestSuite, TestSuiteCase, TestSuiteGroup, TestSuiteRun,
)
from test_manager.model.schedule import ScheduledTask, TaskExecutionLog
from test_manager.model.ui_models import (
    UITestResult, UITestRun, UITestSession, UITestStep, UITestSuite, UITestSuiteCase,
)
from test_manager.model.visitor import VisitorLog

__all__ = [
    'DatabaseConnection', 'EmailConfig', 'MockData', 'Environment',
    'Notification', 'Project', 'TestCase', 'TestCaseGroup', 'TestReport',
    'TestResult', 'TestRun', 'TestSuite', 'TestSuiteCase', 'TestSuiteGroup',
    'TestSuiteRun', 'ScheduledTask', 'TaskExecutionLog', 'UITestResult',
    'UITestRun', 'UITestSession', 'UITestStep', 'UITestSuite', 'UITestSuiteCase',
    'VisitorLog',
]
