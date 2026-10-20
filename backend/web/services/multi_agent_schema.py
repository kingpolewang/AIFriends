"""Check deployment schema before creating rooms or querying run state."""
import time

from django.db import connection
from rest_framework.exceptions import APIException

from web.models.collaboration import MultiAgentMessage, MultiAgentParticipant, MultiAgentRoom, MultiAgentRun


class MultiAgentSchemaNotReady(APIException):
    status_code = 503
    default_code = 'database_migration_required'

    def __init__(self):
        super().__init__({'code': self.default_code,
                          'result': '多 Agent 服务尚未完成数据库升级，请联系管理员执行数据库迁移后重试。'})


def require_multi_agent_schema():
    # Cache successful checks on the thread-local connection. Failed checks are
    # retried, so the service recovers as soon as migrations have been applied.
    if getattr(connection, '_multi_agent_schema_valid_until', 0) > time.monotonic():
        return
    models = (MultiAgentRoom, MultiAgentParticipant, MultiAgentRun, MultiAgentMessage)
    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor))
        for model in models:
            table = model._meta.db_table
            if table not in tables:
                raise MultiAgentSchemaNotReady()
            columns = {column.name for column in connection.introspection.get_table_description(cursor, table)}
            if not {field.column for field in model._meta.local_fields}.issubset(columns):
                raise MultiAgentSchemaNotReady()
    connection._multi_agent_schema_valid_until = time.monotonic() + 30
