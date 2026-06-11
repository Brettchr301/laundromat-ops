"""Claude API structured extraction using tool_use."""

import json
import logging

import anthropic

from app.config import get_settings
from app.extract.base import BaseExtractor
from app.extract.schemas import (
    ExtractionResult,
    UtilityBillExtraction,
    BankStatementExtraction,
    CardSystemExtraction,
    PayrollExtraction,
)
from app.extract.prompts import utility_bill, bank_statement, card_system, payroll
from app.extract.confidence import score_extraction

logger = logging.getLogger(__name__)

# Map document_type -> (schema class, prompt module)
TYPE_MAP = {
    "utility_bill": (UtilityBillExtraction, utility_bill),
    "bank_statement": (BankStatementExtraction, bank_statement),
    "card_system": (CardSystemExtraction, card_system),
    "payroll": (PayrollExtraction, payroll),
}

# Build tool definitions from Pydantic schemas
def _build_tool(name: str, schema_class) -> dict:
    return {
        "name": name,
        "description": f"Extract structured {name} data from the document.",
        "input_schema": schema_class.model_json_schema(),
    }


class LLMExtractor(BaseExtractor):
    """Uses Claude API with tool_use to extract structured data."""

    def __init__(self, client=None, model=None):
        settings = get_settings()
        self.client = client or anthropic.Anthropic(api_key=settings.anthropic_api_key)
        self.model = model or getattr(settings, "llm_model", "claude-sonnet-4-20250514")

    def extract(
        self, document_text: str, document_type: str, subtype: str
    ) -> ExtractionResult:
        if document_type not in TYPE_MAP:
            return ExtractionResult(
                document_type=document_type,
                extraction_method="llm",
                errors=[f"Unknown document type: {document_type}"],
                confidence_score=0.0,
            )

        schema_class, prompt_module = TYPE_MAP[document_type]
        tool_name = f"extract_{document_type}"

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4096,
                system=prompt_module.SYSTEM,
                tools=[_build_tool(tool_name, schema_class)],
                tool_choice={"type": "tool", "name": tool_name},
                messages=[
                    {
                        "role": "user",
                        "content": prompt_module.build_prompt(document_text, subtype or ""),
                    }
                ],
            )
        except anthropic.RateLimitError:
            logger.warning("Claude API rate limited, will retry via Celery")
            raise
        except anthropic.APIError as e:
            logger.error("Claude API error: %s", e)
            return ExtractionResult(
                document_type=document_type,
                extraction_method="llm",
                errors=[f"API error: {e}"],
                confidence_score=0.0,
            )

        # Parse tool_use response
        errors = []
        data = None
        for block in response.content:
            if block.type == "tool_use" and block.name == tool_name:
                try:
                    data = schema_class.model_validate(block.input)
                except Exception as e:
                    errors.append(f"Schema validation failed: {e}")

        if data is None and not errors:
            errors.append("No tool_use block found in response")

        result = ExtractionResult(
            document_type=document_type,
            data=data,
            extraction_method="llm",
            errors=errors,
        )
        result.confidence_score = score_extraction(result)
        return result
