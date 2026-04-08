
import sys
from unittest.mock import MagicMock, patch

# Mocking external dependencies before importing the module under test
sys.modules['dify_plugin'] = MagicMock()
sys.modules['dify_plugin.entities.tool'] = MagicMock()
sys.modules['dify_plugin.entities.model.llm'] = MagicMock()
sys.modules['dify_plugin.entities.model.message'] = MagicMock()

from utils.alchemy_db_client import validate_sql, extract_sql
from sqlalchemy.exc import SQLAlchemyError

def test_validate_sql_success():
    with patch('utils.alchemy_db_client.create_engine') as mock_create_engine:
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine

        # Test success case
        is_valid, error = validate_sql(
            'athena', 'db', 'user', 'pass', 'SELECT * FROM table',
            region_name='us-east-1', s3_staging_dir='s3://test'
        )
        assert is_valid is True
        assert error is None

        # Check if endpoint_url was NOT added for non-cn region
        args, kwargs = mock_create_engine.call_args
        conn_str = args[0]
        assert 'endpoint_url' not in conn_str
        print("test_validate_sql_success passed")

def test_validate_sql_china_region():
    with patch('utils.alchemy_db_client.create_engine') as mock_create_engine:
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine

        # Test China region
        is_valid, error = validate_sql(
            'athena', 'db', 'user', 'pass', 'SELECT * FROM table',
            region_name='cn-north-1', s3_staging_dir='s3://test'
        )
        assert is_valid is True

        # Check if endpoint_url was added for cn region
        args, kwargs = mock_create_engine.call_args
        conn_str = args[0]
        assert 'endpoint_url=https://athena.cn-north-1.amazonaws.com.cn' in conn_str
        print("test_validate_sql_china_region passed")

def test_validate_sql_failure():
    with patch('utils.alchemy_db_client.create_engine') as mock_create_engine:
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine

        # Mocking connection to raise SQLAlchemyError when execute is called
        mock_conn = MagicMock()
        mock_engine.begin.return_value.__enter__.return_value = mock_conn
        mock_conn.execute.side_effect = SQLAlchemyError("Syntax error near 'FROM'")

        is_valid, error = validate_sql(
            'athena', 'db', 'user', 'pass', 'SELECT * table',
            region_name='us-east-1', s3_staging_dir='s3://test'
        )
        assert is_valid is False
        assert "Syntax error" in error
        print("test_validate_sql_failure passed")

def test_extract_sql():
    # Case 1: Simple SQL
    assert extract_sql("SELECT * FROM table") == "SELECT * FROM table"

    # Case 2: Markdown wrapped
    assert extract_sql("```sql\nSELECT * FROM table\n```") == "SELECT * FROM table"

    # Case 3: Markdown wrapped without 'sql' tag
    assert extract_sql("```\nSELECT * FROM table\n```") == "SELECT * FROM table"

    # Case 4: Text around markdown
    assert extract_sql("Here is the SQL:\n```sql\nSELECT * FROM table\n```\nHope it helps!") == "SELECT * FROM table"
    print("test_extract_sql passed")

if __name__ == "__main__":
    try:
        test_validate_sql_success()
        test_validate_sql_china_region()
        test_validate_sql_failure()
        test_extract_sql()
        print("All tests passed!")
    except Exception as e:
        print(f"Tests failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
