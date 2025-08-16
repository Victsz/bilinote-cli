#!/usr/bin/env python3
"""
Configuration management for BiliNote CLI.

This module provides configuration data models, validation, and management
functionality for the CLI application.
"""

import sys
import os
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Dict, Any, Union
from urllib.parse import urlparse
from datetime import datetime

from .exceptions import ConfigurationError, ValidationError, FileOperationError
from .validators import (
    ConfigValidator,
    ParameterValidator,
    FilePathValidator,
    validate_provider_name,
    validate_model_name
)
from .platform_utils import CrossPlatformUtils


@dataclass
class CLIConfig:
    """
    Configuration data model for BiliNote CLI.
    
    This dataclass contains all configuration options with default values
    and validation support.
    """
    
    # Backend service configuration
    backend_url: str = "http://localhost:8483"
    timeout: int = 30
    
    # Output configuration
    output_dir: str = "./bilinote_output"
    default_quality: str = "medium"
    default_format: List[str] = field(default_factory=lambda: ["markdown"])
    auto_open_result: bool = False
    
    # Generation defaults
    default_screenshot: bool = False
    default_link: bool = False
    default_style: Optional[str] = None
    default_video_understanding: bool = False
    default_video_interval: int = 0
    default_grid_size: List[int] = field(default_factory=lambda: [2, 2])
    
    # Provider and model defaults
    default_provider: Optional[str] = None
    default_model: Optional[str] = None
    
    # CLI behavior configuration
    verbose: bool = False
    quiet: bool = False
    confirm_destructive: bool = True
    max_retries: int = 3
    retry_delay: float = 1.0
    
    # Task monitoring configuration
    poll_interval: int = 2
    show_progress: bool = True
    task_history_limit: int = 100
    
    # File handling configuration
    backup_config: bool = True
    create_output_dirs: bool = True
    overwrite_files: bool = False
    
    def __post_init__(self):
        """Validate configuration after initialization."""
        self.validate()
    
    def validate(self) -> None:
        """
        Validate all configuration values using validators.
        
        Raises:
            ValidationError: If any configuration value is invalid
        """
        try:
            # Validate backend URL
            self.backend_url = ConfigValidator.validate_backend_url(self.backend_url)
            
            # Validate timeout
            self.timeout = ConfigValidator.validate_timeout(self.timeout)
            
            # Validate output directory
            self.output_dir = ConfigValidator.validate_output_dir(self.output_dir)
            
            # Validate default quality
            self.default_quality = ParameterValidator.validate_quality(self.default_quality)
            
            # Validate default format
            self.default_format = ParameterValidator.validate_formats(self.default_format)
            
            # Validate default style if set
            if self.default_style:
                self.default_style = ParameterValidator.validate_style(self.default_style)
            
            # Validate grid size
            self.default_grid_size = ParameterValidator.validate_grid_size(self.default_grid_size)
            
            # Validate video interval
            self.default_video_interval = ParameterValidator.validate_video_interval(self.default_video_interval)
            
            # Validate provider and model names if set
            if self.default_provider:
                self.default_provider = validate_provider_name(self.default_provider)
            
            if self.default_model:
                self.default_model = validate_model_name(self.default_model)
            
            # Validate numeric ranges
            if not isinstance(self.max_retries, int) or self.max_retries < 0:
                raise ValidationError("max_retries must be a non-negative integer")
            
            if not isinstance(self.retry_delay, (int, float)) or self.retry_delay < 0:
                raise ValidationError("retry_delay must be a non-negative number")
            
            if not isinstance(self.poll_interval, int) or self.poll_interval < 1:
                raise ValidationError("poll_interval must be a positive integer")
            
            if not isinstance(self.task_history_limit, int) or self.task_history_limit < 1:
                raise ValidationError("task_history_limit must be a positive integer")
            
            # Check for conflicting options
            if self.verbose and self.quiet:
                raise ValidationError("verbose and quiet options cannot both be enabled")
                
        except ValidationError:
            # Re-raise validation errors as-is
            raise
        except Exception as e:
            # Wrap other exceptions as validation errors
            raise ValidationError(f"Configuration validation failed: {str(e)}")
    
    def to_dict(self) -> Dict[str, Any]:
        """
        Convert configuration to dictionary format.
        
        Returns:
            Dictionary representation of the configuration
        """
        result = {}
        for field_name in self.__dataclass_fields__:
            value = getattr(self, field_name)
            # Convert Path objects to strings for serialization
            if isinstance(value, Path):
                value = str(value)
            result[field_name] = value
        return result
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'CLIConfig':
        """
        Create configuration from dictionary.
        
        Args:
            data: Dictionary containing configuration values
            
        Returns:
            CLIConfig instance
            
        Raises:
            ValidationError: If the data contains invalid values
        """
        # Filter out unknown keys
        valid_fields = set(cls.__dataclass_fields__.keys())
        filtered_data = {k: v for k, v in data.items() if k in valid_fields}
        
        try:
            return cls(**filtered_data)
        except TypeError as e:
            raise ValidationError(f"Invalid configuration data: {e}")
    
    def update(self, **kwargs) -> 'CLIConfig':
        """
        Create a new configuration with updated values.
        
        Args:
            **kwargs: Configuration values to update
            
        Returns:
            New CLIConfig instance with updated values
            
        Raises:
            ValidationError: If any updated value is invalid
        """
        current_dict = self.to_dict()
        current_dict.update(kwargs)
        return self.from_dict(current_dict)


class ConfigManager:
    """
    Configuration file management with cross-platform support.
    
    Handles loading, saving, and managing configuration files with
    backup and recovery mechanisms.
    """
    
    CONFIG_FILENAME = "config.json"
    BACKUP_SUFFIX = ".backup"
    
    def __init__(self, config_path: Optional[Path] = None):
        """
        Initialize configuration manager.
        
        Args:
            config_path: Custom path to configuration file (optional)
        """
        self._config_path = config_path
        self._config_dir = None
        if config_path is None:
            self._ensure_config_directory()
    
    def _ensure_config_directory(self) -> None:
        """Ensure configuration directory exists."""
        config_dir = self.get_config_dir()
        try:
            config_dir.mkdir(parents=True, exist_ok=True)
            # Set appropriate permissions (readable/writable by owner only)
            if sys.platform != "win32":
                config_dir.chmod(0o700)
        except Exception as e:
            raise FileOperationError(
                f"Failed to create configuration directory: {e}",
                file_path=str(config_dir),
                operation="mkdir"
            )
    
    def get_config_dir(self) -> Path:
        """
        Get configuration directory path using cross-platform detection.
        
        Returns:
            Path to configuration directory
        """
        if self._config_dir is not None:
            return self._config_dir
        
        self._config_dir = CrossPlatformUtils.get_config_directory()
        return self._config_dir
    
    def get_config_path(self) -> Path:
        """
        Get full path to configuration file.
        
        Returns:
            Path to configuration file
        """
        if self._config_path is not None:
            return self._config_path
        
        return self.get_config_dir() / self.CONFIG_FILENAME
    
    def config_exists(self) -> bool:
        """
        Check if configuration file exists.
        
        Returns:
            True if configuration file exists, False otherwise
        """
        return self.get_config_path().exists()
    
    def load_config(self) -> CLIConfig:
        """
        Load configuration from file.
        
        Returns:
            CLIConfig instance with loaded configuration
            
        Raises:
            ConfigurationError: If configuration loading fails
        """
        config_path = self.get_config_path()
        
        # If config file doesn't exist, return default configuration
        if not config_path.exists():
            return CLIConfig()
        
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Validate that data is a dictionary
            if not isinstance(data, dict):
                raise ConfigurationError(
                    "Configuration file contains invalid data format",
                    config_path=str(config_path)
                )
            
            # Remove metadata if present
            if '_metadata' in data:
                del data['_metadata']
            
            return CLIConfig.from_dict(data)
            
        except json.JSONDecodeError as e:
            raise ConfigurationError(
                f"Configuration file contains invalid JSON: {e}",
                config_path=str(config_path)
            )
        except FileNotFoundError:
            # This shouldn't happen due to exists() check, but handle it
            return CLIConfig()
        except Exception as e:
            raise ConfigurationError(
                f"Failed to load configuration: {e}",
                config_path=str(config_path)
            )
    
    def save_config(self, config: CLIConfig, create_backup: bool = True) -> None:
        """
        Save configuration to file.
        
        Args:
            config: Configuration to save
            create_backup: Whether to create backup before saving
            
        Raises:
            ConfigurationError: If configuration saving fails
        """
        config_path = self.get_config_path()
        
        # Validate configuration before saving
        try:
            config.validate()
        except ValidationError as e:
            raise ConfigurationError(f"Cannot save invalid configuration: {e}")
        
        # Ensure directory exists
        if self._config_path is None:
            self._ensure_config_directory()
        
        # Convert config to dictionary and add metadata
        config_data = config.to_dict()
        config_data['_metadata'] = {
            'version': '1.0',
            'created_at': datetime.now().isoformat(),
            'created_by': 'bilinote-cli'
        }
        
        # Write configuration file
        try:
            # Write to temporary file first, then rename for atomic operation
            temp_path = config_path.with_suffix('.tmp')
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)
            
            # Atomic rename
            temp_path.replace(config_path)
            
            # Set appropriate permissions
            if sys.platform != "win32":
                config_path.chmod(0o600)  # Read/write by owner only
                
        except Exception as e:
            # Clean up temporary file if it exists
            temp_path = config_path.with_suffix('.tmp')
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except Exception:
                    pass
            
            raise ConfigurationError(
                f"Failed to save configuration: {e}",
                config_path=str(config_path)
            )
    
    def update_config(self, **kwargs) -> CLIConfig:
        """
        Update specific configuration values.
        
        Args:
            **kwargs: Configuration values to update
            
        Returns:
            Updated configuration
            
        Raises:
            ConfigurationError: If update operation fails
        """
        current_config = self.load_config()
        updated_config = current_config.update(**kwargs)
        self.save_config(updated_config)
        return updated_config
    
    def reset_to_defaults(self, create_backup: bool = True) -> CLIConfig:
        """
        Reset configuration to default values.
        
        Args:
            create_backup: Whether to create backup before resetting
            
        Returns:
            New default configuration
            
        Raises:
            ConfigurationError: If reset operation fails
        """
        default_config = CLIConfig()
        self.save_config(default_config, create_backup=create_backup)
        return default_config
    
    def get_config_info(self) -> Dict[str, Any]:
        """
        Get information about configuration file and directory.
        
        Returns:
            Dictionary containing configuration file information
        """
        config_path = self.get_config_path()
        config_dir = self.get_config_dir()
        
        info = {
            'config_path': str(config_path),
            'config_exists': config_path.exists(),
            'config_dir': str(config_dir),
            'backup_path': str(config_path.with_suffix(config_path.suffix + self.BACKUP_SUFFIX)),
            'backup_exists': config_path.with_suffix(config_path.suffix + self.BACKUP_SUFFIX).exists(),
            'platform': sys.platform
        }
        
        if config_path.exists():
            try:
                stat = config_path.stat()
                info.update({
                    'config_size': stat.st_size,
                    'config_modified': datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    'config_permissions': oct(stat.st_mode)[-3:] if sys.platform != "win32" else "N/A"
                })
            except Exception:
                pass
        
        return info
    
    def validate_config_file(self) -> Dict[str, Any]:
        """
        Validate configuration file and return validation results.
        
        Returns:
            Dictionary containing validation results
        """
        result = {
            'valid': False,
            'errors': [],
            'warnings': [],
            'config_exists': False,
            'backup_available': False
        }
        
        config_path = self.get_config_path()
        result['config_exists'] = config_path.exists()
        result['backup_available'] = config_path.with_suffix(config_path.suffix + self.BACKUP_SUFFIX).exists()
        
        if not config_path.exists():
            result['warnings'].append("Configuration file does not exist, will use defaults")
            result['valid'] = True  # Default config is valid
            return result
        
        try:
            config = self.load_config()
            config.validate()
            result['valid'] = True
        except ConfigurationError as e:
            result['errors'].append(f"Configuration error: {e.message}")
        except ValidationError as e:
            result['errors'].append(f"Validation error: {e.message}")
        except Exception as e:
            result['errors'].append(f"Unexpected error: {str(e)}")
        
        return result
        return updated_config