import os
import re
import boto3
from typing import Any
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from botocore.config import Config

APP_VERSION = "0.2.0-athena"

def _get_athena_engine(
    database: str,
    username: str,
    password: str,
    region_name: str,
    s3_staging_dir: str,
    http_proxy: str | None = None
) -> Engine:
    if http_proxy:
        proxy_config = Config(
            region_name=region_name,
            proxies={'http': http_proxy, 'https': http_proxy}
        )
    else:
        proxy_config = Config(region_name=region_name)

    endpoint_url = f"https://athena.{region_name}.amazonaws.com.cn" if region_name.startswith('cn-') else None

    conn_str = (
        'awsathena+rest://:@/?'
        f's3_staging_dir={s3_staging_dir}'
        f'&schema_name={database}'
        f'&aws_access_key_id={username}'
        f'&aws_secret_access_key={password}'
        f'&region_name={region_name}'
    )
    if endpoint_url:
        conn_str += f'&endpoint_url={endpoint_url}'

    return create_engine(
        conn_str,
        connect_args={
            "botocore_config": proxy_config,
        }
    )

def extract_sql(sql_text: str) -> str:
    """
    Extract SQL from markdown code blocks if present.
    """
    sql_match = re.search(r'```(?:sql)?\s*(.*?)\s*```', sql_text, re.DOTALL | re.IGNORECASE)
    if sql_match:
        return sql_match.group(1).strip()
    return sql_text.strip()

def get_db_schema(
    db_type: str,
    host: str | None,
    port: int | None,
    database: str,
    username: str,
    password: str,
    table_names: str | None = None,
    region_name: str | None = None,
    s3_staging_dir: str | None = None,
    http_proxy: str | None = None
) -> dict[str, Any] | None:
    engine = None
    try:
        if db_type.lower() != 'athena':
            raise ValueError("当前函数仅支持 Athena 数据源")

        if not all([username, password, region_name, s3_staging_dir, database]):
            raise ValueError("对于 Athena, 必须提供 AK, SK, Region, S3 Staging Dir 和 Schema Name")

        engine = _get_athena_engine(
            database=database,
            username=username,
            password=password,
            region_name=region_name,
            s3_staging_dir=s3_staging_dir,
            http_proxy=http_proxy
        )

        with engine.connect() as conn:
            tables_sql = text("""
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_schema = :schema
            """)
            result = conn.execute(tables_sql, {"schema": database})
            all_tables = [row._mapping['table_name'] for row in result]

            target_tables = all_tables
            if table_names:
                requested = [t.strip() for t in table_names.split(',')]
                target_tables = [t for t in requested if t in all_tables]

            final_result = {}
            for table in target_tables:
                table_info = {
                    "comment": "",
                    "columns": []
                }

                columns_sql = text("""
                    SELECT column_name, data_type, comment
                    
                    FROM information_schema.columns
                    WHERE table_schema = :schema AND table_name = :table
                """)

                try:
                    col_result = conn.execute(columns_sql, {"schema": database, "table": table})
                except Exception as e:
                    print(f"Warning: failed to get columns for {database}.{table} - {e}")
                    continue
               
                for row in col_result:
                    col = row._mapping
                    table_info["columns"].append({
                        "name": col["column_name"],
                        "type": col["data_type"],
                        "comment": col.get("comment") or ""  
                    })

                full_table_name = f"{database}.{table}"
                final_result[full_table_name] = table_info

            return final_result

    except SQLAlchemyError as e:
        raise ValueError(f"获取数据库元数据失败: {str(e)}")
    finally:
        if engine:
            engine.dispose()

def validate_sql(
    db_type: str,
    database: str,
    username: str,
    password: str,
    sql: str,
    region_name: str | None = None,
    s3_staging_dir: str | None = None,
    http_proxy: str | None = None
) -> tuple[bool, str | None]:
    """
    Validate SQL query using Athena's EXPLAIN statement.
    Returns (is_valid, error_message).
    """
    engine = None
    try:
        if db_type.lower() != 'athena':
            return True, None # Skip validation for non-athena

        engine = _get_athena_engine(
            database=database,
            username=username,
            password=password,
            region_name=region_name,
            s3_staging_dir=s3_staging_dir,
            http_proxy=http_proxy
        )

        with engine.begin() as conn:
            # Using EXPLAIN to validate the query without executing it
            # Remove any trailing semicolon as EXPLAIN might fail with it in some versions
            clean_sql = sql.strip().rstrip(';')
            conn.execute(text(f"EXPLAIN {clean_sql}"))
            return True, None

    except SQLAlchemyError as e:
        return False, str(e)
    except Exception as e:
        return False, str(e)
    finally:
        if engine:
            engine.dispose()

def format_schema_dsl(schema: dict[str, Any], with_type: bool = True, with_comment: bool = False) -> str:
    """
    Compress database table structure into DSL format
    :param schema: Structure returned by get_db_schema
    :param with_type: Whether to keep field types
    :param with_comment: Whether to keep field comments
    :return: Compressed DSL string
    """
    type_aliases = {
        'INTEGER': 'i', 'INT': 'i', 'BIGINT': 'i', 'SMALLINT': 'i', 'TINYINT': 'i',
        'VARCHAR': 's', 'TEXT': 's', 'CHAR': 's',
        'DATETIME': 'dt', 'TIMESTAMP': 'dt', 'DATE': 'dt',
        'DECIMAL': 'f', 'NUMERIC': 'f', 'FLOAT': 'f', 'DOUBLE': 'f',
        'BOOLEAN': 'b', 'BOOL': 'b',
        'JSON': 'j'
    }
    lines = []
    for table_name, table_data in schema.items():
        column_parts = []

        for col in table_data['columns']:
            parts = [col['name']]
            if with_type:
                raw_type = col['type'].split('(')[0].upper()
                col_type = type_aliases.get(raw_type, raw_type.lower())
                parts.append(col_type)
            if with_comment and col.get('comment'):
                parts.append(f"# {col['comment']}")
            column_parts.append(":".join(parts))

        # Build table comment
        if with_comment and table_data.get('comment'):
            lines.append(f"# {table_data['comment']}")
        lines.append(f"T:{table_name}({', '.join(column_parts)})")

    return "\n".join(lines)

def execute_sql(
    db_type: str,
    host: str | None,
    port: int | None,
    database: str,
    username: str,
    password: str,
    sql: str,
    params: dict[str, Any] | None = None,
    region_name: str | None = None,
    s3_staging_dir: str | None = None,
    http_proxy: str | None = None
) -> list[dict[str, Any]] | dict[str, Any] | None:
    engine = None
    try:
        if db_type.lower() != 'athena':
            raise ValueError("当前函数仅支持 Athena 数据源")

        if not all([username, password, region_name, s3_staging_dir, database]):
            raise ValueError("对于 Athena, 必须提供 AK, SK, Region, S3 Staging Dir 和 Schema Name")

        engine = _get_athena_engine(
            database=database,
            username=username,
            password=password,
            region_name=region_name,
            s3_staging_dir=s3_staging_dir,
            http_proxy=http_proxy
        )

        with engine.begin() as conn:
            result_proxy = conn.execute(text(sql), params or {})
            if result_proxy.returns_rows:
                return [dict(row._mapping) for row in result_proxy.fetchall()]
            else:
                return {"rowcount": result_proxy.rowcount}

    except SQLAlchemyError as e:
        raise ValueError(f"数据库操作失败: {str(e)}")
    finally:
        if engine:
            engine.dispose()
