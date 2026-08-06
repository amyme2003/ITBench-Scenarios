"""
Configuration management for agentic investigation evaluation.

Reads all values from environment variables. In AWX, these are injected by
the WatsonX credential type and the workflow extra_vars — no .env file is needed.
"""

import os


class Config:
    """Configuration class for environment variables."""

    # Instana API Configuration
    INSTANA_URL: str = os.getenv("INSTANA_URL", "")
    API_TOKEN: str = os.getenv("API_TOKEN", "")

    # WatsonX AI Configuration
    WATSONX_API_KEY: str = os.getenv("WATSONX_API_KEY", "")
    WATSONX_PROJECT_ID: str = os.getenv("WATSONX_PROJECT_ID", "")
    WATSONX_URL: str = os.getenv("WATSONX_URL", "https://us-south.ml.cloud.ibm.com")

    # LLM Parameters
    # max_new_tokens is set high because the JSON output itself can be large.
    # The previous default of 1024 caused truncation mid-reasoning on chat models.
    LLM_DECODING_METHOD: str = os.getenv("LLM_DECODING_METHOD", "greedy")
    LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.0"))
    LLM_MAX_NEW_TOKENS: int = int(os.getenv("LLM_MAX_NEW_TOKENS", "4096"))
    LLM_REPETITION_PENALTY: float = float(os.getenv("LLM_REPETITION_PENALTY", "1.0"))
    LLM_TOP_P: float = float(os.getenv("LLM_TOP_P", "1.0"))

    @classmethod
    def validate(cls) -> tuple:
        """
        Validate that required configuration is present.

        Returns:
            Tuple of (is_valid, list_of_missing_vars)
        """
        missing = []

        if not cls.INSTANA_URL:
            missing.append("INSTANA_URL")
        if not cls.API_TOKEN:
            missing.append("API_TOKEN")
        if not cls.WATSONX_API_KEY:
            missing.append("WATSONX_API_KEY")
        if not cls.WATSONX_PROJECT_ID:
            missing.append("WATSONX_PROJECT_ID")

        return (len(missing) == 0, missing)

    @classmethod
    def get_llm_params(cls) -> dict:
        """Get LLM generation parameters as a dictionary."""
        return {
            "decoding_method": cls.LLM_DECODING_METHOD,
            "temperature": cls.LLM_TEMPERATURE,
            "max_new_tokens": cls.LLM_MAX_NEW_TOKENS,
            "repetition_penalty": cls.LLM_REPETITION_PENALTY,
            "top_p": cls.LLM_TOP_P,
        }


# Singleton instance
config = Config()
