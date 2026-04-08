# tools/athena_execute_sql.py
from dify_plugin import Tool
from typing import Any
from collections.abc import Generator
from dify_plugin.entities.tool import ToolInvokeMessage
from utils.alchemy_db_client import execute_sql, validate_sql, extract_sql
import json
from datetime import datetime, date
from decimal import Decimal
import csv
from io import StringIO
import re

class AthenaExecuteSqlTool(Tool):
    def _invoke(self, tool_parameters: dict[str, Any]) -> Generator[ToolInvokeMessage, None, None]:
        raw_sql = tool_parameters.get("sql")
        if not raw_sql:
            yield self.create_text_message("Error: SQL statement cannot be empty.")
            return

        sql = extract_sql(raw_sql)

        if self._contains_risk_commands(sql):
            yield self.create_text_message("Error: SQL statement contains risky operations (e.g., DROP, DELETE, UPDATE) and is prohibited.")
            return
        
        # Validate the SQL
        is_valid, error_message = validate_sql(
            db_type=tool_parameters['db_type'],
            database=tool_parameters['database'],
            username=tool_parameters['aws_access_key_id'],
            password=tool_parameters['aws_secret_access_key'],
            sql=sql,
            region_name=tool_parameters['region_name'],
            s3_staging_dir=tool_parameters['s3_staging_dir'],
            http_proxy=tool_parameters.get('http_proxy')
        )

        if not is_valid:
            yield self.create_text_message(f"Error: SQL validation failed.\nReason: {error_message}")
            return

        try:
            result = execute_sql(
                db_type=tool_parameters['db_type'],
                host=None, # Athena不需要
                port=None, # Athena不需要
                database=tool_parameters['database'],
                username=tool_parameters['aws_access_key_id'],
                password=tool_parameters['aws_secret_access_key'],
                sql=sql,
                params="",
                region_name=tool_parameters['region_name'],
                s3_staging_dir=tool_parameters['s3_staging_dir'],
                http_proxy=tool_parameters.get('http_proxy')
            )

            if not result or (isinstance(result, dict) and result.get("rowcount", -1) == 0):
                yield self.create_text_message("Query successful, but no data was found.")
                return

            result_format = tool_parameters.get("result_format", "json")
            
            if result_format == 'json':
                yield self.create_json_message({
                        "status": "success",
                        "result": result
                    }  
                )    
            elif result_format == 'csv':
                yield self._handle_csv(result)
            elif result_format == 'html':
                yield self._handle_html(result)
            else: # Default to text
                message_text = json.dumps(result, ensure_ascii=False, default=self._custom_serializer, indent=2)
                yield self.create_text_message(message_text)
                
        except Exception as e:
            yield self.create_text_message(f"Database operation failed: {str(e)}")

    def _handle_csv(self, data: list[dict]) -> ToolInvokeMessage:
        output = StringIO()
        if not data:
            return self.create_text_message("No data to format as CSV.")
        
        writer = csv.DictWriter(output, fieldnames=data[0].keys())
        writer.writeheader()
        for row in data:
            writer.writerow({k: self._custom_serializer(v) for k, v in row.items()})
        
        return self.create_blob_message(
            output.getvalue().encode('utf-8-sig'),
            meta={'mime_type': 'text/csv; charset=utf-8-sig', 'filename': 'result.csv'}
        )

    def _handle_html(self, data: list[dict]) -> ToolInvokeMessage:
        if not data:
            return self.create_text_message("No data to format as HTML.")
            
        html = ["<table border='1' style='border-collapse: collapse; width: 100%;'>"]
        html.append("<tr style='background-color: #f2f2f2;'>" + "".join(f"<th style='padding: 8px; border: 1px solid #ddd;'>{col}</th>" for col in data[0].keys()) + "</tr>")
        for row in data:
            html.append("<tr>" + "".join(f"<td style='padding: 8px; border: 1px solid #ddd;'>{self._custom_serializer(val)}</td>" for val in row.values()) + "</tr>")
        html.append("</table>")
        
        return self.create_blob_message(
            "".join(html).encode('utf-8'),
            meta={'mime_type': 'text/html', 'filename': 'result.html'}
        )

    def _custom_serializer(self, obj: Any) -> Any:
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        if isinstance(obj, Decimal):
            return float(obj)
        if obj is None:
            return ""
        return str(obj)

    def _contains_risk_commands(self, sql: str) -> bool:
        sql_statement = re.sub(r'/\*.*?\*/|--.*', '', sql, flags=re.DOTALL).strip()
        # 只允许以 SELECT 或 WITH 开头 (大小写不敏感)
        return not re.match(r'^\s*(SELECT|WITH)\b', sql_statement, re.IGNORECASE)