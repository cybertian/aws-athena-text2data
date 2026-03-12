# tools/athena_text2sql.py
from collections.abc import Generator
from typing import Any
from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.entities.model.llm import LLMModelConfig
from dify_plugin.entities.model.message import SystemPromptMessage, UserPromptMessage
from utils.alchemy_db_client import get_db_schema, format_schema_dsl
from utils.prompt_loader import PromptLoader

class AthenaText2SqlTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage]:
        # 从工具参数中获取 Athena 连接信息
        meta_data = get_db_schema(
            db_type=tool_parameters['db_type'],
            host=None,  # Athena不需要
            port=None,  # Athena不需要
            database=tool_parameters['database'],
            username=tool_parameters['aws_access_key_id'],
            password=tool_parameters['aws_secret_access_key'],
            table_names=tool_parameters.get('table_names'),
            region_name=tool_parameters['region_name'],
            s3_staging_dir=tool_parameters['s3_staging_dir'],
            http_proxy=tool_parameters.get('http_proxy')
        )
        
        dsl_text = format_schema_dsl(meta_data, with_type=True, with_comment=True) # Athena通常没有注释
        #dsl_text = meta_data
                
        yield self.create_text_message(dsl_text)