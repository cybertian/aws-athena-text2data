from typing import Any

from dify_plugin import ToolProvider
from dify_plugin.errors.tool import ToolProviderCredentialValidationError


class AwsAthenaText2dataProvider(ToolProvider):
    def _validate_credentials(self, credentials: dict[str, Any]) -> None:
         pass
        #try:
        #    """
        #    IMPLEMENT YOUR VALIDATION HERE
        #    """
        #except Exception as e:
        #    raise ToolProviderCredentialValidationError(str(e))
