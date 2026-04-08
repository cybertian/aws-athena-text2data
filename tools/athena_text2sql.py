# tools/athena_text2sql.py
from collections.abc import Generator
from typing import Any
from dify_plugin import Tool
from dify_plugin.entities.tool import ToolInvokeMessage
from dify_plugin.entities.model.llm import LLMModelConfig
from dify_plugin.entities.model.message import SystemPromptMessage, UserPromptMessage
from utils.alchemy_db_client import get_db_schema, format_schema_dsl, validate_sql, extract_sql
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
        prompt_loader = PromptLoader()
        context = {
            'db_type': 'Athena',
            'meta_data': dsl_text,
            'database': tool_parameters['database']
        }
        
        system_prompt = prompt_loader.get_prompt(
            db_type='athena',
            context=context,
            limit=tool_parameters.get('limit', 100),
            user_custom_prompt=tool_parameters.get('custom_prompt', '')
        )
        
        model_info = tool_parameters.get('model')
        response = self.session.model.llm.invoke(
            model_config=LLMModelConfig(
                provider=model_info.get('provider'),
                model=model_info.get('model'),
                mode=model_info.get('mode'),
                completion_params=model_info.get('completion_params')
            ),
            prompt_messages=[
                SystemPromptMessage(content=system_prompt),
                UserPromptMessage(content=f"User requirement: {tool_parameters['query']}")
            ],
            stream=False
        )
        
        raw_sql = response.message.content.strip()
        sql_statement = extract_sql(raw_sql)

        # Validate the generated SQL
        is_valid, error_message = validate_sql(
            db_type=tool_parameters['db_type'],
            database=tool_parameters['database'],
            username=tool_parameters['aws_access_key_id'],
            password=tool_parameters['aws_secret_access_key'],
            sql=sql_statement,
            region_name=tool_parameters['region_name'],
            s3_staging_dir=tool_parameters['s3_staging_dir'],
            http_proxy=tool_parameters.get('http_proxy')
        )

        if not is_valid:
            yield self.create_text_message(f"Generated SQL is invalid.\nError: {error_message}\nSQL: {sql_statement}")
        else:
            yield self.create_text_message(sql_statement)