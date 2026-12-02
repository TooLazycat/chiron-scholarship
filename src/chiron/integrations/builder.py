"""Versioned local adapter for the public CHIRON operations."""

from inspect import Parameter, signature
from pathlib import Path

from ..core import ChironError
from ..service import Chiron
from .public_api import public_operations

CONTRACT = "chiron.public/v1"


class BuilderAdapter:
    """Translate a builder's JSON request into read-only CHIRON operations."""

    def __init__(self, data_dir: Path):
        try:
            from pydantic import ConfigDict, create_model
        except ImportError as exc:
            raise ChironError("BUILDER_DEPENDENCY", "Install the CHIRON MCP dependencies") from exc
        self.handlers = public_operations(Chiron(data_dir, public_read_only=True))
        self.inputs = {}
        for name, handler in self.handlers.items():
            fields = {
                key: (field.annotation, ... if field.default is Parameter.empty else field.default)
                for key, field in signature(handler).parameters.items()
            }
            self.inputs[name] = create_model(
                name, __config__=ConfigDict(extra="forbid", strict=True), **fields
            )

    def contract(self) -> dict:
        return {
            "contract": CONTRACT,
            "access": "public_read_only",
            "operations": [
                {
                    "name": name,
                    "description": handler.__doc__.strip(),
                    "input_schema": self.inputs[name].model_json_schema(),
                }
                for name, handler in self.handlers.items()
            ],
        }

    def call(self, request: dict) -> dict:
        if not isinstance(request, dict) or request.keys() != {
            "contract",
            "operation",
            "arguments",
        }:
            raise ChironError("INVALID_REQUEST", "Supply contract, operation and arguments")
        if request["contract"] != CONTRACT:
            raise ChironError("UNSUPPORTED_CONTRACT", "Choose a supported public contract version")
        name = request["operation"]
        if not isinstance(name, str) or name not in self.handlers:
            raise ChironError("UNKNOWN_OPERATION", "Unknown public operation")
        try:
            arguments = self.inputs[name].model_validate(request["arguments"]).model_dump()
            value = self.handlers[name](**arguments)
        except ValueError as exc:
            raise ChironError("INVALID_ARGUMENTS", "Invalid public operation arguments") from exc
        return {"contract": CONTRACT, "operation": name, "result": value}
