#!/usr/bin/env python3
"""
Exception classes for BiliNote CLI.

This module defines the exception hierarchy used throughout the CLI application
with fail-fast error handling support, error codes, and user-friendly formatting.
"""

import logging
import sys
from typing import Optional, Dict, Any
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

# Initialize console for error display
console = Console(stderr=True)

# Error code constants
class ErrorCodes:
    """Error codes for programmatic error handling."""
    GENERAL_ERROR = 1
    API_CONNECTION_ERROR = 2
    CONFIGURATION_ERROR = 3
    TASK_EXECUTION_ERROR = 4
    VALIDATION_ERROR = 5
    FILE_OPERATION_ERROR = 6
    PROVIDER_ERROR = 7
    MODEL_ERROR = 8
    PLATFORM_ERROR = 9


class BiliNoteCLIError(Exception):
    """
    Base exception for CLI errors with fail-fast behavior.
    
    All CLI-specific exceptions should inherit from this class to ensure
    consistent error handling and exit codes.
    """
    
    def __init__(
        self, 
        message: str, 
        exit_code: int = ErrorCodes.GENERAL_ERROR,
        error_code: str = "CLI_ERROR",
        details: Optional[Dict[str, Any]] = None,
        suggestions: Optional[list] = None
    ):
        """
        Initialize CLI error.
        
        Args:
            message: Human-readable error message
            exit_code: Exit code for the application
            error_code: Programmatic error code
            details: Additional error details for debugging
            suggestions: List of suggested solutions
        """
        self.message = message
        self.exit_code = exit_code
        self.error_code = error_code
        self.details = details or {}
        self.suggestions = suggestions or []
        super().__init__(message)
    
    def format_error(self, verbose: bool = False) -> str:
        """
        Format error message for display.
        
        Args:
            verbose: Include detailed information
            
        Returns:
            Formatted error message
        """
        lines = [f"Error: {self.message}"]
        
        if self.error_code:
            lines.append(f"Code: {self.error_code}")
        
        if verbose and self.details:
            lines.append("Details:")
            for key, value in self.details.items():
                lines.append(f"  {key}: {value}")
        
        if self.suggestions:
            lines.append("Suggestions:")
            for suggestion in self.suggestions:
                lines.append(f"  • {suggestion}")
        
        return "\n".join(lines)
    
    def display_error(self, verbose: bool = False) -> None:
        """
        Display formatted error message using Rich console.
        
        Args:
            verbose: Include detailed information
        """
        error_text = Text()
        error_text.append("Error: ", style="bold red")
        error_text.append(self.message, style="red")
        
        panel_content = [error_text]
        
        if self.error_code:
            code_text = Text()
            code_text.append("Code: ", style="bold yellow")
            code_text.append(self.error_code, style="yellow")
            panel_content.append(code_text)
        
        if verbose and self.details:
            details_text = Text()
            details_text.append("Details:\n", style="bold blue")
            for key, value in self.details.items():
                details_text.append(f"  {key}: {value}\n", style="blue")
            panel_content.append(details_text)
        
        if self.suggestions:
            suggestions_text = Text()
            suggestions_text.append("Suggestions:\n", style="bold green")
            for suggestion in self.suggestions:
                suggestions_text.append(f"  • {suggestion}\n", style="green")
            panel_content.append(suggestions_text)
        
        # Combine all content
        combined_text = Text()
        for i, content in enumerate(panel_content):
            if i > 0:
                combined_text.append("\n")
            combined_text.append_text(content)
        
        console.print(Panel(combined_text, title="BiliNote CLI Error", border_style="red"))
    
    def log_error(self, logger: Optional[logging.Logger] = None) -> None:
        """
        Log error details for debugging.
        
        Args:
            logger: Logger instance to use (creates default if None)
        """
        if logger is None:
            logger = logging.getLogger(__name__)
        
        # Create log data without conflicting keys
        log_data = {
            "cli_error_code": self.error_code,
            "cli_exit_code": self.exit_code,
            "cli_details": self.details
        }
        
        logger.error(f"CLI Error: {self.error_code} - {self.message}", extra=log_data)


class APIConnectionError(BiliNoteCLIError):
    """
    Backend API connection failed.
    
    Raised when the CLI cannot connect to the BiliNote backend service
    or when API requests fail due to network issues.
    """
    
    def __init__(self, message: str, url: str = None, status_code: int = None):
        """
        Initialize API connection error.
        
        Args:
            message: Error description
            url: The URL that failed (optional)
            status_code: HTTP status code if available (optional)
        """
        self.url = url
        self.status_code = status_code
        
        details = {}
        if url:
            details["url"] = url
        if status_code:
            details["status_code"] = status_code
        
        suggestions = [
            "Check if the backend service is running",
            "Verify the backend URL in configuration",
            "Check your network connection"
        ]
        
        if status_code == 404:
            suggestions.append("Verify the API endpoint exists")
        elif status_code == 401:
            suggestions.append("Check your authentication credentials")
        elif status_code == 500:
            suggestions.append("Check backend service logs for errors")
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.API_CONNECTION_ERROR,
            error_code="API_CONNECTION_ERROR",
            details=details,
            suggestions=suggestions
        )


class ConfigurationError(BiliNoteCLIError):
    """
    Configuration file or settings error.
    
    Raised when there are issues with configuration file loading,
    parsing, or when configuration values are invalid.
    """
    
    def __init__(self, message: str, config_path: str = None):
        """
        Initialize configuration error.
        
        Args:
            message: Error description
            config_path: Path to the problematic config file (optional)
        """
        self.config_path = config_path
        
        details = {}
        if config_path:
            details["config_path"] = config_path
        
        suggestions = [
            "Check configuration file syntax",
            "Use 'bilinote config show' to view current settings",
            "Use 'bilinote config reset' to restore defaults"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.CONFIGURATION_ERROR,
            error_code="CONFIGURATION_ERROR",
            details=details,
            suggestions=suggestions
        )


class TaskExecutionError(BiliNoteCLIError):
    """
    Task execution failed.
    
    Raised when a note generation task or other background operation
    fails during execution.
    """
    
    def __init__(self, message: str, task_id: str = None, task_status: str = None):
        """
        Initialize task execution error.
        
        Args:
            message: Error description
            task_id: ID of the failed task (optional)
            task_status: Current status of the task (optional)
        """
        self.task_id = task_id
        self.task_status = task_status
        
        details = {}
        if task_id:
            details["task_id"] = task_id
        if task_status:
            details["task_status"] = task_status
        
        suggestions = [
            "Check task status with 'bilinote task status <task_id>'",
            "Review backend service logs for detailed error information",
            "Try generating the note again with different parameters"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.TASK_EXECUTION_ERROR,
            error_code="TASK_EXECUTION_ERROR",
            details=details,
            suggestions=suggestions
        )


class TaskNotFoundError(BiliNoteCLIError):
    """
    Task not found.
    
    Raised when trying to access a task that doesn't exist.
    """
    
    def __init__(self, message: str, task_id: str = None):
        """
        Initialize task not found error.
        
        Args:
            message: Error description
            task_id: ID of the task that was not found (optional)
        """
        self.task_id = task_id
        
        details = {}
        if task_id:
            details["task_id"] = task_id
        
        suggestions = [
            "Check that the task ID is correct",
            "Use 'bilinote task history' to see available tasks",
            "Make sure the task was created successfully"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.TASK_EXECUTION_ERROR,
            error_code="TASK_NOT_FOUND_ERROR",
            details=details,
            suggestions=suggestions
        )


class ValidationError(BiliNoteCLIError):
    """
    Input validation failed.
    
    Raised when user input, command arguments, or configuration values
    fail validation checks.
    """
    
    def __init__(self, message: str, field_name: str = None, field_value: str = None):
        """
        Initialize validation error.
        
        Args:
            message: Error description
            field_name: Name of the field that failed validation (optional)
            field_value: Value that failed validation (optional)
        """
        self.field_name = field_name
        self.field_value = field_value
        
        details = {}
        if field_name:
            details["field_name"] = field_name
        if field_value:
            details["field_value"] = str(field_value)
        
        suggestions = [
            "Check the command help with --help for valid options",
            "Verify input format and requirements",
            "Use 'bilinote config show' to check current configuration"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.VALIDATION_ERROR,
            error_code="VALIDATION_ERROR",
            details=details,
            suggestions=suggestions
        )


class FileOperationError(BiliNoteCLIError):
    """
    File system operation failed.
    
    Raised when file or directory operations fail, such as when
    creating output directories or saving results.
    """
    
    def __init__(self, message: str, file_path: str = None, operation: str = None):
        """
        Initialize file operation error.
        
        Args:
            message: Error description
            file_path: Path to the file that caused the error (optional)
            operation: Type of operation that failed (optional)
        """
        self.file_path = file_path
        self.operation = operation
        
        details = {}
        if file_path:
            details["file_path"] = file_path
        if operation:
            details["operation"] = operation
        
        suggestions = [
            "Check file and directory permissions",
            "Verify the target directory exists and is writable",
            "Ensure sufficient disk space is available"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.FILE_OPERATION_ERROR,
            error_code="FILE_OPERATION_ERROR",
            details=details,
            suggestions=suggestions
        )


class ProviderError(BiliNoteCLIError):
    """
    AI provider configuration or connection error.
    
    Raised when there are issues with AI model providers,
    such as invalid API keys or unavailable services.
    """
    
    def __init__(self, message: str, provider_name: str = None, provider_type: str = None):
        """
        Initialize provider error.
        
        Args:
            message: Error description
            provider_name: Name of the problematic provider (optional)
            provider_type: Type of the provider (optional)
        """
        self.provider_name = provider_name
        self.provider_type = provider_type
        
        details = {}
        if provider_name:
            details["provider_name"] = provider_name
        if provider_type:
            details["provider_type"] = provider_type
        
        suggestions = [
            "Check provider API key and credentials",
            "Verify provider service is available",
            "Use 'bilinote provider test <name>' to test connection",
            "Review provider configuration with 'bilinote provider list'"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.PROVIDER_ERROR,
            error_code="PROVIDER_ERROR",
            details=details,
            suggestions=suggestions
        )


class ModelError(BiliNoteCLIError):
    """
    AI model configuration or availability error.
    
    Raised when there are issues with AI models, such as
    unavailable models or invalid model configurations.
    """
    
    def __init__(self, message: str, model_name: str = None, provider_name: str = None):
        """
        Initialize model error.
        
        Args:
            message: Error description
            model_name: Name of the problematic model (optional)
            provider_name: Name of the model's provider (optional)
        """
        self.model_name = model_name
        self.provider_name = provider_name
        
        details = {}
        if model_name:
            details["model_name"] = model_name
        if provider_name:
            details["provider_name"] = provider_name
        
        suggestions = [
            "Check if the model is available for your provider",
            "Use 'bilinote model list' to see available models",
            "Verify the model name spelling and case",
            "Check provider documentation for supported models"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.MODEL_ERROR,
            error_code="MODEL_ERROR",
            details=details,
            suggestions=suggestions
        )


class PlatformError(BiliNoteCLIError):
    """
    Platform-specific operation failed.
    
    Raised when platform-specific operations fail, such as
    terminal setup, file system operations, or platform detection.
    """
    
    def __init__(self, message: str, platform: str = None, operation: str = None):
        """
        Initialize platform error.
        
        Args:
            message: Error description
            platform: Platform where the error occurred (optional)
            operation: Operation that failed (optional)
        """
        self.platform = platform
        self.operation = operation
        
        details = {}
        if platform:
            details["platform"] = platform
        if operation:
            details["operation"] = operation
        
        suggestions = [
            "Check if your platform is supported",
            "Verify system requirements are met",
            "Try running with elevated privileges if needed",
            "Check platform-specific documentation"
        ]
            
        super().__init__(
            message, 
            exit_code=ErrorCodes.PLATFORM_ERROR,
            error_code="PLATFORM_ERROR",
            details=details,
            suggestions=suggestions
        )


def handle_cli_error(error: Exception, verbose: bool = False) -> None:
    """
    Global error handler for CLI errors.
    
    Args:
        error: The exception to handle
        verbose: Whether to show detailed error information
    """
    if isinstance(error, BiliNoteCLIError):
        error.display_error(verbose=verbose)
        error.log_error()
        sys.exit(error.exit_code)
    else:
        # Handle unexpected errors
        console.print(f"[red]Unexpected error: {str(error)}[/red]") 
        import traceback
        console.print(f"[red]{traceback.format_exc()}[/red]")
        
           
        sys.exit(ErrorCodes.GENERAL_ERROR)