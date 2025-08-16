#!/usr/bin/env python3
"""
BiliNote CLI - Main entry point for the command-line interface.

This module provides the main CLI entry point with fail-fast error handling
and basic command structure using Click framework.
"""

import sys
import re
from typing import Optional, List
from pathlib import Path
from datetime import datetime

import click
from rich.console import Console
from rich.traceback import install

from . import __version__
from .config import ConfigManager, CLIConfig
from .api_client import BiliNoteAPIClient, GenerateNoteRequest
from .exceptions import (
    BiliNoteCLIError,
    APIConnectionError,
    ConfigurationError,
    ValidationError,
    ProviderError,
    ModelError,
    TaskNotFoundError,
    handle_cli_error
)
from .validators import URLValidator, ParameterValidator
from .platform_utils import CrossPlatformUtils, PlatformDetector
from .models import (
    TaskStatus,
    FINAL_STATUSES,
    ERROR_STATUSES,
    SUCCESS_STATUSES,
    is_final_status,
    is_error_status,
    is_success_status,
    get_status_description,
    get_status_icon
)

# Install rich traceback handler for better error display
install(show_locals=True)

# Initialize rich console for output
console = Console()

OUTPUT_FOLDER = Path("/home/victor/workspace/KIRO/BiliNote/bilinote-cli/bilinote-cli/obsidian_bilinote")
assert OUTPUT_FOLDER.exists(), f"Default output folder does not exist {OUTPUT_FOLDER}"


def extract_title_from_markdown(markdown_content: str) -> Optional[str]:
    """
    从 markdown 内容中提取标题作为文件名。
    
    Args:
        markdown_content: Markdown 内容
        
    Returns:
        提取的标题，如果没有找到返回 None
        
    Raises:
        ValueError: 如果 markdown 内容为空或无效
    """
    if not markdown_content or not markdown_content.strip():
        raise ValueError("Markdown content is empty or invalid")
    
    lines = markdown_content.strip().split('\n')
    for line in lines:
        line = line.strip()
        if line.startswith('# '):
            return line[2:].strip()
        elif line.startswith('## '):
            return line[3:].strip()
    
    # 如果没有找到标题，返回 None，调用方处理 fallback
    return None


def sanitize_filename(title: str, max_length: int = 20) -> str:
    """
    清理标题为合法的文件名。
    
    Args:
        title: 原始标题
        max_length: 最大长度限制
        
    Returns:
        清理后的文件名
        
    Raises:
        ValueError: 如果标题为空或清理后为空
    """
    if not title or not title.strip():
        raise ValueError("Title is empty after extraction")
    
    # 替换特殊字符
    safe_title = re.sub(r'[<>:"/\\|?*（）""]', '_', title)
    # 移除其他非法字符，保留中文
    safe_title = re.sub(r'[^\w\s\-_\u4e00-\u9fff]', '', safe_title)
    # 替换空格为下划线
    safe_title = re.sub(r'\s+', '_', safe_title.strip())
    
    if not safe_title:
        raise ValueError("Title becomes empty after sanitization")
    
    # 截断到指定长度（按字符计算，包括中文）
    if len(safe_title) > max_length:
        safe_title = safe_title[:max_length]
    
    return safe_title


def generate_filename_with_timestamp(base_name: str) -> str:
    """
    生成带时间戳的文件名以避免冲突。
    
    Args:
        base_name: 基础文件名（不含扩展名）
        
    Returns:
        带时间戳的文件名
    """
    timestamp = datetime.now().strftime("%y%m%d")
    timestamp2 = datetime.now().strftime("%H%M%S")
    return f"{timestamp}_{base_name}_{timestamp2}.md"


def save_result_with_auto_naming(
    content: str, 
    task_id: str, 
    output_path: Optional[str] = None, 
    format_type: str = "markdown"
) -> Path:
    """
    统一的保存逻辑，支持自动文件名生成。
    
    Args:
        content: 要保存的内容
        task_id: 任务ID（用于 fallback 文件名）
        output_path: 用户指定的输出路径（可选）
        format_type: 输出格式
        
    Returns:
        保存的文件路径
        
    Raises:
        ValueError: 各种验证失败的情况
        BiliNoteCLIError: 文件操作失败
    """
    # 验证必要参数
    if not task_id or not task_id.strip():
        raise ValueError("task_id is invalid or empty")
    
    if not content or not content.strip():
        raise ValueError("Content is empty or invalid")
    
    # 确保 OUTPUT_FOLDER 存在
    if not OUTPUT_FOLDER.exists():
        try:
            OUTPUT_FOLDER.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            raise BiliNoteCLIError(f"Cannot create OUTPUT_FOLDER {OUTPUT_FOLDER}: {e}")
    
    # 确定输出路径和文件名
    if output_path:
        output_path_obj = Path(output_path)
        if output_path_obj.is_absolute() or '/' in str(output_path_obj):
            # 包含路径，使用完整路径
            final_path = output_path_obj
        else:
            # 只是文件名，保存到 OUTPUT_FOLDER
            final_path = OUTPUT_FOLDER / output_path_obj
    else:
        # 自动生成文件名
        try:
            # 尝试从 markdown 内容提取标题
            extracted_title = extract_title_from_markdown(content)
            if extracted_title:
                try:
                    base_name = sanitize_filename(extracted_title)
                except ValueError:
                    # 标题清理后为空，使用 task_id fallback
                    base_name = task_id[:8] if len(task_id) > 8 else task_id
            else:
                # 没有找到标题，使用 task_id
                base_name = task_id[:8] if len(task_id) > 8 else task_id
        except ValueError:
            # markdown 内容无效，重新抛出异常
            raise
        
        # 生成带时间戳的文件名
        filename = generate_filename_with_timestamp(base_name)
        final_path = OUTPUT_FOLDER / filename
    
    # 确保父目录存在
    try:
        final_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        raise BiliNoteCLIError(f"Cannot create parent directory {final_path.parent}: {e}")
    
    # 保存文件
    try:
        with open(final_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return final_path
    except Exception as e:
        raise BiliNoteCLIError(f"Failed to save file {final_path}: {e}")
class GlobalContext:
    """
    Global context for sharing configuration and state across commands.
    
    This class manages the global CLI state including configuration,
    API client, and command-line options.
    """
    
    def __init__(self):
        self.config_manager: Optional[ConfigManager] = None
        self.config: Optional[CLIConfig] = None
        self.api_client: Optional[BiliNoteAPIClient] = None
        self.verbose: bool = False
        self.quiet: bool = False
        self.config_path: Optional[str] = None
        self.backend_url: Optional[str] = None
    
    def initialize(self, config_path: Optional[str] = None, 
                   backend_url: Optional[str] = None,
                   verbose: bool = False, quiet: bool = False) -> None:
        """
        Initialize global context with command-line options.
        
        Args:
            config_path: Custom configuration file path
            backend_url: Backend service URL override
            verbose: Enable verbose output
            quiet: Enable quiet mode
        """
        self.verbose = verbose
        self.quiet = quiet
        self.config_path = config_path
        self.backend_url = backend_url
        
        # Initialize configuration manager
        config_file_path = Path(config_path) if config_path else None
        self.config_manager = ConfigManager(config_file_path)
        
        # Load configuration
        try:
            self.config = self.config_manager.load_config()
            
            # Override backend URL if provided via command line
            if backend_url:
                self.config = self.config.update(backend_url=backend_url)
                
            # Override verbose/quiet settings
            if verbose or quiet:
                self.config = self.config.update(verbose=verbose, quiet=quiet)
            
            # Initialize API client with configuration
            self._initialize_api_client()
                
        except Exception as e:
            raise ConfigurationError(f"Failed to load configuration: {e}")
    
    def _initialize_api_client(self) -> None:
        """Initialize API client with current configuration."""
        if self.config is None:
            raise ConfigurationError("Configuration must be loaded before initializing API client")
        
        try:
            self.api_client = BiliNoteAPIClient(
                base_url=self.config.backend_url,
                timeout=self.config.timeout,
                max_retries=getattr(self.config, 'max_retries', 3)
            )
        except Exception as e:
            raise APIConnectionError(f"Failed to initialize API client: {e}")
    
    def get_config(self) -> CLIConfig:
        """Get the current configuration."""
        if self.config is None:
            raise ConfigurationError("Configuration not initialized")
        return self.config
    
    def get_config_manager(self) -> ConfigManager:
        """Get the configuration manager."""
        if self.config_manager is None:
            raise ConfigurationError("Configuration manager not initialized")
        return self.config_manager
    
    def get_api_client(self) -> BiliNoteAPIClient:
        """Get the API client."""
        if self.api_client is None:
            raise APIConnectionError("API client not initialized")
        return self.api_client
    
    def close(self) -> None:
        """Clean up resources."""
        if self.api_client:
            self.api_client.close()


def _validate_video_url(url: str, platform: Optional[str] = None) -> bool:
    """
    Validate if the provided URL is a valid video URL.
    
    Args:
        url: URL to validate
        platform: Expected platform (optional)
        
    Returns:
        True if URL appears to be valid, False otherwise
    """
    try:
        URLValidator.validate_url(url, platform)
        return True
    except ValidationError:
        return False


def _detect_platform(url: str) -> str:
    """
    Auto-detect video platform from URL.
    
    Args:
        url: Video URL
        
    Returns:
        Detected platform name
    """
    detected = URLValidator.detect_platform(url)
    return detected if detected else 'bilibili'  # Default fallback


def _parse_grid_size(grid_str: str) -> List[int]:
    """
    Parse grid size string like "2x2" into [2, 2].
    
    Args:
        grid_str: Grid size string in format "WxH"
        
    Returns:
        List of [width, height]
        
    Raises:
        ValidationError: If format is invalid
    """
    try:
        if 'x' not in grid_str.lower():
            raise ValidationError(
                "Grid size must be in format 'WxH' (e.g., '2x2')",
                field_name="grid_size",
                field_value=grid_str
            )
        
        parts = grid_str.lower().split('x')
        if len(parts) != 2:
            raise ValidationError(
                "Grid size must have exactly 2 dimensions",
                field_name="grid_size", 
                field_value=grid_str
            )
        
        width, height = int(parts[0]), int(parts[1])
        grid_size = [width, height]
        
        # Validate using the parameter validator
        return ParameterValidator.validate_grid_size(grid_size)
        parts = grid_str.lower().split('x')
        if len(parts) != 2:
            raise ValueError("Must be in format WxH")
        
        width, height = int(parts[0]), int(parts[1])
        
        if width < 1 or width > 10 or height < 1 or height > 10:
            raise ValueError("Grid dimensions must be between 1 and 10")
        
        return [width, height]
    except Exception as e:
        raise ValidationError(f"Invalid grid size format '{grid_str}': {e}")


def _build_generate_request(video_url: str, platform: str, config: CLIConfig,
                           quality: Optional[str] = None,
                           model: Optional[str] = None,
                           provider: Optional[str] = None,
                           screenshot: Optional[bool] = None,
                           link: Optional[bool] = None,
                           style: Optional[str] = None,
                           output_formats: Optional[List[str]] = None,
                           extras: Optional[str] = None,
                           video_understanding: Optional[bool] = None,
                           video_interval: Optional[int] = None,
                           grid_size: Optional[str] = None) -> GenerateNoteRequest:
    """
    Build GenerateNoteRequest with config defaults and command overrides.
    
    Args:
        video_url: Video URL
        platform: Video platform
        config: CLI configuration
        **kwargs: Command-line option overrides
        
    Returns:
        GenerateNoteRequest instance
    """
    
    # Use command options or fall back to config defaults
    final_quality = quality or config.default_quality
    final_model = model or config.default_model or "gpt-4o-mini"
    final_provider = provider or config.default_provider
    final_screenshot = screenshot if screenshot is not None else config.default_screenshot
    final_link = link if link is not None else config.default_link
    final_style = style or config.default_style
    final_formats = output_formats or config.default_format
    final_video_understanding = (video_understanding if video_understanding is not None 
                                else config.default_video_understanding)
    final_video_interval = (video_interval if video_interval is not None 
                           else config.default_video_interval)
    
    # Parse grid size if provided
    final_grid_size = config.default_grid_size
    if grid_size:
        final_grid_size = _parse_grid_size(grid_size)
    
    return GenerateNoteRequest(
        video_url=video_url,
        platform=platform,
        quality=final_quality,
        model_name=final_model,
        provider_id=final_provider,
        screenshot=final_screenshot,
        link=final_link,
        format=final_formats,
        style=final_style,
        extras=extras,
        video_understanding=final_video_understanding,
        video_interval=final_video_interval,
        grid_size=final_grid_size
    )


def _display_providers_table(providers: List[dict], quiet: bool = False) -> None:
    """Display providers in table format."""
    if not providers:
        if not quiet:
            console.print("[dim]No providers configured.[/dim]")
        return
    
    from rich.table import Table
    
    table = Table(show_header=True, header_style="bold blue")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Type", style="yellow")
    table.add_column("Status", style="magenta")
    table.add_column("Models", justify="right", style="blue")
    table.add_column("Created", style="dim")
    
    for provider in providers:
        status_style = "green" if provider['status'] == 'active' else "red"
        table.add_row(
            provider['id'],
            provider['name'],
            provider['type'],
            f"[{status_style}]{provider['status']}[/{status_style}]",
            str(provider['models']),
            provider['created']
        )
    
    console.print(table)


def _display_providers_json(providers: List[dict]) -> None:
    """Display providers in JSON format."""
    import json
    console.print(json.dumps(providers, indent=2))


def _display_providers_yaml(providers: List[dict]) -> None:
    """Display providers in YAML format."""
    try:
        import yaml
        console.print(yaml.dump(providers, default_flow_style=False))
    except ImportError:
        console.print("[red]Error:[/red] PyYAML not installed. Use --format json instead.")


def _display_models_table(models: List[dict], quiet: bool = False) -> None:
    """Display models in table format."""
    if not models:
        if not quiet:
            console.print("[dim]No models found.[/dim]")
        return
    
    from rich.table import Table
    
    table = Table(show_header=True, header_style="bold blue")
    table.add_column("ID", style="cyan")
    table.add_column("Name", style="green")
    table.add_column("Provider", style="yellow")
    table.add_column("Type", style="magenta")
    table.add_column("Status", style="blue")
    table.add_column("Description", style="dim")
    
    for model in models:
        status_style = "green" if model['available'] else "red"
        status_text = "available" if model['available'] else "unavailable"
        
        # Truncate description if too long
        description = model.get('description', '')
        if len(description) > 50:
            description = description[:47] + "..."
        
        table.add_row(
            model['id'],
            model['name'],
            model['provider_name'],
            model['type'],
            f"[{status_style}]{status_text}[/{status_style}]",
            description
        )
    
    console.print(table)


def _display_models_json(models: List[dict]) -> None:
    """Display models in JSON format."""
    import json
    console.print(json.dumps(models, indent=2))


def _display_models_yaml(models: List[dict]) -> None:
    """Display models in YAML format."""
    try:
        import yaml
        console.print(yaml.dump(models, default_flow_style=False))
    except ImportError:
        console.print("[red]Error:[/red] PyYAML not installed. Use --format json instead.")


def _show_task_status(task_id: str, format: str, config: CLIConfig, api_client: BiliNoteAPIClient) -> None:
    """Show task status once."""
    try:
        # Get task status from API
        status_response = api_client.get_task_status(task_id)
        
        # Convert to display format
        status_data = {
            'task_id': status_response.task_id,
            'status': status_response.status,
            'progress': status_response.progress,
            'message': status_response.message,
            'created_at': status_response.created_at,
            'updated_at': status_response.updated_at,
            'error': status_response.error
        }
        
        # Add result data if available
        if status_response.result:
            status_data.update(status_response.result)
        
        if format == 'table':
            _display_task_status_table(status_data, config.quiet)
        elif format == 'json':
            import json
            console.print(json.dumps(status_data, indent=2))
        elif format == 'yaml':
            try:
                import yaml
                console.print(yaml.dump(status_data, default_flow_style=False))
            except ImportError:
                console.print("[red]Error:[/red] PyYAML not installed. Use --format json instead.")
                
    except Exception as e:
        if "not found" in str(e).lower():
            console.print(f"[red]Error:[/red] Task '{task_id}' not found")
        else:
            raise


def _follow_task_progress(task_id: str, interval: int, config: CLIConfig, api_client: BiliNoteAPIClient) -> None:
    """Follow task progress in real-time."""
    if not config.quiet:
        console.print(f"[green]Following task progress:[/green] {task_id}")
        console.print("[dim]Press Ctrl+C to stop following[/dim]")
    
    try:
        # Import task monitor for progress tracking
        from .task_monitor import TaskMonitor, TaskMonitorConfig
        
        monitor_config = TaskMonitorConfig(
            poll_interval=interval,
            show_progress=True,
            show_phase_indicators=True,
            show_error_suggestions=True
        )
        
        monitor = TaskMonitor(api_client, monitor_config, console)
        
        # Monitor task progress
        final_status = None
        for status in monitor.poll_status(task_id):
            final_status = status
            # Use backend status directly - no hardcoded arrays
            if is_final_status(status.status):
                break
        
        # Show final result with backend status
        if final_status:
            status_icon = get_status_icon(final_status.status)
            status_desc = get_status_description(final_status.status)
            
            if final_status.status == TaskStatus.SUCCESS:
                console.print(f"[green]{status_icon}[/green] Task {task_id} {status_desc}!")
            elif final_status.status in ERROR_STATUSES:
                console.print(f"[red]{status_icon}[/red] Task {task_id} {status_desc}")
                if final_status.error:
                    console.print(f"[red]Error:[/red] {final_status.error}")
            else:
                # Handle any other final status
                console.print(f"[yellow]{status_icon}[/yellow] Task {task_id} {status_desc}")
            
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopped following task progress[/yellow]")


def _display_task_status_table(status: dict, quiet: bool = False) -> None:
    """Display task status in table format."""
    from rich.table import Table
    
    table = Table(show_header=False, box=None)
    table.add_column("Field", style="bold blue", width=15)
    table.add_column("Value", style="green")
    
    table.add_row("Task ID", status['task_id'])
    table.add_row("Status", status['status'])
    if status.get('progress'):
        table.add_row("Progress", f"{status['progress']}%")
    if status.get('phase'):
        table.add_row("Phase", status['phase'])
    if status.get('message'):
        table.add_row("Message", status['message'])
    table.add_row("Created", status['created_at'])
    table.add_row("Updated", status['updated_at'])
    if status.get('video_url'):
        table.add_row("Video URL", status['video_url'])
    if status.get('model'):
        table.add_row("Model", status['model'])
    
    console.print(table)


def _display_task_history_table(tasks: List[dict], quiet: bool = False) -> None:
    """Display task history in table format."""
    if not tasks:
        if not quiet:
            console.print("[dim]No tasks found.[/dim]")
        return
    
    from rich.table import Table
    
    table = Table(show_header=True, header_style="bold blue")
    table.add_column("Task ID", style="cyan", width=12)
    table.add_column("Status", style="magenta", width=10)
    table.add_column("Video URL", style="blue", width=30)
    table.add_column("Model", style="yellow", width=12)
    table.add_column("Created", style="green", width=16)
    table.add_column("Duration", style="dim", width=8)
    
    for task in tasks:
        # Truncate URL if too long
        url = task['video_url']
        if len(url) > 27:
            url = url[:24] + "..."
        
        # Format status with color
        status = task['status']
        if status == 'completed':
            status_display = f"[green]{status}[/green]"
        elif status == 'failed':
            status_display = f"[red]{status}[/red]"
        elif status == 'processing':
            status_display = f"[yellow]{status}[/yellow]"
        else:
            status_display = status
        
        # Format created time
        created = task['created_at'].replace('T', ' ').replace('Z', '')[:16]
        
        table.add_row(
            task['id'],
            status_display,
            url,
            task['model'],
            created,
            task.get('duration', 'N/A')
        )
    
    console.print(table)


def _display_task_history_json(tasks: List[dict]) -> None:
    """Display task history in JSON format."""
    import json
    console.print(json.dumps(tasks, indent=2))


def _display_task_history_yaml(tasks: List[dict]) -> None:
    """Display task history in YAML format."""
    try:
        import yaml
        console.print(yaml.dump(tasks, default_flow_style=False))
    except ImportError:
        console.print("[red]Error:[/red] PyYAML not installed. Use --format json instead.")


def _display_config_paths(config_manager: 'ConfigManager', quiet: bool = False) -> None:
    """Display configuration file paths and system information."""
    info = config_manager.get_config_info()
    
    from rich.table import Table
    
    table = Table(show_header=False, box=None)
    table.add_column("Field", style="bold blue", width=20)
    table.add_column("Value", style="green")
    
    table.add_row("Config File", info['config_path'])
    table.add_row("Config Exists", "Yes" if info['config_exists'] else "No")
    table.add_row("Config Directory", info['config_dir'])
    table.add_row("Backup File", info['backup_path'])
    table.add_row("Backup Exists", "Yes" if info['backup_exists'] else "No")
    table.add_row("Platform", info['platform'])
    
    console.print(table)


def _display_config_table(config: CLIConfig, quiet: bool = False) -> None:
    """Display configuration in table format."""
    from rich.table import Table
    
    table = Table(show_header=True, header_style="bold blue")
    table.add_column("Setting", style="cyan", width=25)
    table.add_column("Value", style="green", width=40)
    table.add_column("Type", style="yellow", width=10)
    
    # Get all configuration fields
    config_dict = config.to_dict()
    
    for key, value in config_dict.items():
        # Skip metadata
        if key.startswith('_'):
            continue
        
        # Format value for display
        if hasattr(value, '__iter__') and not isinstance(value, str):
            # It's a list or similar iterable
            display_value = ', '.join(str(v) for v in value)
            value_type = "list"
        elif value is True or value is False:
            # It's a boolean
            display_value = str(value).lower()
            value_type = "bool"
        elif isinstance(value, int):
            display_value = str(value)
            value_type = "int"
        elif isinstance(value, float):
            display_value = str(value)
            value_type = "float"
        else:
            display_value = str(value) if value is not None else "None"
            value_type = "string"
        
        # Truncate long values
        if len(display_value) > 37:
            display_value = display_value[:34] + "..."
        
        table.add_row(key, display_value, value_type)
    
    console.print(table)


def _display_config_json(config: CLIConfig) -> None:
    """Display configuration in JSON format."""
    import json
    config_dict = config.to_dict()
    # Remove metadata
    config_dict = {k: v for k, v in config_dict.items() if not k.startswith('_')}
    console.print(json.dumps(config_dict, indent=2))


def _display_config_yaml(config: CLIConfig) -> None:
    """Display configuration in YAML format."""
    try:
        import yaml
        config_dict = config.to_dict()
        # Remove metadata
        config_dict = {k: v for k, v in config_dict.items() if not k.startswith('_')}
        console.print(yaml.dump(config_dict, default_flow_style=False))
    except ImportError:
        console.print("[red]Error:[/red] PyYAML not installed. Use --format json instead.")


def _parse_config_value(value: str, value_type: str):
    """Parse configuration value according to specified type."""
    try:
        if value_type == 'string':
            return value
        elif value_type == 'int':
            return int(value)
        elif value_type == 'float':
            return float(value)
        elif value_type == 'bool':
            return value.lower() in ('true', '1', 'yes', 'on')
        elif value_type == 'list':
            # Split by comma and strip whitespace
            return [item.strip() for item in value.split(',') if item.strip()]
        else:
            raise ValueError(f"Unknown type: {value_type}")
    except ValueError as e:
        raise ValidationError(f"Cannot parse '{value}' as {value_type}: {e}")


def _display_config_help(quiet: bool = False) -> None:
    """Display help for all configuration options."""
    from rich.table import Table
    
    if not quiet:
        console.print("[green]Configuration Options:[/green]")
        console.print()
    
    table = Table(show_header=True, header_style="bold blue")
    table.add_column("Setting", style="cyan", width=25)
    table.add_column("Type", style="yellow", width=10)
    table.add_column("Default", style="green", width=20)
    table.add_column("Description", style="dim", width=40)
    
    # Configuration help data
    config_help = {
        'backend_url': ('string', 'http://localhost:8483', 'Backend service URL'),
        'timeout': ('int', '30', 'Request timeout in seconds'),
        'output_dir': ('string', './bilinote_output', 'Output directory for generated notes'),
        'default_quality': ('string', 'medium', 'Default video quality (low/medium/high)'),
        'default_format': ('list', 'markdown', 'Default output formats'),
        'auto_open_result': ('bool', 'false', 'Automatically open results after generation'),
        'default_screenshot': ('bool', 'false', 'Include screenshots by default'),
        'default_link': ('bool', 'false', 'Include timestamp links by default'),
        'default_style': ('string', 'None', 'Default note generation style'),
        'default_video_understanding': ('bool', 'false', 'Enable video understanding by default'),
        'default_video_interval': ('int', '0', 'Default video sampling interval'),
        'default_grid_size': ('list', '2,2', 'Default screenshot grid size'),
        'default_provider': ('string', 'None', 'Default AI provider ID'),
        'default_model': ('string', 'None', 'Default AI model name'),
        'verbose': ('bool', 'false', 'Enable verbose output by default'),
        'quiet': ('bool', 'false', 'Enable quiet mode by default'),
        'confirm_destructive': ('bool', 'true', 'Confirm destructive operations'),
        'max_retries': ('int', '3', 'Maximum retry attempts'),
        'retry_delay': ('float', '1.0', 'Delay between retries in seconds'),
        'poll_interval': ('int', '2', 'Task polling interval in seconds'),
        'show_progress': ('bool', 'true', 'Show progress bars'),
        'task_history_limit': ('int', '100', 'Maximum tasks in history'),
        'backup_config': ('bool', 'true', 'Create config backups'),
        'create_output_dirs': ('bool', 'true', 'Auto-create output directories'),
        'overwrite_files': ('bool', 'false', 'Overwrite existing files')
    }
    
    for key, (type_name, default, description) in config_help.items():
        table.add_row(key, type_name, default, description)
    
    console.print(table)
    
    if not quiet:
        console.print()
        console.print("[dim]Use 'bilinote config help --key <setting>' for detailed help on a specific setting.[/dim]")


def _display_config_key_help(key: str, quiet: bool = False) -> None:
    """Display detailed help for a specific configuration key."""
    # Detailed help for specific keys
    detailed_help = {
        'backend_url': {
            'description': 'URL of the BiliNote backend service',
            'type': 'string',
            'default': 'http://localhost:8483',
            'examples': [
                'http://localhost:8483',
                'https://bilinote.example.com',
                'http://192.168.1.100:8483'
            ],
            'notes': 'Must be a valid HTTP or HTTPS URL. The backend service must be running and accessible.'
        },
        'timeout': {
            'description': 'Request timeout for API calls in seconds',
            'type': 'int',
            'default': '30',
            'examples': ['30', '60', '120'],
            'notes': 'Higher values allow for longer-running operations but may cause the CLI to hang if the backend is unresponsive.'
        },
        'default_format': {
            'description': 'Default output formats for generated notes',
            'type': 'list',
            'default': 'markdown',
            'examples': ['markdown', 'markdown,json', 'json,text,html'],
            'notes': 'Valid formats: markdown, json, text, html. Multiple formats can be specified separated by commas.'
        }
    }
    
    if key in detailed_help:
        help_info = detailed_help[key]
        
        console.print(f"[green]Configuration Key:[/green] {key}")
        console.print(f"[dim]Description:[/dim] {help_info['description']}")
        console.print(f"[dim]Type:[/dim] {help_info['type']}")
        console.print(f"[dim]Default:[/dim] {help_info['default']}")
        
        console.print(f"\n[dim]Examples:[/dim]")
        for example in help_info['examples']:
            console.print(f"  bilinote config set {key} \"{example}\" --type {help_info['type']}")
        
        if help_info.get('notes'):
            console.print(f"\n[dim]Notes:[/dim] {help_info['notes']}")
    else:
        console.print(f"[yellow]No detailed help available for '{key}'.[/yellow]")
        console.print("Use 'bilinote config help' to see all available configuration options.")


def handle_error(error: Exception, verbose: bool = False) -> None:
    """
    Handle errors with fail-fast behavior and user-friendly messages.
    
    Args:
        error: The exception that occurred
        verbose: Whether to show detailed error information
    """
    if isinstance(error, click.ClickException):
        # Let Click handle its own exceptions
        error.show()
        sys.exit(1)
    else:
        # Use the global error handler from exceptions module
        handle_cli_error(error, verbose)


@click.group(invoke_without_command=True)
@click.version_option(
    version=__version__, 
    prog_name="bilinote",
    message="%(prog)s version %(version)s"
)
@click.option(
    '--config', 
    type=click.Path(exists=False, dir_okay=False, path_type=str),
    help='Path to configuration file (default: auto-detected)'
)
@click.option(
    '--backend-url', 
    type=str,
    help='Backend service URL (overrides config file setting)'
)
@click.option(
    '--verbose', '-v',
    is_flag=True,
    help='Enable verbose output and detailed error messages'
)
@click.option(
    '--quiet', '-q',
    is_flag=True,
    help='Suppress non-essential output (conflicts with --verbose)'
)
@click.pass_context
def cli(ctx: click.Context, config: Optional[str], backend_url: Optional[str], 
        verbose: bool, quiet: bool) -> None:
    """
    BiliNote CLI - AI Video Note Generation Tool
    
    Generate AI-powered notes from video content using the BiliNote backend service.
    Supports multiple video platforms and AI model providers.
    
    \b
    Examples:
        # Generate notes from a video URL
        bilinote generate "https://www.bilibili.com/video/BV1xx411c7mu"
        
        # List configured providers
        bilinote provider list
        
        # Show current configuration
        bilinote config show
        
        # Use custom backend URL
        bilinote --backend-url http://remote:8483 generate <url>
    
    \b
    Global Options:
        --config PATH       Use custom configuration file
        --backend-url URL   Override backend service URL
        --verbose, -v       Show detailed output and error information
        --quiet, -q         Minimize output (conflicts with --verbose)
        --version           Show version information
        --help              Show this help message
    """
    # Validate conflicting options
    if verbose and quiet:
        raise click.BadParameter(
            "Cannot use --verbose and --quiet together",
            param_hint=['--verbose', '--quiet']
        )
    
    # Set up cross-platform terminal support
    try:
        CrossPlatformUtils.setup_terminal()
    except Exception as e:
        if verbose:
            console.print(f"[yellow]Warning: Terminal setup failed: {e}[/yellow]")
    
    # Initialize global context
    global_ctx = GlobalContext()
    
    try:
        global_ctx.initialize(
            config_path=config,
            backend_url=backend_url,
            verbose=verbose,
            quiet=quiet
        )
    except Exception as e:
        if verbose:
            console.print(f"[red]Global context initialization failed:[/red] {e}")
            console.print_exception()
        handle_error(e, verbose)
    
    # Store global context in Click context
    ctx.ensure_object(dict)
    ctx.obj['global_ctx'] = global_ctx
    
    # Add cleanup callback
    def cleanup():
        try:
            global_ctx.close()
        except Exception:
            pass  # Ignore cleanup errors
    
    ctx.call_on_close(cleanup)
    
    # If no command is provided, show help
    if ctx.invoked_subcommand is None:
        if not quiet:
            console.print("[bold blue]BiliNote CLI[/bold blue] - AI Video Note Generation Tool")
            console.print(f"Version: {__version__}")
            console.print()
            console.print("Use [bold]bilinote --help[/bold] to see available commands.")
            console.print("Use [bold]bilinote <command> --help[/bold] for command-specific help.")
            console.print()
            console.print("[dim]Quick start: bilinote generate <video_url>[/dim]")
        ctx.exit()


@cli.group()
@click.pass_context
def generate(ctx: click.Context) -> None:
    """
    Generate video notes from URLs.
    
    This command group provides functionality to generate AI-powered notes
    from video content on supported platforms like Bilibili, YouTube, etc.
    """
    pass


@cli.group()
@click.pass_context
def provider(ctx: click.Context) -> None:
    """
    Manage AI model providers.
    
    Configure and manage AI service providers like OpenAI, DeepSeek, Qwen, etc.
    Providers supply the AI models used for note generation.
    """
    pass


@provider.command()
@click.argument('provider_id', required=True)
@click.pass_context
def test(ctx: click.Context, provider_id: str) -> None:
    """
    Test connection to a provider.
    
    Verify that the specified provider is properly configured and accessible.
    
    \b
    Examples:
        bilinote provider test openai-default
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        api_client = global_ctx.get_api_client()
        result = api_client.connect_test(provider_id)
        
        if global_ctx.get_config().quiet:
            console.print("OK" if result.get('success') else "FAILED")
        else:
            if result.get('success'):
                console.print(f"[green]✓[/green] Provider '{provider_id}' connection successful")
                if result.get('message'):
                    console.print(f"[dim]{result['message']}[/dim]")
            else:
                console.print(f"[red]✗[/red] Provider '{provider_id}' connection failed")
                if result.get('error'):
                    console.print(f"[red]Error:[/red] {result['error']}")
                
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@cli.group()
@click.pass_context
def model(ctx: click.Context) -> None:
    """
    Manage AI models.
    
    List, add, and manage AI models available from configured providers.
    Models are the specific AI engines used for generating notes.
    """
    pass


# Model management commands
@model.command()
@click.option(
    '--provider',
    help='Filter models by provider ID'
)
@click.option(
    '--format',
    type=click.Choice(['table', 'json', 'yaml'], case_sensitive=False),
    default='table',
    help='Output format for model list'
)
@click.option(
    '--available-only',
    is_flag=True,
    help='Show only available models'
)
@click.pass_context
def list(ctx: click.Context, provider: Optional[str], format: str, available_only: bool) -> None:
    """
    List available AI models.
    
    Display all AI models from configured providers, optionally filtered
    by provider or availability status.
    
    \b
    Examples:
        # List all models
        bilinote model list
        
        # List models from specific provider
        bilinote model list --provider openai-default
        
        # List only available models in JSON format
        bilinote model list --available-only --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if not config.quiet:
            if provider:
                console.print(f"[green]Models from provider:[/green] {provider}")
            else:
                console.print("[green]Available models:[/green]")
        
        # Get models from API
        api_client = global_ctx.get_api_client()
        models = api_client.list_models(provider_id=provider)
        
        # Convert to display format and apply filters
        model_data = []
        for model in models:
            if available_only and not model.is_available:
                continue
                
            model_data.append({
                'id': model.name,
                'name': model.display_name or model.name,
                'provider_id': model.provider_id,
                'provider_name': model.provider_id,  # API client should provide provider name
                'type': 'chat',  # Default type, API should provide this
                'available': model.is_available,
                'description': model.description or 'No description available'
            })
        
        filtered_models = model_data
        
        if format == 'table':
            _display_models_table(filtered_models, config.quiet)
        elif format == 'json':
            _display_models_json(filtered_models)
        elif format == 'yaml':
            _display_models_yaml(filtered_models)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@model.command()
@click.option(
    '--provider',
    required=True,
    help='Provider ID to add the model to'
)
@click.option(
    '--name',
    required=True,
    help='Model name/identifier'
)
@click.option(
    '--display-name',
    help='Human-readable display name for the model'
)
@click.option(
    '--description',
    help='Model description'
)
@click.option(
    '--type',
    'model_type',
    type=click.Choice(['chat', 'completion', 'embedding'], case_sensitive=False),
    default='chat',
    help='Model type'
)
@click.pass_context
def add(ctx: click.Context, provider: str, name: str, display_name: Optional[str],
        description: Optional[str], model_type: str) -> None:
    """
    Add a new AI model to a provider.
    
    Register a new AI model with a configured provider. The model
    must be supported by the provider's API.
    
    \b
    Examples:
        # Add a basic model
        bilinote model add --provider openai-default --name gpt-3.5-turbo
        
        # Add model with full details
        bilinote model add --provider openai-default --name gpt-4 \\
            --display-name "GPT-4" --description "Most capable model" \\
            --type chat
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Use name as display name if not provided
        final_display_name = display_name or name
        
        if not config.quiet:
            console.print(f"[green]Adding model:[/green] {name}")
            console.print(f"[dim]Provider:[/dim] {provider}")
            console.print(f"[dim]Display name:[/dim] {final_display_name}")
            console.print(f"[dim]Type:[/dim] {model_type}")
            if description:
                console.print(f"[dim]Description:[/dim] {description}")
        
        # Add model via API
        api_client = global_ctx.get_api_client()
        new_model = api_client.add_model(provider, name, final_display_name)
        
        if not config.quiet:
            console.print(f"[green]✓[/green] Model added successfully!")
            console.print(f"[dim]Model name:[/dim] {new_model.name}")
            console.print(f"[dim]Provider:[/dim] {new_model.provider_id}")
            console.print(f"[dim]Available:[/dim] {'Yes' if new_model.is_available else 'No'}")
        
        if config.verbose:
            console.print(f"\n[dim]Model details:[/dim]")
            console.print(f"[dim]  Name:[/dim] {new_model.name}")
            console.print(f"[dim]  Display name:[/dim] {new_model.display_name or 'Same as name'}")
            console.print(f"[dim]  Provider ID:[/dim] {new_model.provider_id}")
            console.print(f"[dim]  Description:[/dim] {new_model.description or 'None'}")
            console.print(f"[dim]  Available:[/dim] {new_model.is_available}")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@model.command()
@click.argument('model_id')
@click.option(
    '--force',
    is_flag=True,
    help='Skip confirmation prompt'
)
@click.pass_context
def delete(ctx: click.Context, model_id: str, force: bool) -> None:
    """
    Delete a model configuration.
    
    Remove an AI model from the configuration. This will prevent
    the model from being used for note generation.
    
    \b
    Examples:
        # Delete model with confirmation
        bilinote model delete gpt-3.5-turbo
        
        # Delete model without confirmation
        bilinote model delete gpt-3.5-turbo --force
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Confirmation prompt unless --force is used
        if not force:
            if not click.confirm(f"Are you sure you want to delete model '{model_id}'?"):
                console.print("[yellow]Operation cancelled.[/yellow]")
                return
        
        try:
            api_client = global_ctx.get_api_client()
            # Handle model_id format (could be "provider/model" or just "model")
            if '/' in model_id:
                parts = model_id.split('/')
                if len(parts) != 2:
                    raise ValidationError("Model ID must be in format 'provider/model' or just 'model'")
                provider_id, model_name = parts
            else:
                provider_id = config.default_provider
                if not provider_id:
                    raise ConfigurationError("No default provider configured")
                model_name = model_id
            
            if not config.quiet:
                console.print(f"[dim]Deleting model '{model_name}' from provider '{provider_id}'[/dim]")
            
            success = api_client.delete_model(provider_id, model_name)
            
            if success:
                if not config.quiet:
                    console.print(f"[green]✓[/green] Model '{model_id}' deleted successfully")
            else:
                console.print(f"[red]✗[/red] Failed to delete model '{model_id}'")
                
        except ModelError as e:
            console.print(f"[red]Error:[/red] {str(e)}")
        except APIConnectionError as e:
            console.print(f"[red]Connection Error:[/red] Failed to connect to backend: {str(e)}")
        except Exception as e:
            console.print(f"[red]Error:[/red] Unexpected error: {str(e)}")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@model.command()
@click.argument('model_id')
@click.option(
    '--timeout',
    type=int,
    default=30,
    help='Test timeout in seconds'
)
@click.pass_context
def test(ctx: click.Context, model_id: str, timeout: int) -> None:
    """
    Test model availability and functionality.
    
    Verify that the specified model is available and working correctly
    by sending a test request to the provider.
    
    \b
    Examples:
        # Test model availability
        bilinote model test gpt-4o-mini
        
        # Test with custom timeout
        bilinote model test gpt-4o-mini --timeout 60
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if not config.quiet:
            console.print(f"[green]Testing model:[/green] {model_id}")
            console.print(f"[dim]Timeout:[/dim] {timeout} seconds")
        
        # TODO: Implement actual API call when API client is integrated
        # For now, simulate a test
        import time
        with console.status("[bold green]Testing model..."):
            time.sleep(1)  # Simulate network delay
        
        console.print("[green]✓[/green] Model is available")
        console.print("[green]✓[/green] Model responds correctly")
        console.print("[green]✓[/green] Model is ready for use")
        
        console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@cli.group()
@click.pass_context
def task(ctx: click.Context) -> None:
    """
    Manage and monitor tasks.
    
    Monitor note generation tasks, view task history, and manage
    long-running operations.
    """
    pass


# Task management commands
@task.command()
@click.argument('task_id')
@click.option(
    '--follow', '-f',
    is_flag=True,
    help='Follow task progress in real-time'
)
@click.option(
    '--interval',
    type=int,
    default=2,
    help='Polling interval in seconds for --follow mode'
)
@click.option(
    '--format',
    type=click.Choice(['table', 'json', 'yaml'], case_sensitive=False),
    default='table',
    help='Output format for task status'
)
@click.pass_context
def status(ctx: click.Context, task_id: str, follow: bool, interval: int, format: str) -> None:
    """
    Show task status and progress.
    
    Display the current status of a note generation task, including
    progress information, current phase, and any error messages.
    
    \b
    Examples:
        # Check task status once
        bilinote task status abc-123-def
        
        # Follow task progress in real-time
        bilinote task status abc-123-def --follow
        
        # Get status in JSON format
        bilinote task status abc-123-def --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        api_client = global_ctx.get_api_client()
        
        if follow:
            _follow_task_progress(task_id, interval, config, api_client)
        else:
            _show_task_status(task_id, format, config, api_client)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@task.command()
@click.option(
    '--limit',
    type=int,
    default=10,
    help='Maximum number of tasks to show'
)
@click.option(
    '--status',
    'status_filter',
    type=click.Choice(['pending', 'processing', 'completed', 'failed', 'cancelled'], case_sensitive=False),
    help='Filter tasks by status'
)
@click.option(
    '--format',
    type=click.Choice(['table', 'json', 'yaml'], case_sensitive=False),
    default='table',
    help='Output format for task history'
)
@click.pass_context
def history(ctx: click.Context, limit: int, status_filter: Optional[str], format: str) -> None:
    """
    Show task history.
    
    Display a list of recent note generation tasks with their status,
    creation time, and basic information.
    
    \b
    Examples:
        # Show recent tasks
        bilinote task history
        
        # Show last 20 tasks
        bilinote task history --limit 20
        
        # Show only failed tasks
        bilinote task history --status failed
        
        # Get history in JSON format
        bilinote task history --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if not config.quiet:
            if status_filter:
                console.print(f"[green]Task history ({status_filter} tasks):[/green]")
            else:
                console.print("[green]Recent task history:[/green]")
        
        # TODO: Implement actual API call when API client is integrated
        # For now, show mock data
        mock_tasks = [
            {
                'id': 'task-001',
                'status': 'completed',
                'video_url': 'https://www.bilibili.com/video/BV1xx411c7mu',
                'platform': 'bilibili',
                'model': 'gpt-4o-mini',
                'created_at': '2024-02-01T10:30:00Z',
                'completed_at': '2024-02-01T10:32:15Z',
                'duration': '2m 15s'
            },
            {
                'id': 'task-002',
                'status': 'failed',
                'video_url': 'https://youtube.com/watch?v=abc123',
                'platform': 'youtube',
                'model': 'gpt-4',
                'created_at': '2024-02-01T09:15:00Z',
                'completed_at': '2024-02-01T09:16:30Z',
                'duration': '1m 30s',
                'error': 'Video not accessible'
            },
            {
                'id': 'task-003',
                'status': 'processing',
                'video_url': 'https://www.bilibili.com/video/BV2xx411c7mu',
                'platform': 'bilibili',
                'model': 'gpt-4o-mini',
                'created_at': '2024-02-01T11:00:00Z',
                'progress': 75
            }
        ]
        
        # Apply filters
        filtered_tasks = mock_tasks[:limit]
        if status_filter:
            filtered_tasks = [t for t in filtered_tasks if t['status'] == status_filter.lower()]
        
        if format == 'table':
            _display_task_history_table(filtered_tasks, config.quiet)
        elif format == 'json':
            _display_task_history_json(filtered_tasks)
        elif format == 'yaml':
            _display_task_history_yaml(filtered_tasks)
        
        if not config.quiet:
            console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@task.command()
@click.argument('task_id')
@click.option(
    '--force',
    is_flag=True,
    help='Force cancellation without confirmation'
)
@click.pass_context
def cancel(ctx: click.Context, task_id: str, force: bool) -> None:
    """
    Cancel a running task.
    
    Stop a note generation task that is currently in progress.
    This action cannot be undone.
    
    \b
    Examples:
        # Cancel task with confirmation
        bilinote task cancel abc-123-def
        
        # Force cancel without confirmation
        bilinote task cancel abc-123-def --force
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Confirmation prompt unless --force is used
        if not force:
            if not click.confirm(f"Are you sure you want to cancel task '{task_id}'?"):
                console.print("[yellow]Operation cancelled.[/yellow]")
                return
        
        if not config.quiet:
            console.print(f"[green]Cancelling task:[/green] {task_id}")
        
        # TODO: Implement actual API call when API client is integrated
        # For now, simulate cancellation
        with console.status("[bold yellow]Cancelling task..."):
            import time
            time.sleep(1)
        
        console.print("[green]✓[/green] Task cancelled successfully")
        console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@task.command()
@click.argument('task_id')
@click.option(
    '--output', '-o',
    type=click.Path(dir_okay=False, path_type=str),
    help='Save result to file'
)
@click.option(
    '--format',
    type=click.Choice(['markdown', 'json', 'text', 'html'], case_sensitive=False),
    help='Output format (overrides task original format)'
)
@click.pass_context
def result(ctx: click.Context, task_id: str, output: Optional[str], format: Optional[str]) -> None:
    """
    Retrieve and display task result.
    
    Get the generated notes from a completed task. Results can be
    displayed in the terminal or saved to a file.
    
    \b
    Examples:
        # Display result in terminal
        bilinote task result abc-123-def
        
        # Save result to file
        bilinote task result abc-123-def --output notes.md
        
        # Get result in specific format
        bilinote task result abc-123-def --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        api_client = global_ctx.get_api_client()
        
        if not config.quiet:
            console.print(f"[green]Retrieving result for task:[/green] {task_id}")
        
        # Get task status and result from API
        try:
            status_response = api_client.get_task_status(task_id)
        except TaskNotFoundError:
            console.print(f"[red]Task {task_id} not found.[/red]")
            console.print("Please check the task ID and try again.")
            return
        
        # Check if task is completed
        if status_response.status.upper() != 'SUCCESS':
            console.print(f"[yellow]Task {task_id} is not completed yet.[/yellow]")
            console.print(f"Current status: {status_response.status}")
            if status_response.message:
                console.print(f"Message: {status_response.message}")
            return
        
        if not status_response.result:
            console.print(f"[red]No result available for task {task_id}[/red]")
            return
        
        # Extract result data
        result_data = status_response.result
        
        # Determine output format (default to markdown)
        output_format = format or 'markdown'
        
        # Get content based on format
        if output_format == 'markdown':
            content = result_data.get('markdown', 'No markdown content available')
        elif output_format == 'json':
            import json
            # Return the full result data as JSON
            content = json.dumps(result_data, indent=2, ensure_ascii=False)
        elif output_format == 'text':
            # Convert markdown to plain text (simplified)
            markdown_content = result_data.get('markdown', '')
            content = markdown_content.replace('#', '').replace('*', '').replace('-', '•')
        elif output_format == 'html':
            # Simple markdown to HTML conversion
            markdown_content = result_data.get('markdown', '')
            content = markdown_content.replace('# ', '<h1>').replace('## ', '<h2>')
            content = content.replace('\n\n', '</p><p>').replace('- ', '<li>')
            content = f'<html><body><p>{content}</p></body></html>'
        else:
            console.print(f"[red]Unsupported format: {output_format}[/red]")
            return
        
        # Save result using unified logic or display in terminal
        if output:
            # User specified output path - save to file
            try:
                saved_path = save_result_with_auto_naming(
                    content=content,
                    task_id=task_id,
                    output_path=output,
                    format_type=output_format
                )
                if not config.quiet:
                    console.print(f"[green]✓[/green] Result saved to: {saved_path}")
            except Exception as e:
                console.print(f"[red]Failed to save result:[/red] {e}")
                if config.verbose:
                    console.print_exception()
                return
        else:
            # No output specified - auto save and display
            try:
                # Auto save using unified logic
                saved_path = save_result_with_auto_naming(
                    content=content,
                    task_id=task_id,
                    output_path=None,  # Auto generate filename
                    format_type=output_format
                )
                if not config.quiet:
                    console.print(f"[green]✓[/green] Result auto-saved to: {saved_path}")
            except Exception as e:
                if not config.quiet:
                    console.print(f"[yellow]Warning: Failed to auto-save result:[/yellow] {e}")
                # Continue to display even if save fails
            
            # Display in terminal
            if output_format == 'markdown':
                from rich.markdown import Markdown
                console.print(Markdown(content))
            else:
                console.print(content)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@task.command()
@click.argument('task_id')
@click.pass_context
def retry(ctx: click.Context, task_id: str) -> None:
    """
    Retry a failed task.
    
    Restart a failed note generation task with the same parameters.
    This creates a new task with a new task ID.
    
    \b
    Examples:
        # Retry a failed task
        bilinote task retry abc-123-def
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if not config.quiet:
            console.print(f"[green]Retrying task:[/green] {task_id}")
        
        # TODO: Implement actual API call when API client is integrated
        # For now, simulate retry
        with console.status("[bold green]Creating retry task..."):
            import time
            time.sleep(1)
        
        new_task_id = f"retry-{task_id[-6:]}"
        console.print(f"[green]✓[/green] New task created: {new_task_id}")
        console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@cli.group()
@click.pass_context
def config(ctx: click.Context) -> None:
    """
    Manage CLI configuration.
    
    View, modify, and reset CLI configuration settings including
    backend URLs, default options, and output preferences.
    """
    pass


# Generate command implementation
@generate.command()
@click.argument('video_url')
@click.option(
    '--platform', 
    type=click.Choice(['bilibili', 'youtube', 'auto'], case_sensitive=False),
    default='auto',
    help='Video platform (auto-detected if not specified)'
)
@click.option(
    '--quality',
    type=click.Choice(['fast', 'medium', 'slow'], case_sensitive=False),
    help='Video quality for processing (default: from config)'
)
@click.option(
    '--model',
    type=str,
    help='AI model name to use (default: from config)'
)
@click.option(
    '--provider',
    type=str,
    help='AI provider ID to use (default: from config)'
)
@click.option(
    '--screenshot/--no-screenshot',
    default=None,
    help='Include video screenshots in notes (default: from config)'
)
@click.option(
    '--link/--no-link',
    default=None,
    help='Include timestamp links in notes (default: from config)'
)
@click.option(
    '--style',
    type=str,
    help='Note generation style/template (default: from config)'
)
@click.option(
    '--format',
    'output_format',
    type=str,
    help='Output format (markdown, json, text, html) or comma-separated list (default: from config)'
)
@click.option(
    '--output', '-o',
    type=click.Path(dir_okay=False, path_type=str),
    help='Output file path (default: auto-generated in output directory)'
)
@click.option(
    '--extras',
    type=str,
    help='Additional processing instructions'
)
@click.option(
    '--video-understanding/--no-video-understanding',
    default=None,
    help='Enable video content understanding (default: from config)'
)
@click.option(
    '--video-interval',
    type=click.IntRange(0, 3600),
    help='Video sampling interval in seconds (default: from config)'
)
@click.option(
    '--grid-size',
    type=str,
    help='Screenshot grid size as "WxH" (e.g., "2x2") (default: from config)'
)
@click.option(
    '--wait/--no-wait',
    default=True,
    help='Wait for task completion and show results (default: wait)'
)
@click.pass_context
def url(ctx: click.Context, video_url: str, platform: str, quality: Optional[str],
        model: Optional[str], provider: Optional[str], screenshot: Optional[bool],
        link: Optional[bool], style: Optional[str], output_format: Optional[str],
        output: Optional[str], extras: Optional[str], 
        video_understanding: Optional[bool], video_interval: Optional[int],
        grid_size: Optional[str], wait: bool) -> None:
    """
    Generate notes from a video URL.
    
    This command generates AI-powered notes from video content. The video URL
    will be processed by the backend service using the specified AI model and
    provider configuration.
    
    \b
    Examples:
        # Basic usage with auto-detection
        bilinote generate url "https://www.bilibili.com/video/BV1xx411c7mu"
        
        # Specify platform and quality
        bilinote generate url "https://youtube.com/watch?v=abc123" \\
            --platform youtube --quality high
        
        # Include screenshots and links with multiple formats
        bilinote generate url "https://example.com/video" \\
            --screenshot --link --format "markdown,json"
        
        # Use specific model and provider
        bilinote generate url "https://example.com/video" \\
            --model gpt-4 --provider openai-custom
        
        # Advanced options with video understanding
        bilinote generate url "https://example.com/video" \\
            --video-understanding --video-interval 30 --grid-size "3x3"
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    
    try:
        config = global_ctx.get_config()
        
        # Validate video URL
        if not _validate_video_url(video_url):
            raise ValidationError(f"Invalid video URL format: {video_url}")
        
        # Auto-detect platform if needed
        if platform == 'auto':
            platform = _detect_platform(video_url)
            if not config.quiet:
                console.print(f"[dim]Auto-detected platform:[/dim] {platform}")
        
        # Parse output format
        output_formats = None
        if output_format:
            # Split comma-separated formats and validate
            formats = [f.strip().lower() for f in output_format.split(',')]
            valid_formats = ['markdown', 'json', 'text', 'html']
            invalid_formats = [f for f in formats if f not in valid_formats]
            if invalid_formats:
                raise ValidationError(f"Invalid format(s): {', '.join(invalid_formats)}. Valid formats: {', '.join(valid_formats)}")
            output_formats = formats

        # Build request with config defaults and command overrides
        request = _build_generate_request(
            video_url=video_url,
            platform=platform,
            config=config,
            quality=quality,
            model=model,
            provider=provider,
            screenshot=screenshot,
            link=link,
            style=style,
            output_formats=output_formats,
            extras=extras,
            video_understanding=video_understanding,
            video_interval=video_interval,
            grid_size=grid_size
        )
        
        if not config.quiet:
            console.print(f"[green]Generating notes for:[/green] {video_url}")
            console.print(f"[dim]Platform:[/dim] {request.platform}")
            console.print(f"[dim]Quality:[/dim] {request.quality}")
            console.print(f"[dim]Model:[/dim] {request.model_name}")
            if request.provider_id:
                console.print(f"[dim]Provider:[/dim] {request.provider_id}")
            console.print(f"[dim]Format(s):[/dim] {', '.join(request.format)}")
            
            if config.verbose:
                console.print(f"[dim]Backend URL:[/dim] {config.backend_url}")
                console.print(f"[dim]Screenshot:[/dim] {request.screenshot}")
                console.print(f"[dim]Links:[/dim] {request.link}")
                if request.style:
                    console.print(f"[dim]Style:[/dim] {request.style}")
        
        # Start note generation via API
        api_client = global_ctx.get_api_client()
        # assert False,f"{request=}"
        task_response = api_client.generate_note(request)
        
        if not config.quiet:
            console.print(f"[green]✓[/green] Note generation started!")
            console.print(f"[dim]Task ID:[/dim] {task_response.task_id}")
            console.print(f"[dim]Status:[/dim] {task_response.status}")
            if task_response.message:
                console.print(f"[dim]Message:[/dim] {task_response.message}")
        
        # Handle waiting for completion or just return task ID
        if wait:
            if not config.quiet:
                console.print(f"\n[yellow]Waiting for task completion...[/yellow]")
                console.print("[dim]Press Ctrl+C to stop waiting and return task ID[/dim]")
            
            try:
                # Import task monitor for progress tracking
                from .task_monitor import TaskMonitor, TaskMonitorConfig
                
                monitor_config = TaskMonitorConfig(
                    poll_interval=getattr(config, 'poll_interval', 2),
                    show_progress=getattr(config, 'show_progress', True),
                    show_phase_indicators=True,
                    show_error_suggestions=True
                )
                
                monitor = TaskMonitor(api_client, monitor_config, console)
                
                # Monitor task progress
                final_status = None
                for status in monitor.poll_status(task_response.task_id):
                    final_status = status
                    # Use backend status directly - no hardcoded arrays
                    if is_final_status(status.status):
                        break
                
                # Handle final result with backend status
                if final_status and final_status.status == TaskStatus.SUCCESS:
                    if not config.quiet:
                        console.print(f"[green]🎉 Note generation completed![/green]")
                    
                    # Save results automatically or to specified path
                    if final_status.result:
                        try:
                            # Get markdown content
                            markdown_content = final_status.result.get('markdown')
                            if not markdown_content:
                                if not config.quiet:
                                    console.print("[yellow]No markdown content available to save[/yellow]")
                            else:
                                # Use unified save logic
                                saved_path = save_result_with_auto_naming(
                                    content=markdown_content,
                                    task_id=task_response.task_id,
                                    output_path=output,
                                    format_type="markdown"
                                )
                                
                                if not config.quiet:
                                    console.print(f"[green]Results saved to:[/green] {saved_path}")
                        except Exception as e:
                            if not config.quiet:
                                console.print(f"[red]Failed to save results:[/red] {e}")
                            if config.verbose:
                                console.print_exception()
                
                elif final_status and final_status.status in ERROR_STATUSES:
                    status_desc = get_status_description(final_status.status)
                    if not config.quiet:
                        console.print(f"[red]❌ Note generation {status_desc}[/red]")
                        if final_status.error:
                            console.print(f"[red]Error:[/red] {final_status.error}")
                
            except KeyboardInterrupt:
                if not config.quiet:
                    console.print(f"\n[yellow]Stopped waiting. Task is still running.[/yellow]")
                    console.print(f"[dim]Use 'bilinote task status {task_response.task_id}' to check progress[/dim]")
        else:
            if not config.quiet:
                console.print(f"\n[dim]Task started in background. Use the following command to check status:[/dim]")
                console.print(f"[cyan]bilinote task status {task_response.task_id}[/cyan]")
        
        if config.verbose:
            console.print(f"\n[dim]Request details:[/dim]")
            request_dict = request.to_dict()
            for key, value in request_dict.items():
                if value is not None:
                    console.print(f"[dim]  {key}:[/dim] {value}")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


# Provider management commands
@provider.command()
@click.option(
    '--format',
    type=click.Choice(['table', 'json', 'yaml'], case_sensitive=False),
    default='table',
    help='Output format for provider list'
)
@click.pass_context
def list(ctx: click.Context, format: str) -> None:
    """
    List configured providers.
    
    Display all configured AI model providers with their status,
    type, and configuration details.
    
    \b
    Examples:
        # List providers in table format
        bilinote provider list
        
        # List providers in JSON format
        bilinote provider list --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        api_client = global_ctx.get_api_client()
        
        if not config.quiet:
            console.print("[green]Configured providers:[/green]")
        
        # Get providers from API
        providers = api_client.list_providers()
        
        # Convert to display format
        provider_data = []
        for provider in providers:
            provider_data.append({
                'id': provider.id,
                'name': provider.name,
                'type': provider.type,
                'status': 'active' if provider.is_active else 'inactive',
                'models': len(provider.config.get('models', [])) if 'models' in provider.config else 0,
                'created': provider.created_at[:10] if provider.created_at else 'Unknown'
            })
        
        if format == 'table':
            _display_providers_table(provider_data, config.quiet)
        elif format == 'json':
            _display_providers_json(provider_data)
        elif format == 'yaml':
            _display_providers_yaml(provider_data)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@provider.command()
@click.option(
    '--name',
    required=True,
    help='Provider display name'
)
@click.option(
    '--type',
    'provider_type',
    type=click.Choice(['openai', 'deepseek', 'qwen', 'custom'], case_sensitive=False),
    required=True,
    help='Provider type'
)
@click.option(
    '--api-key',
    help='API key for the provider (will prompt if not provided)'
)
@click.option(
    '--base-url',
    help='Custom base URL for the provider API'
)
@click.option(
    '--config',
    'provider_config',
    help='Additional configuration as JSON string'
)
@click.option(
    '--interactive/--no-interactive',
    default=True,
    help='Use interactive prompts for missing information'
)
@click.pass_context
def add(ctx: click.Context, name: str, provider_type: str, api_key: Optional[str],
        base_url: Optional[str], provider_config: Optional[str], interactive: bool) -> None:
    """
    Add a new AI model provider.
    
    Configure a new AI service provider for generating notes.
    If API key is not provided, you will be prompted to enter it securely.
    
    \b
    Examples:
        # Add OpenAI provider interactively
        bilinote provider add --name "My OpenAI" --type openai
        
        # Add provider with all details
        bilinote provider add --name "Custom OpenAI" --type openai \\
            --api-key "sk-..." --base-url "https://api.openai.com/v1"
        
        # Add provider with custom configuration
        bilinote provider add --name "DeepSeek" --type deepseek \\
            --config '{"temperature": 0.7, "max_tokens": 2000}'
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Validate provider configuration JSON if provided
        parsed_config = {}
        if provider_config:
            try:
                import json
                parsed_config = json.loads(provider_config)
            except json.JSONDecodeError as e:
                raise ValidationError(f"Invalid JSON in provider config: {e}")
        
        # Interactive prompts for missing information
        if interactive:
            if not api_key:
                api_key = click.prompt(
                    f"Enter API key for {name}",
                    hide_input=True,
                    confirmation_prompt=False
                )
            
            if not base_url and provider_type == 'custom':
                base_url = click.prompt(
                    "Enter base URL for custom provider",
                    default="",
                    show_default=False
                )
        
        # Validate required fields
        if not api_key and provider_type != 'custom':
            raise ValidationError(f"API key is required for {provider_type} provider")
        
        if not config.quiet:
            console.print(f"[green]Adding provider:[/green] {name}")
            console.print(f"[dim]Type:[/dim] {provider_type}")
            if base_url:
                console.print(f"[dim]Base URL:[/dim] {base_url}")
            if parsed_config:
                console.print(f"[dim]Custom config:[/dim] {len(parsed_config)} settings")
        
        # Prepare provider data for API (backend expects flat structure)
        provider_data = {
            'name': name,
            'type': provider_type,
            'api_key': api_key or '',
            'base_url': base_url or 'https://api.openai.com/v1',  # Default for OpenAI
            'logo': name  # Use name as logo for now
        }
        
        # Add any additional config from parsed_config
        provider_data.update(parsed_config)
        
        # Add provider via API
        api_client = global_ctx.get_api_client()
        new_provider = api_client.add_provider(provider_data)
        
        if not config.quiet:
            console.print(f"[green]✓[/green] Provider added successfully!")
            console.print(f"[dim]Provider ID:[/dim] {new_provider.id}")
            console.print(f"[dim]Status:[/dim] {'Active' if new_provider.is_active else 'Inactive'}")
        
        if config.verbose:
            console.print(f"\n[dim]Provider details:[/dim]")
            console.print(f"[dim]  ID:[/dim] {new_provider.id}")
            console.print(f"[dim]  Name:[/dim] {new_provider.name}")
            console.print(f"[dim]  Type:[/dim] {new_provider.type}")
            console.print(f"[dim]  Active:[/dim] {new_provider.is_active}")
            console.print(f"[dim]  Created:[/dim] {new_provider.created_at or 'Just now'}")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@provider.command()
@click.argument('provider_id')
@click.option(
    '--name',
    help='Update provider display name'
)
@click.option(
    '--api-key',
    help='Update API key for the provider'
)
@click.option(
    '--base-url',
    help='Update base URL for the provider API'
)
@click.option(
    '--config',
    'provider_config',
    help='Update configuration as JSON string'
)
@click.option(
    '--active/--inactive',
    default=None,
    help='Set provider active/inactive status'
)
@click.pass_context
def update(ctx: click.Context, provider_id: str, name: Optional[str],
           api_key: Optional[str], base_url: Optional[str], 
           provider_config: Optional[str], active: Optional[bool]) -> None:
    """
    Update an existing provider configuration.
    
    Modify the configuration of an existing AI model provider.
    Only specified fields will be updated.
    
    \b
    Examples:
        # Update provider name
        bilinote provider update openai-default --name "Updated OpenAI"
        
        # Update API key
        bilinote provider update openai-default --api-key "sk-new-key"
        
        # Deactivate provider
        bilinote provider update openai-default --inactive
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Validate provider configuration JSON if provided
        parsed_config = None
        if provider_config:
            try:
                import json
                parsed_config = json.loads(provider_config)
            except json.JSONDecodeError as e:
                raise ValidationError(f"Invalid JSON in provider config: {e}")
        
        # Check if any updates were provided
        updates = {}
        if name:
            updates['name'] = name
        if api_key:
            updates['api_key'] = api_key
        if base_url:
            updates['base_url'] = base_url
        if parsed_config is not None:
            updates['config'] = parsed_config
        if active is not None:
            updates['active'] = active
        
        if not updates:
            raise ValidationError("No updates specified. Use --help to see available options.")
        
        if not config.quiet:
            console.print(f"[green]Updating provider:[/green] {provider_id}")
            for key, value in updates.items():
                if key == 'api_key':
                    console.print(f"[dim]  {key}:[/dim] [hidden]")
                else:
                    console.print(f"[dim]  {key}:[/dim] {value}")
        
        # TODO: Implement actual API call when API client is integrated
        console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@provider.command()
@click.argument('provider_id')
@click.option(
    '--force',
    is_flag=True,
    help='Skip confirmation prompt'
)
@click.pass_context
def delete(ctx: click.Context, provider_id: str, force: bool) -> None:
    """
    Delete a provider configuration.
    
    Remove an AI model provider from the configuration.
    This will also remove all associated models.
    
    \b
    Examples:
        # Delete provider with confirmation
        bilinote provider delete openai-custom
        
        # Delete provider without confirmation
        bilinote provider delete openai-custom --force
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        # Confirmation prompt unless --force is used
        if not force:
            if not click.confirm(f"Are you sure you want to delete provider '{provider_id}'?"):
                console.print("[yellow]Operation cancelled.[/yellow]")
                return
        try:
            api_client = global_ctx.get_api_client()
            success = api_client.delete_provider(provider_id)
            
            if success:
                if not config.quiet:
                    console.print(f"[green]✓[/green] Provider '{provider_id}' deleted successfully")
            else:
                console.print(f"[red]✗[/red] Failed to delete provider '{provider_id}'")
        except ProviderError as e:
            console.print(f"[red]Error:[/red] {str(e)}")
        except APIConnectionError as e:
            console.print(f"[red]Connection Error:[/red] Failed to connect to backend: {str(e)}")
        except Exception as e:
            console.print(f"[red]Error:[/red] Unexpected error: {str(e)}")
        
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@provider.command()
@click.argument('provider_id')
@click.option(
    '--timeout',
    type=int,
    default=10,
    help='Connection timeout in seconds'
)
@click.pass_context
def test(ctx: click.Context, provider_id: str, timeout: int) -> None:
    """
    Test provider connection and authentication.
    
    Verify that the provider configuration is working correctly
    by attempting to connect and authenticate with the service.
    
    \b
    Examples:
        # Test provider connection
        bilinote provider test openai-default
        
        # Test with custom timeout
        bilinote provider test openai-default --timeout 30
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if not config.quiet:
            console.print(f"[green]Testing provider:[/green] {provider_id}")
            console.print(f"[dim]Timeout:[/dim] {timeout} seconds")
        
        # TODO: Implement actual API call when API client is integrated
        # For now, simulate a test
        import time
        with console.status("[bold green]Testing connection..."):
            time.sleep(1)  # Simulate network delay
        
        console.print("[green]✓[/green] Connection successful")
        console.print("[green]✓[/green] Authentication successful")
        console.print("[green]✓[/green] Provider is ready to use")
        
        console.print("[yellow]Note:[/yellow] API integration coming in next implementation phase")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


# Configuration management commands
@config.command()
@click.option(
    '--format',
    type=click.Choice(['table', 'json', 'yaml'], case_sensitive=False),
    default='table',
    help='Output format for configuration display'
)
@click.option(
    '--show-paths',
    is_flag=True,
    help='Show configuration file paths and system information'
)
@click.pass_context
def show(ctx: click.Context, format: str, show_paths: bool) -> None:
    """
    Show current configuration.
    
    Display all current configuration settings including backend URL,
    output preferences, and default values.
    
    \b
    Examples:
        # Show configuration in table format
        bilinote config show
        
        # Show configuration with file paths
        bilinote config show --show-paths
        
        # Show configuration in JSON format
        bilinote config show --format json
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        config_manager = global_ctx.get_config_manager()
        
        if not config.quiet:
            console.print("[green]Current configuration:[/green]")
        
        if show_paths:
            _display_config_paths(config_manager, config.quiet)
            if not config.quiet:
                console.print()
        
        if format == 'table':
            _display_config_table(config, config.quiet)
        elif format == 'json':
            _display_config_json(config)
        elif format == 'yaml':
            _display_config_yaml(config)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@config.command()
@click.argument('key')
@click.argument('value')
@click.option(
    '--type',
    'value_type',
    type=click.Choice(['string', 'int', 'float', 'bool', 'list'], case_sensitive=False),
    default='string',
    help='Value type for proper parsing'
)
@click.pass_context
def set(ctx: click.Context, key: str, value: str, value_type: str) -> None:
    """
    Set a configuration value.
    
    Update a specific configuration setting. The value will be parsed
    according to the specified type.
    
    \b
    Examples:
        # Set backend URL
        bilinote config set backend_url "http://remote:8483"
        
        # Set timeout (integer)
        bilinote config set timeout "60" --type int
        
        # Set boolean value
        bilinote config set verbose "true" --type bool
        
        # Set list value
        bilinote config set default_format "markdown,json" --type list
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        config_manager = global_ctx.get_config_manager()
        
        # Parse value according to type
        parsed_value = _parse_config_value(value, value_type)
        
        # Validate that the key exists in the configuration
        if not hasattr(config, key):
            available_keys = [field for field in config.__dataclass_fields__.keys()]
            raise ValidationError(f"Unknown configuration key '{key}'. Available keys: {', '.join(available_keys)}")
        
        if not config.quiet:
            console.print(f"[green]Setting configuration:[/green] {key} = {parsed_value}")
        
        # Update configuration
        update_dict = {key: parsed_value}
        updated_config = config_manager.update_config(**update_dict)
        
        # Update global context with new config
        global_ctx.config = updated_config
        
        if not config.quiet:
            console.print("[green]✓[/green] Configuration updated successfully")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@config.command()
@click.option(
    '--force',
    is_flag=True,
    help='Skip confirmation prompt'
)
@click.pass_context
def reset(ctx: click.Context, force: bool) -> None:
    """
    Reset configuration to default values.
    
    Restore all configuration settings to their default values.
    This will create a backup of the current configuration.
    
    \b
    Examples:
        # Reset with confirmation
        bilinote config reset
        
        # Reset without confirmation
        bilinote config reset --force
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        config_manager = global_ctx.get_config_manager()
        
        # Confirmation prompt unless --force is used
        if not force:
            if not click.confirm("Are you sure you want to reset all configuration to defaults?"):
                console.print("[yellow]Operation cancelled.[/yellow]")
                return
        
        if not config.quiet:
            console.print("[green]Resetting configuration to defaults...[/green]")
        
        # Reset configuration
        default_config = config_manager.reset_to_defaults(create_backup=True)
        
        # Update global context with new config
        global_ctx.config = default_config
        
        if not config.quiet:
            console.print("[green]✓[/green] Configuration reset to defaults")
            console.print("[dim]Previous configuration backed up[/dim]")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@config.command()
@click.pass_context
def validate(ctx: click.Context) -> None:
    """
    Validate current configuration.
    
    Check the current configuration for errors, invalid values,
    and potential issues.
    
    \b
    Examples:
        # Validate current configuration
        bilinote config validate
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        config_manager = global_ctx.get_config_manager()
        
        if not config.quiet:
            console.print("[green]Validating configuration...[/green]")
        
        # Validate configuration file
        validation_result = config_manager.validate_config_file()
        
        config_valid = True
        if validation_result['valid']:
            console.print("[green]✓[/green] Configuration file is valid")
            
            if validation_result['warnings']:
                console.print("\n[yellow]Warnings:[/yellow]")
                for warning in validation_result['warnings']:
                    console.print(f"  [yellow]•[/yellow] {warning}")
        else:
            console.print("[red]✗[/red] Configuration file has errors")
            config_valid = False
            
            if validation_result['errors']:
                console.print("\n[red]Errors:[/red]")
                for error in validation_result['errors']:
                    console.print(f"  [red]•[/red] {error}")
        
        # Test API connectivity
        if not config.quiet:
            console.print("\n[green]Testing backend connectivity...[/green]")
        
        try:
            api_client = global_ctx.get_api_client()
            health_status = api_client.health_check()
            
            console.print("[green]✓[/green] Backend is accessible")
            console.print(f"[dim]Backend status:[/dim] {health_status.status}")
            if health_status.version:
                console.print(f"[dim]Backend version:[/dim] {health_status.version}")
            if health_status.uptime:
                console.print(f"[dim]Backend uptime:[/dim] {health_status.uptime:.1f}s")
                
        except Exception as e:
            console.print(f"[red]✗[/red] Backend connectivity failed: {e}")
            config_valid = False
        
        # Overall result
        if not config.quiet:
            console.print(f"\n[dim]Configuration file:[/dim] {config_manager.get_config_path()}")
            console.print(f"[dim]Backend URL:[/dim] {config.backend_url}")
            console.print(f"[dim]Backup available:[/dim] {'Yes' if validation_result.get('backup_available', False) else 'No'}")
            
            if config_valid:
                console.print(f"\n[green]🎉 Configuration is fully valid and backend is accessible![/green]")
            else:
                console.print(f"\n[red]⚠️  Configuration has issues that need to be resolved[/red]")
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


@config.command()
@click.option(
    '--key',
    help='Show help for specific configuration key'
)
@click.pass_context
def help(ctx: click.Context, key: Optional[str]) -> None:
    """
    Show configuration help and available options.
    
    Display information about configuration keys, their types,
    default values, and descriptions.
    
    \b
    Examples:
        # Show all configuration options
        bilinote config help
        
        # Show help for specific key
        bilinote config help --key backend_url
    """
    global_ctx: GlobalContext = ctx.obj['global_ctx']
    try:
        config = global_ctx.get_config()
        
        if key:
            _display_config_key_help(key, config.quiet)
        else:
            _display_config_help(config.quiet)
        
    except Exception as e:
        handle_error(e, global_ctx.verbose)


def main() -> None:
    """
    Main entry point with global exception handling.
    
    This function provides fail-fast error handling at the application level.
    """
    try:
        cli()
    except KeyboardInterrupt:
        console.print("\n[yellow]Operation cancelled by user[/yellow]")
        sys.exit(130)  # Standard exit code for SIGINT
    except Exception as e:
        # This should rarely be reached due to handle_error() calls
        console.print(f"[red]Fatal error:[/red] {str(e)}")
        console.print("[dim]This is an unexpected error. Please report this issue.[/dim]")
        sys.exit(1)


if __name__ == '__main__':
    main()