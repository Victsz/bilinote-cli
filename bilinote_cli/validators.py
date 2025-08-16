#!/usr/bin/env python3
"""
Input validation and sanitization for BiliNote CLI.

This module provides validation functions for user input, command arguments,
and configuration values to ensure data integrity and security.
"""

import re
import os
import urllib.parse
from pathlib import Path
from typing import Any, List, Optional, Union, Dict
from .exceptions import ValidationError


class URLValidator:
    """Validator for video URLs with loose validation approach."""
    
    # Supported platforms and their URL patterns
    PLATFORM_PATTERNS = {
        'bilibili': [
            r'https?://(?:www\.)?bilibili\.com/video/[A-Za-z0-9]+',
            r'https?://(?:www\.)?b23\.tv/[A-Za-z0-9]+',
            r'https?://(?:m\.)?bilibili\.com/video/[A-Za-z0-9]+',
        ],
        'youtube': [
            r'https?://(?:www\.)?youtube\.com/watch\?v=[A-Za-z0-9_-]+',
            r'https?://(?:www\.)?youtu\.be/[A-Za-z0-9_-]+',
            r'https?://(?:m\.)?youtube\.com/watch\?v=[A-Za-z0-9_-]+',
        ],
        'douyin': [
            r'https?://(?:www\.)?douyin\.com/video/[0-9]+',
            r'https?://(?:v\.)?douyin\.com/[A-Za-z0-9]+',
        ],
        'kuaishou': [
            r'https?://(?:www\.)?kuaishou\.com/short-video/[0-9]+',
            r'https?://(?:v\.)?kuaishou\.com/[A-Za-z0-9]+',
        ],
        'xiaoyuzhoufm': [
            r'https?://(?:www\.)?xiaoyuzhou\.fm/episode/[A-Za-z0-9-]+',
        ]
    }
    
    @classmethod
    def validate_url(cls, url: str, platform: Optional[str] = None) -> bool:
        
        """
        Validate video URL with loose validation.
        
        Args:
            url: URL to validate
            platform: Expected platform (optional, will auto-detect if None)
            
        Returns:
            True if URL appears valid
            
        Raises:
            ValidationError: If URL is invalid
        """
        if not url or not isinstance(url, str):
            raise ValidationError(
                "URL cannot be empty",
                field_name="url",
                field_value=url
            )
        
        # Basic URL structure validation
        try:
            parsed = urllib.parse.urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                raise ValidationError(
                    "URL must include protocol (http/https) and domain",
                    field_name="url",
                    field_value=url
                )
            
            # Only allow http/https protocols for video URLs
            if parsed.scheme not in ['http', 'https']:
                raise ValidationError(
                    "URL must use http or https protocol",
                    field_name="url",
                    field_value=url
                )
        except ValidationError:
            # Re-raise validation errors as-is
            raise
        except Exception as e:
            raise ValidationError(
                f"Invalid URL format: {str(e)}",
                field_name="url",
                field_value=url
            )
        
        # Platform-specific validation if platform is specified
        if platform:
            try:
                if platform not in cls.PLATFORM_PATTERNS:
                    raise ValidationError(
                        f"Unsupported platform: {platform}",
                        field_name="platform",
                        field_value=platform
                    )
            
                # patterns = cls.PLATFORM_PATTERNS[platform]
                # if not any(re.match(pattern, url, re.IGNORECASE) for pattern in patterns):
                #     raise ValidationError(
                #         f"URL does not match expected pattern for platform '{platform}'",
                #         field_name="url",
                #         field_value=url
                #     )
            except ValidationError as e:
                print(f"Warn: {e}")
        return True
    
    @classmethod
    def detect_platform(cls, url: str) -> Optional[str]:
        """
        Auto-detect platform from URL.
        
        Args:
            url: URL to analyze
            
        Returns:
            Detected platform name or None if not recognized
        """
        for platform, patterns in cls.PLATFORM_PATTERNS.items():
            if any(re.match(pattern, url, re.IGNORECASE) for pattern in patterns):
                return platform
        return 'bilibili'


class FilePathValidator:
    """Validator for file paths and permissions."""
    
    @staticmethod
    def validate_output_path(path: Union[str, Path], create_dirs: bool = True) -> Path:
        """
        Validate output file path and ensure directory exists.
        
        Args:
            path: File path to validate
            create_dirs: Whether to create parent directories
            
        Returns:
            Validated Path object
            
        Raises:
            ValidationError: If path is invalid or inaccessible
        """
        if not path:
            raise ValidationError(
                "Output path cannot be empty",
                field_name="output_path",
                field_value=str(path)
            )
        
        try:
            path_obj = Path(path).resolve()
        except Exception as e:
            raise ValidationError(
                f"Invalid path format: {str(e)}",
                field_name="output_path",
                field_value=str(path)
            )
        
        # Check parent directory
        parent_dir = path_obj.parent
        
        if not parent_dir.exists():
            if create_dirs:
                try:
                    parent_dir.mkdir(parents=True, exist_ok=True)
                except PermissionError:
                    raise ValidationError(
                        f"Permission denied creating directory: {parent_dir}",
                        field_name="output_path",
                        field_value=str(path)
                    )
                except Exception as e:
                    raise ValidationError(
                        f"Failed to create directory: {str(e)}",
                        field_name="output_path",
                        field_value=str(path)
                    )
            else:
                raise ValidationError(
                    f"Parent directory does not exist: {parent_dir}",
                    field_name="output_path",
                    field_value=str(path)
                )
        
        # Check write permissions
        if not os.access(parent_dir, os.W_OK):
            raise ValidationError(
                f"No write permission for directory: {parent_dir}",
                field_name="output_path",
                field_value=str(path)
            )
        
        # Check if file exists and is writable
        if path_obj.exists():
            if not os.access(path_obj, os.W_OK):
                raise ValidationError(
                    f"No write permission for file: {path_obj}",
                    field_name="output_path",
                    field_value=str(path)
                )
        
        return path_obj
    
    @staticmethod
    def validate_config_path(path: Union[str, Path]) -> Path:
        """
        Validate configuration file path.
        
        Args:
            path: Configuration file path
            
        Returns:
            Validated Path object
            
        Raises:
            ValidationError: If path is invalid
        """
        if not path:
            raise ValidationError(
                "Configuration path cannot be empty",
                field_name="config_path",
                field_value=str(path)
            )
        
        try:
            path_obj = Path(path).resolve()
        except Exception as e:
            raise ValidationError(
                f"Invalid configuration path: {str(e)}",
                field_name="config_path",
                field_value=str(path)
            )
        
        # Check if file exists and is readable
        if path_obj.exists():
            if not os.access(path_obj, os.R_OK):
                raise ValidationError(
                    f"No read permission for configuration file: {path_obj}",
                    field_name="config_path",
                    field_value=str(path)
                )
        
        return path_obj


class ParameterValidator:
    """Validator for command parameters and options."""
    
    VALID_PLATFORMS = ['bilibili', 'youtube', 'douyin', 'kuaishou', 'xiaoyuzhoufm', 'local']
    VALID_QUALITIES = ['fast', 'medium', 'slow']
    VALID_FORMATS = ['markdown', 'json', 'txt']
    
    note_styles = [
        {'label': '精简', 'value': 'minimal'},
        {'label': '详细', 'value': 'detailed'},
        {'label': '学术', 'value': 'academic'},
        {"label": '教程',"value": 'tutorial', },
        {'label': '小红书', 'value': 'xiaohongshu'},
        {'label': '生活向', 'value': 'life_journal'},
        {'label': '任务导向', 'value': 'task_oriented'},
        {'label': '商业风格', 'value': 'business'},
        {'label': '会议纪要', 'value': 'meeting_minutes'}
    ]
    VALID_STYLES = [s['value'] for s in note_styles] #['detailed', 'summary', 'outline', 'bullet']
    

    @classmethod
    def validate_platform(cls, platform: str) -> str:
        """
        Validate platform parameter.
        
        Args:
            platform: Platform name to validate
            
        Returns:
            Validated platform name
            
        Raises:
            ValidationError: If platform is invalid
        """
        if not platform:
            raise ValidationError(
                "Platform cannot be empty",
                field_name="platform",
                field_value=platform
            )
        
        platform = platform.lower().strip()
        
        if platform not in cls.VALID_PLATFORMS:
            raise ValidationError(
                f"Invalid platform. Must be one of: {', '.join(cls.VALID_PLATFORMS)}",
                field_name="platform",
                field_value=platform
            )
        
        return platform
    
    @classmethod
    def validate_quality(cls, quality: str) -> str:
        """
        Validate quality parameter.
        
        Args:
            quality: Quality setting to validate
            
        Returns:
            Validated quality setting
            
        Raises:
            ValidationError: If quality is invalid
        """
        if not quality:
            raise ValidationError(
                "Quality cannot be empty",
                field_name="quality",
                field_value=quality
            )
        
        quality = quality.lower().strip()
        
        # if quality not in cls.VALID_QUALITIES:
        #     raise ValidationError(
        #         f"Invalid quality. Must be one of: {', '.join(cls.VALID_QUALITIES)}",
        #         field_name="quality",
        #         field_value=quality
        #     )
        
        return quality
    
    @classmethod
    def validate_formats(cls, formats: List[str]) -> List[str]:
        """
        Validate format list parameter.
        
        Args:
            formats: List of format strings to validate
            
        Returns:
            Validated format list
            
        Raises:
            ValidationError: If any format is invalid
        """
        if not formats:
            return []
        
        validated_formats = []
        for fmt in formats:
            if not fmt:
                continue
            
            fmt = fmt.lower().strip()
            
            if fmt not in cls.VALID_FORMATS:
                raise ValidationError(
                    f"Invalid format '{fmt}'. Must be one of: {', '.join(cls.VALID_FORMATS)}",
                    field_name="format",
                    field_value=fmt
                )
            
            if fmt not in validated_formats:
                validated_formats.append(fmt)
        
        return validated_formats
    
    @classmethod
    def validate_style(cls, style: Optional[str]) -> Optional[str]:
        """
        Validate style parameter.
        
        Args:
            style: Style setting to validate
            
        Returns:
            Validated style setting or None
            
        Raises:
            ValidationError: If style is invalid
        """
        if not style:
            return None
        
        style = style.lower().strip()
        
        if style not in cls.VALID_STYLES:
            raise ValidationError(
                f"Invalid style. Must be one of: {', '.join(cls.VALID_STYLES)}",
                field_name="style",
                field_value=style
            )
        
        return style
    
    @classmethod
    def validate_grid_size(cls, grid_size: List[int]) -> List[int]:
        """
        Validate grid size parameter.
        
        Args:
            grid_size: Grid size dimensions [width, height]
            
        Returns:
            Validated grid size
            
        Raises:
            ValidationError: If grid size is invalid
        """
        if not grid_size:
            return []
        
        if len(grid_size) != 2:
            raise ValidationError(
                "Grid size must have exactly 2 dimensions [width, height]",
                field_name="grid_size",
                field_value=str(grid_size)
            )
        
        width, height = grid_size
        
        if not isinstance(width, int) or not isinstance(height, int):
            raise ValidationError(
                "Grid size dimensions must be integers",
                field_name="grid_size",
                field_value=str(grid_size)
            )
        
        if width < 1 or height < 1:
            raise ValidationError(
                "Grid size dimensions must be positive integers",
                field_name="grid_size",
                field_value=str(grid_size)
            )
        
        if width > 10 or height > 10:
            raise ValidationError(
                "Grid size dimensions cannot exceed 10x10",
                field_name="grid_size",
                field_value=str(grid_size)
            )
        
        return [width, height]
    
    @classmethod
    def validate_video_interval(cls, interval: int) -> int:
        """
        Validate video interval parameter.
        
        Args:
            interval: Video interval in seconds
            
        Returns:
            Validated interval
            
        Raises:
            ValidationError: If interval is invalid
        """
        if not isinstance(interval, int):
            raise ValidationError(
                "Video interval must be an integer",
                field_name="video_interval",
                field_value=str(interval)
            )
        
        if interval < 0:
            raise ValidationError(
                "Video interval cannot be negative",
                field_name="video_interval",
                field_value=str(interval)
            )
        
        if interval > 3600:  # 1 hour max
            raise ValidationError(
                "Video interval cannot exceed 3600 seconds (1 hour)",
                field_name="video_interval",
                field_value=str(interval)
            )
        
        return interval


class ConfigValidator:
    """Validator for configuration values."""
    
    @staticmethod
    def validate_backend_url(url: str) -> str:
        """
        Validate backend URL configuration.
        
        Args:
            url: Backend URL to validate
            
        Returns:
            Validated URL
            
        Raises:
            ValidationError: If URL is invalid
        """
        if not url:
            raise ValidationError(
                "Backend URL cannot be empty",
                field_name="backend_url",
                field_value=url
            )
        
        try:
            parsed = urllib.parse.urlparse(url)
            if not parsed.scheme or not parsed.netloc:
                raise ValidationError(
                    "Backend URL must include protocol (http/https) and domain",
                    field_name="backend_url",
                    field_value=url
                )
            
            if parsed.scheme not in ['http', 'https']:
                raise ValidationError(
                    "Backend URL must use http or https protocol",
                    field_name="backend_url",
                    field_value=url
                )
        except Exception as e:
            raise ValidationError(
                f"Invalid backend URL format: {str(e)}",
                field_name="backend_url",
                field_value=url
            )
        
        # Remove trailing slash for consistency
        return url.rstrip('/')
    
    @staticmethod
    def validate_timeout(timeout: Union[int, float]) -> int:
        """
        Validate timeout configuration.
        
        Args:
            timeout: Timeout value in seconds
            
        Returns:
            Validated timeout as integer
            
        Raises:
            ValidationError: If timeout is invalid
        """
        try:
            timeout_int = int(timeout)
        except (ValueError, TypeError):
            raise ValidationError(
                "Timeout must be a number",
                field_name="timeout",
                field_value=str(timeout)
            )
        
        if timeout_int < 1:
            raise ValidationError(
                "Timeout must be at least 1 second",
                field_name="timeout",
                field_value=str(timeout)
            )
        
        if timeout_int > 3600:  # 1 hour max
            raise ValidationError(
                "Timeout cannot exceed 3600 seconds (1 hour)",
                field_name="timeout",
                field_value=str(timeout)
            )
        
        return timeout_int
    
    @staticmethod
    def validate_output_dir(output_dir: str) -> str:
        """
        Validate output directory configuration.
        
        Args:
            output_dir: Output directory path
            
        Returns:
            Validated output directory path
            
        Raises:
            ValidationError: If path is invalid
        """
        if not output_dir:
            raise ValidationError(
                "Output directory cannot be empty",
                field_name="output_dir",
                field_value=output_dir
            )
        
        try:
            path_obj = Path(output_dir).resolve()
            return str(path_obj)
        except Exception as e:
            raise ValidationError(
                f"Invalid output directory path: {str(e)}",
                field_name="output_dir",
                field_value=output_dir
            )


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename for cross-platform compatibility.
    
    Args:
        filename: Original filename
        
    Returns:
        Sanitized filename safe for file system
    """
    if not filename:
        return "untitled"
    
    # Remove or replace invalid characters
    invalid_chars = r'[<>:"/\\|?*]'
    sanitized = re.sub(invalid_chars, '_', filename)
    
    # Remove control characters
    sanitized = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', sanitized)
    
    # Trim whitespace and dots
    sanitized = sanitized.strip(' .')
    
    # Ensure not empty after sanitization
    if not sanitized:
        return "untitled"
    
    # Limit length
    if len(sanitized) > 255:
        sanitized = sanitized[:255]
    
    return sanitized


def validate_model_name(model_name: str) -> str:
    """
    Validate AI model name.
    
    Args:
        model_name: Model name to validate
        
    Returns:
        Validated model name
        
    Raises:
        ValidationError: If model name is invalid
    """
    if not model_name or not isinstance(model_name, str):
        raise ValidationError(
            "Model name cannot be empty",
            field_name="model_name",
            field_value=str(model_name)
        )
    
    model_name = model_name.strip()
    
    if not model_name:
        raise ValidationError(
            "Model name cannot be empty after trimming",
            field_name="model_name",
            field_value=model_name
        )
    
    # Basic pattern validation (alphanumeric, hyphens, underscores, dots, slashes)
    if not re.match(r'^[a-zA-Z0-9._/-]+$', model_name):
        raise ValidationError(
            "Model name can only contain letters, numbers, dots, hyphens, underscores, and forward slashes",
            field_name="model_name",
            field_value=model_name
        )
    
    if len(model_name) > 100:
        raise ValidationError(
            "Model name cannot exceed 100 characters",
            field_name="model_name",
            field_value=model_name
        )
    
    return model_name


def validate_provider_name(provider_name: str) -> str:
    """
    Validate AI provider name.
    
    Args:
        provider_name: Provider name to validate
        
    Returns:
        Validated provider name
        
    Raises:
        ValidationError: If provider name is invalid
    """
    if not provider_name or not isinstance(provider_name, str):
        raise ValidationError(
            "Provider name cannot be empty",
            field_name="provider_name",
            field_value=str(provider_name)
        )
    
    provider_name = provider_name.strip()
    
    if not provider_name:
        raise ValidationError(
            "Provider name cannot be empty after trimming",
            field_name="provider_name",
            field_value=provider_name
        )
    
    # Basic pattern validation (alphanumeric, hyphens, underscores, spaces)
    if not re.match(r'^[a-zA-Z0-9._\s-]+$', provider_name):
        raise ValidationError(
            "Provider name can only contain letters, numbers, spaces, dots, hyphens, and underscores",
            field_name="provider_name",
            field_value=provider_name
        )
    
    if len(provider_name) > 50:
        raise ValidationError(
            "Provider name cannot exceed 50 characters",
            field_name="provider_name",
            field_value=provider_name
        )
    
    return provider_name