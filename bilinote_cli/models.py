#!/usr/bin/env python3
"""
Data models for BiliNote CLI API communication.

This module defines the data models used for API requests and responses
between the CLI and the BiliNote backend service.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Union, Final
from datetime import datetime
from enum import Enum


# Backend TaskStatus enum - exact copy from backend/app/enmus/task_status_enums.py
class TaskStatus(str, Enum):
    """Task execution status enumeration - matches backend exactly."""
    PENDING = "PENDING"
    PARSING = "PARSING"
    DOWNLOADING = "DOWNLOADING"
    TRANSCRIBING = "TRANSCRIBING"
    SUMMARIZING = "SUMMARIZING"
    FORMATTING = "FORMATTING"
    SAVING = "SAVING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    NOT_FOUND = "NOT_FOUND"

    @classmethod
    def description(cls, status: str) -> str:
        """Get Chinese description for status - matches backend implementation."""
        desc_map = {
            cls.PENDING: "排队中",
            cls.PARSING: "解析链接",
            cls.DOWNLOADING: "下载中",
            cls.TRANSCRIBING: "转录中",
            cls.SUMMARIZING: "总结中",
            cls.FORMATTING: "格式化中",
            cls.SAVING: "保存中",
            cls.SUCCESS: "完成",
            cls.FAILED: "失败",
            cls.NOT_FOUND: "任务不存在",
        }
        return desc_map.get(status, "未知状态")


# Status categorization constants - extracted from hardcoded values
FINAL_STATUSES: Final[frozenset[str]] = frozenset([
    TaskStatus.SUCCESS,
    TaskStatus.FAILED,
    TaskStatus.NOT_FOUND
])

PROCESSING_STATUSES: Final[frozenset[str]] = frozenset([
    TaskStatus.PENDING,
    TaskStatus.PARSING,
    TaskStatus.DOWNLOADING,
    TaskStatus.TRANSCRIBING,
    TaskStatus.SUMMARIZING,
    TaskStatus.FORMATTING,
    TaskStatus.SAVING
])

ERROR_STATUSES: Final[frozenset[str]] = frozenset([
    TaskStatus.FAILED,
    TaskStatus.NOT_FOUND
])

SUCCESS_STATUSES: Final[frozenset[str]] = frozenset([
    TaskStatus.SUCCESS
])

# Progress mapping - Maps backend status to approximate progress percentage
PROGRESS_MAP: Final[Dict[str, int]] = {
    TaskStatus.PENDING: 5,
    TaskStatus.PARSING: 15,
    TaskStatus.DOWNLOADING: 35,
    TaskStatus.TRANSCRIBING: 65,
    TaskStatus.SUMMARIZING: 85,
    TaskStatus.FORMATTING: 95,
    TaskStatus.SAVING: 99,
    TaskStatus.SUCCESS: 100,
    TaskStatus.FAILED: 0,
    TaskStatus.NOT_FOUND: 0
}

# Display mapping - Maps backend status to UI display information
PHASE_DISPLAY_MAP: Final[Dict[str, Dict[str, str]]] = {
    TaskStatus.PENDING: {
        'icon': '⏳',
        'color': 'yellow',
        'description': '排队中'
    },
    TaskStatus.PARSING: {
        'icon': '🔍',
        'color': 'blue',
        'description': '解析链接'
    },
    TaskStatus.DOWNLOADING: {
        'icon': '⬇️',
        'color': 'blue',
        'description': '下载中'
    },
    TaskStatus.TRANSCRIBING: {
        'icon': '🎤',
        'color': 'magenta',
        'description': '转录中'
    },
    TaskStatus.SUMMARIZING: {
        'icon': '🤖',
        'color': 'green',
        'description': '总结中'
    },
    TaskStatus.FORMATTING: {
        'icon': '📝',
        'color': 'cyan',
        'description': '格式化中'
    },
    TaskStatus.SAVING: {
        'icon': '💾',
        'color': 'cyan',
        'description': '保存中'
    },
    TaskStatus.SUCCESS: {
        'icon': '✅',
        'color': 'bright_green',
        'description': '完成'
    },
    TaskStatus.FAILED: {
        'icon': '❌',
        'color': 'red',
        'description': '失败'
    },
    TaskStatus.NOT_FOUND: {
        'icon': '❓',
        'color': 'red',
        'description': '任务不存在'
    }
}

# Status utility functions - type-safe with clear error messages
def is_final_status(status: str) -> bool:
    """Check if status represents task completion (success or failure)."""
    return status in FINAL_STATUSES


def is_processing_status(status: str) -> bool:
    """Check if status represents ongoing processing."""
    return status in PROCESSING_STATUSES


def is_error_status(status: str) -> bool:
    """Check if status represents an error condition."""
    return status in ERROR_STATUSES


def is_success_status(status: str) -> bool:
    """Check if status represents successful completion."""
    return status in SUCCESS_STATUSES


def validate_status(status: str) -> None:
    """Validate status is a known backend status value - fail fast on invalid."""
    if status not in [s.value for s in TaskStatus]:
        raise ValueError(
            f"Unknown task status: {status}. "
            f"Backend must return one of: {[s.value for s in TaskStatus]}. "
            f"This indicates a backend API change or network corruption."
        )


def get_status_display_info(status: str) -> Dict[str, str]:
    """Get display information for status - icon, color, description."""
    validate_status(status)  # Fail fast on invalid status
    display_info = PHASE_DISPLAY_MAP.get(status)
    if display_info is None:
        raise ValueError(
            f"No display mapping for status: {status}. "
            f"This should never happen if status validation is working. "
            f"Check validate_status() is called before display."
        )
    return display_info


def get_status_progress(status: str) -> int:
    """Get approximate progress percentage for status."""
    validate_status(status)  # Fail fast on invalid status
    return PROGRESS_MAP.get(status, 0)


def get_status_color(status: str) -> str:
    """Get display color for status - no fallback."""
    return get_status_display_info(status)['color']


def get_status_icon(status: str) -> str:
    """Get display icon for status - no fallback."""
    return get_status_display_info(status)['icon']


def get_status_description(status: str) -> str:
    """Get Chinese description for status - no fallback."""
    return get_status_display_info(status)['description']


class ProviderType(str, Enum):
    """AI provider type enumeration."""
    OPENAI = "openai"
    DEEPSEEK = "deepseek"
    QWEN = "qwen"
    CUSTOM = "custom"


@dataclass
class GenerateNoteRequest:
    """
    Request model for note generation API.
    
    Contains all parameters needed to generate a video note
    through the backend API.
    """
    video_url: str
    platform: str
    quality: str = "medium"
    model_name: str = "gpt-4o-mini"
    provider_id: Optional[str] = None
    screenshot: bool = False
    link: bool = False
    format: List[str] = field(default_factory=lambda: ["markdown"])
    style: Optional[str] = None
    extras: Optional[str] = None
    video_understanding: bool = False
    video_interval: int = 0
    grid_size: List[int] = field(default_factory=lambda: [2, 2])
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert request to dictionary for API serialization."""
        return {
            "video_url": self.video_url,
            "platform": self.platform,
            "quality": self.quality,
            "model_name": self.model_name,
            "provider_id": self.provider_id,
            "screenshot": self.screenshot,
            "link": self.link,
            "format": self.format,
            "style": self.style,
            "extras": self.extras,
            "video_understanding": self.video_understanding,
            "video_interval": self.video_interval,
            "grid_size": self.grid_size
        }


@dataclass
class TaskResponse:
    """
    Response model for task creation API.
    
    Contains task ID and initial status information.
    """
    task_id: str
    status: str
    message: Optional[str] = None
    created_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TaskResponse':
        """Create TaskResponse from API response dictionary."""
        return cls(
            task_id=data["task_id"],
            status=data["status"],
            message=data.get("message"),
            created_at=data.get("created_at")
        )


@dataclass
class TaskStatusResponse:
    """
    Response model for task status API.
    
    Contains current task status and progress information.
    """
    task_id: str
    status: str
    progress: Optional[int] = None
    message: Optional[str] = None
    error_message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'TaskStatusResponse':
        """Create TaskStatusResponse from API response dictionary."""
        return cls(
            task_id=data["task_id"],
            status=data["status"],
            progress=data.get("progress"),
            message=data.get("message"),
            error_message=data.get("error_message"),
            result=data.get("result"),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at")
        )


@dataclass
class TaskResult:
    """
    Complete task result with generated content.
    
    Contains the final result of a completed note generation task.
    """
    task_id: str
    status: str
    markdown: Optional[str] = None
    json_data: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    created_at: Optional[str] = None
    completed_at: Optional[str] = None
    
    @classmethod
    def from_task_status(cls, status_response: TaskStatusResponse) -> 'TaskResult':
        """Create TaskResult from TaskStatusResponse."""
        result_data = status_response.result or {}
        return cls(
            task_id=status_response.task_id,
            status=status_response.status,
            markdown=result_data.get("markdown"),
            json_data=result_data.get("json_data"),
            error_message=status_response.error_message,
            created_at=status_response.created_at,
            completed_at=status_response.updated_at
        )


@dataclass
class Provider:
    """
    AI provider model.
    
    Represents an AI service provider configuration.
    """
    id: str
    name: str
    type: str
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    config: Dict[str, Any] = field(default_factory=dict)
    is_active: bool = True
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Provider':
        """Create Provider from API response dictionary."""
        return cls(
            id=data["id"],
            name=data["name"],
            type=data["type"],
            api_key=data.get("api_key"),
            base_url=data.get("base_url"),
            config=data.get("config", {}),
            is_active=data.get("is_active", True),
            created_at=data.get("created_at"),
            updated_at=data.get("updated_at")
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert provider to dictionary for API serialization."""
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "config": self.config,
            "is_active": self.is_active
        }


@dataclass
class ProviderRequest:
    """
    Request model for provider creation.
    
    Contains provider configuration data for API requests.
    """
    name: str
    type: str
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    config: Dict[str, Any] = field(default_factory=dict)
    is_active: bool = True
    rate_limit: Optional[int] = None
    timeout: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert request to dictionary for API serialization."""
        return {
            "name": self.name,
            "type": self.type,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "config": self.config,
            "is_active": self.is_active,
            "rate_limit": self.rate_limit,
            "timeout": self.timeout
        }


@dataclass
class ProviderUpdateRequest:
    """
    Request model for provider updates.
    
    Contains partial provider configuration data for API requests.
    """
    name: Optional[str] = None
    type: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    is_active: Optional[bool] = None
    rate_limit: Optional[int] = None
    timeout: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert request to dictionary for API serialization."""
        return {k: v for k, v in {
            "name": self.name,
            "type": self.type,
            "api_key": self.api_key,
            "base_url": self.base_url,
            "config": self.config,
            "is_active": self.is_active,
            "rate_limit": self.rate_limit,
            "timeout": self.timeout
        }.items() if v is not None}


@dataclass
class Model:
    """
    AI model representation.
    
    Represents an available AI model from a provider.
    """
    id: str
    name: str
    provider_id: str
    provider_name: str
    description: Optional[str] = None
    capabilities: List[str] = field(default_factory=list)
    is_available: bool = True
    created_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Model':
        """Create Model from API response dictionary."""
        return cls(
            id=data["id"],
            name=data["name"],
            provider_id=data["provider_id"],
            provider_name=data["provider_name"],
            description=data.get("description"),
            capabilities=data.get("capabilities", []),
            is_available=data.get("is_available", True),
            created_at=data.get("created_at")
        )


@dataclass
class ModelRequest:
    """
    Request model for model creation.
    
    Contains model configuration data for API requests.
    """
    name: str
    provider_id: str
    description: Optional[str] = None
    capabilities: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert request to dictionary for API serialization."""
        return {
            "name": self.name,
            "provider_id": self.provider_id,
            "description": self.description,
            "capabilities": self.capabilities
        }


@dataclass
class HealthStatus:
    """
    Backend service health status.
    
    Contains information about backend service availability and status.
    """
    status: str
    version: Optional[str] = None
    uptime: Optional[int] = None
    database_status: Optional[str] = None
    services: Dict[str, str] = field(default_factory=dict)
    timestamp: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'HealthStatus':
        """Create HealthStatus from API response dictionary."""
        return cls(
            status=data["status"],
            version=data.get("version"),
            uptime=data.get("uptime"),
            database_status=data.get("database_status"),
            services=data.get("services", {}),
            timestamp=data.get("timestamp")
        )


@dataclass
class APIError:
    """
    API error response model.
    
    Represents error information returned by the API.
    """
    error: str
    message: str
    code: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    timestamp: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'APIError':
        """Create APIError from API response dictionary."""
        return cls(
            error=data["error"],
            message=data["message"],
            code=data.get("code"),
            details=data.get("details"),
            timestamp=data.get("timestamp")
        )


@dataclass
class ConnectionTestResult:
    """
    Provider connection test result.
    
    Contains results of testing a provider connection.
    """
    success: bool
    message: str
    response_time: Optional[float] = None
    error_details: Optional[Dict[str, Any]] = None
    tested_at: Optional[str] = None
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ConnectionTestResult':
        """Create ConnectionTestResult from API response dictionary."""
        return cls(
            success=data["success"],
            message=data["message"],
            response_time=data.get("response_time"),
            error_details=data.get("error_details"),
            tested_at=data.get("tested_at")
        )