#!/usr/bin/env python3
"""
Task monitoring and progress display system for BiliNote CLI.

This module provides the TaskMonitor class for polling task status,
displaying progress bars, and handling task completion with rich UI components.
"""

import time
import logging
from typing import Iterator, Optional, Callable, Dict, Any, List
from dataclasses import dataclass
from enum import Enum

from rich.console import Console
from rich.progress import (
    Progress, 
    SpinnerColumn, 
    TextColumn, 
    BarColumn, 
    TaskProgressColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
    MofNCompleteColumn
)
from rich.live import Live
from rich.panel import Panel
from rich.text import Text
from rich.table import Table
from rich.status import Status
from rich.spinner import Spinner
from rich.columns import Columns
from rich.align import Align
from rich.layout import Layout
from rich.tree import Tree

from .api_client import BiliNoteAPIClient, TaskStatusResponse
from .models import (
    TaskResult, 
    TaskStatus, 
    FINAL_STATUSES, 
    PROCESSING_STATUSES, 
    ERROR_STATUSES,
    SUCCESS_STATUSES,
    PHASE_DISPLAY_MAP,
    PROGRESS_MAP,
    is_final_status,
    is_processing_status,
    get_status_display_info,
    get_status_progress,
    get_status_color,
    get_status_icon,
    get_status_description,
    validate_status
)
from .exceptions import APIConnectionError, TaskExecutionError


@dataclass
class TaskMonitorConfig:
    """Configuration for task monitoring behavior."""
    poll_interval: float = 2.0  # seconds between status checks
    show_progress: bool = True
    show_spinner: bool = True
    show_elapsed_time: bool = True
    show_remaining_time: bool = True
    show_phase_indicators: bool = True
    show_error_suggestions: bool = True
    auto_refresh: bool = True
    refresh_rate: int = 10  # refreshes per second
    spinner_style: str = "dots"
    progress_bar_style: str = "bar.complete"


class TaskMonitor:
    """
    Task monitoring system with rich progress display.
    
    Provides real-time task status polling, progress visualization,
    and completion handling for BiliNote CLI operations.
    """
    
    def __init__(
        self, 
        api_client: BiliNoteAPIClient,
        config: Optional[TaskMonitorConfig] = None,
        console: Optional[Console] = None
    ):
        """
        Initialize task monitor.
        
        Args:
            api_client: API client for backend communication
            config: Monitor configuration options
            console: Rich console for output (creates new if None)
        """
        self.api_client = api_client
        self.config = config or TaskMonitorConfig()
        self.console = console or Console()
        self.logger = logging.getLogger(__name__)
        
        # Task state tracking
        self._current_task_id: Optional[str] = None
        self._last_status: Optional[TaskStatusResponse] = None
        self._start_time: Optional[float] = None
        
        # Progress display components
        self._progress: Optional[Progress] = None
        self._live: Optional[Live] = None
        self._task_id_in_progress: Optional[int] = None
    
    def monitor_task(
        self, 
        task_id: str, 
        show_progress: Optional[bool] = None,
        on_status_change: Optional[Callable[[TaskStatusResponse], None]] = None,
        on_completion: Optional[Callable[[TaskResult], None]] = None
    ) -> TaskResult:
        """
        Monitor a task until completion with progress display.
        
        Args:
            task_id: Task identifier to monitor
            show_progress: Override config setting for progress display
            on_status_change: Callback for status changes
            on_completion: Callback for task completion
            
        Returns:
            TaskResult with final task outcome
            
        Raises:
            APIConnectionError: If API communication fails
            TaskExecutionError: If task execution fails
        """
        self._current_task_id = task_id
        self._start_time = time.time()
        show_progress = show_progress if show_progress is not None else self.config.show_progress
        
        self.logger.info(f"Starting to monitor task: {task_id}")
        
        try:
            if show_progress:
                return self._monitor_with_progress(task_id, on_status_change, on_completion)
            else:
                return self._monitor_simple(task_id, on_status_change, on_completion)
        finally:
            self._cleanup_progress_display()
            self._current_task_id = None
            self._last_status = None
            self._start_time = None
    
    def _monitor_with_progress(
        self,
        task_id: str,
        on_status_change: Optional[Callable[[TaskStatusResponse], None]],
        on_completion: Optional[Callable[[TaskResult], None]]
    ) -> TaskResult:
        """Monitor task with rich progress display."""
        # Setup progress display
        self._setup_progress_display()
        
        with self._live:
            # Add task to progress tracker
            self._task_id_in_progress = self._progress.add_task(
                f"[cyan]Task {task_id[:8]}...[/cyan]",
                total=100
            )
            
            # Poll for status updates
            for status in self.poll_status(task_id):
                self._update_progress_display(status)
                
                # Call status change callback
                if on_status_change:
                    try:
                        on_status_change(status)
                    except Exception as e:
                        self.logger.warning(f"Status change callback failed: {e}")
                
                # Check for completion - use backend status directly
                if is_final_status(status.status):
                    result = self.handle_task_completion(status)
                    
                    # Call completion callback
                    if on_completion:
                        try:
                            on_completion(result)
                        except Exception as e:
                            self.logger.warning(f"Completion callback failed: {e}")
                    
                    return result
        
        # Should not reach here, but handle edge case
        raise TaskExecutionError(f"Task monitoring ended unexpectedly for task {task_id}")
    
    def _monitor_simple(
        self,
        task_id: str,
        on_status_change: Optional[Callable[[TaskStatusResponse], None]],
        on_completion: Optional[Callable[[TaskResult], None]]
    ) -> TaskResult:
        """Monitor task with simple text output."""
        self.console.print(f"[cyan]Monitoring task: {task_id}[/cyan]")
        
        for status in self.poll_status(task_id):
            # Display status update
            self._display_simple_status(status)
            
            # Call status change callback
            if on_status_change:
                try:
                    on_status_change(status)
                except Exception as e:
                    self.logger.warning(f"Status change callback failed: {e}")
            
            # Check for completion - use backend status directly
            if is_final_status(status.status):
                result = self.handle_task_completion(status)
                
                # Call completion callback
                if on_completion:
                    try:
                        on_completion(result)
                    except Exception as e:
                        self.logger.warning(f"Completion callback failed: {e}")
                
                return result
        
        # Should not reach here, but handle edge case
        raise TaskExecutionError(f"Task monitoring ended unexpectedly for task {task_id}")
    
    def poll_status(self, task_id: str, interval: Optional[float] = None) -> Iterator[TaskStatusResponse]:
        """
        Poll task status with configurable intervals.
        
        Args:
            task_id: Task identifier
            interval: Override default poll interval
            
        Yields:
            TaskStatusResponse objects with current status
            
        Raises:
            APIConnectionError: If API communication fails
        """
        interval = interval if interval is not None else self.config.poll_interval
        last_status = None
        
        while True:
            try:
                status = self.api_client.get_task_status(task_id)
                status_changed = last_status != status
                # Only yield if status changed or first poll
                if last_status is None or self._has_status_changed(last_status, status):
                    self._last_status = status
                    last_status = status
                    yield status
                
                # Check if task is complete - use backend status directly
                if is_final_status(status.status):
                    # Log task completion
                    self.logger.info(f"Task {task_id} completed with status: {status.status}")
                    print(f"Task completed: {status.status}")
                    break
                if status_changed :
                    print(f"{status.status}")
                # Wait before next poll
                time.sleep(interval)
                
            except APIConnectionError as e:
                self.logger.error(f"Failed to poll task status: {e}")
                # Re-raise to let caller handle
                raise
    
    def _has_status_changed(self, old_status: TaskStatusResponse, new_status: TaskStatusResponse) -> bool:
        """Check if task status has meaningfully changed."""
        return (
            old_status.status != new_status.status or
            old_status.progress != new_status.progress or
            old_status.message != new_status.message or
            old_status.error != new_status.error
        )
    
    def _setup_progress_display(self) -> None:
        """Setup rich progress display components."""
        columns = []
        
        if self.config.show_spinner:
            columns.append(SpinnerColumn())
        
        columns.extend([
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
        ])
        
        if self.config.show_elapsed_time:
            columns.append(TimeElapsedColumn())
        
        if self.config.show_remaining_time:
            columns.append(TimeRemainingColumn())
        
        self._progress = Progress(*columns, console=self.console)
        
        # Create live display
        self._live = Live(
            self._create_progress_panel(),
            console=self.console,
            auto_refresh=self.config.auto_refresh,
            refresh_per_second=self.config.refresh_rate
        )
    
    def _create_progress_panel(self) -> Panel:
        """Create progress display panel."""
        return Panel(
            self._progress,
            title="[bold blue]Task Progress[/bold blue]",
            border_style="blue"
        )
    
    def _update_progress_display(self, status: TaskStatusResponse) -> None:
        """Update progress display with current status."""
        if not self._progress or self._task_id_in_progress is None:
            return
        
        # Update progress bar
        progress_value = status.progress or 0
        self._progress.update(
            self._task_id_in_progress,
            completed=progress_value,
            description=self._format_task_description(status)
        )
        
        # Update live display content
        self._live.update(self._create_status_panel(status))
    
    def _format_task_description(self, status: TaskStatusResponse) -> str:
        """Format task description for progress display - direct backend status."""
        display_info = get_status_display_info(status.status)
        color = display_info['color']
        description = display_info['description']
        icon = display_info['icon']
        
        task_short_id = self._current_task_id[:8] if self._current_task_id else "unknown"
        
        return f"[{color}]{icon} {description} - {task_short_id}...[/{color}]"
    
    def _get_status_display_info(self, status: TaskStatusResponse) -> Dict[str, str]:
        """Get display information for current status - direct backend mapping."""
        return get_status_display_info(status.status)
    
    def _create_status_panel(self, status: TaskStatusResponse) -> Panel:
        """Create status information panel with enhanced visualization."""
        if self.config.show_phase_indicators:
            # Use enhanced layout for better visualization
            return self.create_enhanced_progress_layout(status)
        else:
            # Fallback to simple status panel
            return self._create_simple_status_panel(status)
    
    def _create_simple_status_panel(self, status: TaskStatusResponse) -> Panel:
        """Create simple status information panel."""
        # Create status table
        table = Table(show_header=False, box=None, padding=(0, 1))
        table.add_column("Field", style="bold")
        table.add_column("Value")
        
        # Add status information
        status_color = self._get_status_color(status.status)
        table.add_row("Status:", f"[{status_color}]{status.status.title()}[/{status_color}]")
        
        if status.progress is not None:
            table.add_row("Progress:", f"{status.progress:.1f}%")
        
        if status.message:
            table.add_row("Message:", status.message)
        
        if status.error_message:
            table.add_row("Error:", f"[red]{status.error_message}[/red]")
        
        # Add timing information
        if self._start_time:
            elapsed = time.time() - self._start_time
            table.add_row("Elapsed:", f"{elapsed:.1f}s")
        
        # Combine progress and status
        content = [self._progress, "", table]
        
        return Panel(
            "\n".join(str(item) for item in content),
            title="[bold blue]Task Progress[/bold blue]",
            border_style="blue"
        )
    
    def _get_status_color(self, status: str) -> str:
        """Get color for status display - direct backend mapping."""
        return get_status_color(status)
    
    def _display_simple_status(self, status: TaskStatusResponse) -> None:
        """Display status update in simple text format."""
        status_color = self._get_status_color(status.status)
        
        # Format status line
        status_parts = [f"[{status_color}]{status.status.upper()}[/{status_color}]"]
        
        if status.progress is not None:
            status_parts.append(f"({status.progress:.1f}%)")
        
        if status.message:
            status_parts.append(f"- {status.message}")
        
        self.console.print(" ".join(status_parts))
        
        # Show error if present
        if status.error_message:
            self.console.print(f"[red]Error: {status.error_message}[/red]")
    
    def handle_task_completion(self, status: TaskStatusResponse) -> TaskResult:
        """
        Handle task completion with strict status validation.
        
        Args:
            status: Final task status response
            
        Returns:
            TaskResult with processed completion data
            
        Raises:
            TaskExecutionError: If task failed or status is invalid
        """
        # Validate status is actually final - fail fast on invalid
        if not is_final_status(status.status):
            raise TaskExecutionError(
                f"Cannot handle completion for non-final status: {status.status}. "
                f"Expected one of: {list(FINAL_STATUSES)}"
            )
        
        result = TaskResult.from_task_status(status)
        
        # Display enhanced completion summary
        self.display_completion_summary(result)
        
        if status.status == TaskStatus.SUCCESS:
            self.logger.info(f"Task {status.task_id} completed successfully")
        
        elif status.status in ERROR_STATUSES:
            error_msg = status.error or "Unknown error occurred"
            
            # Display error with suggestions
            self.display_error_with_suggestions(error_msg, status.task_id)
            
            self.logger.error(f"Task {status.task_id} failed: {error_msg}")
            raise TaskExecutionError(f"Task execution failed: {error_msg}")
        
        else:
            # This should never happen due to validation above
            raise TaskExecutionError(f"Unhandled final status: {status.status}")
        
        return result
    
    def _cleanup_progress_display(self) -> None:
        """Clean up progress display resources."""
        if self._live:
            try:
                self._live.stop()
            except Exception as e:
                self.logger.debug(f"Error stopping live display: {e}")
            finally:
                self._live = None
        
        self._progress = None
        self._task_id_in_progress = None
    
    def get_current_status(self) -> Optional[TaskStatusResponse]:
        """Get the last known status of the currently monitored task."""
        return self._last_status
    
    def is_monitoring(self) -> bool:
        """Check if currently monitoring a task."""
        return self._current_task_id is not None
    
    def stop_monitoring(self) -> None:
        """Stop current task monitoring."""
        if self.is_monitoring():
            self.logger.info(f"Stopping monitoring for task: {self._current_task_id}")
            self._cleanup_progress_display()
            self._current_task_id = None
            self._last_status = None
            self._start_time = None
    
    # Enhanced Progress Visualization Methods - Direct Backend Status
    
    def create_phase_indicator_tree(self, current_status: str) -> Tree:
        """
        Create a tree view showing task phases with indicators - backend status based.
        
        Args:
            current_status: Current backend task status
            
        Returns:
            Rich Tree object with phase indicators
        """
        tree = Tree("📋 [bold]Task Phases[/bold]")
        
        # Backend status progression order
        status_phases = [
            (TaskStatus.PENDING, "⏳", "排队中"),
            (TaskStatus.PARSING, "🔍", "解析链接"),
            (TaskStatus.DOWNLOADING, "⬇️", "下载中"),
            (TaskStatus.TRANSCRIBING, "🎤", "转录中"),
            (TaskStatus.SUMMARIZING, "🤖", "总结中"),
            (TaskStatus.FORMATTING, "📝", "格式化中"),
            (TaskStatus.SAVING, "💾", "保存中"),
            (TaskStatus.SUCCESS, "✅", "完成")
        ]
        
        for status, icon, description in status_phases:
            if status == current_status:
                # Current phase - highlighted
                tree.add(f"{icon} [bold yellow]{description}[/bold yellow] [dim]← Current[/dim]")
            elif self._is_status_completed(status, current_status):
                # Completed phase - green
                tree.add(f"✅ [green]{description}[/green]")
            else:
                # Future phase - dim
                tree.add(f"{icon} [dim]{description}[/dim]")
        
        return tree
    
    def _is_status_completed(self, status: str, current_status: str) -> bool:
        """Check if a status has been completed based on current status."""
        # Backend status progression order
        status_order = [
            TaskStatus.PENDING,
            TaskStatus.PARSING,
            TaskStatus.DOWNLOADING,
            TaskStatus.TRANSCRIBING,
            TaskStatus.SUMMARIZING,
            TaskStatus.FORMATTING,
            TaskStatus.SAVING,
            TaskStatus.SUCCESS
        ]
        
        try:
            status_index = status_order.index(status)
            current_index = status_order.index(current_status)
            return status_index < current_index
        except ValueError:
            return False
    
    def create_status_message_panel(self, status: TaskStatusResponse) -> Panel:
        """
        Create a colored status message panel.
        
        Args:
            status: Current task status
            
        Returns:
            Rich Panel with colored status message
        """
        message = status.message or "Processing..."
        
        # Color code based on status and content
        if status.status == TaskStatus.FAILED:
            color = "red"
            icon = "❌"
        elif status.status == TaskStatus.COMPLETED:
            color = "green"
            icon = "✅"
        elif "error" in message.lower():
            color = "yellow"
            icon = "⚠️"
        elif "download" in message.lower():
            color = "blue"
            icon = "⬇️"
        elif "process" in message.lower():
            color = "magenta"
            icon = "⚙️"
        elif "generat" in message.lower():
            color = "cyan"
            icon = "🤖"
        else:
            color = "white"
            icon = "ℹ️"
        
        formatted_message = f"{icon} [{color}]{message}[/{color}]"
        
        return Panel(
            Align.center(formatted_message),
            title="[bold]Status[/bold]",
            border_style=color,
            padding=(1, 2)
        )
    
    def create_spinner_with_message(self, message: str, spinner_style: Optional[str] = None) -> Status:
        """
        Create a spinner animation with custom message.
        
        Args:
            message: Message to display with spinner
            spinner_style: Spinner style override
            
        Returns:
            Rich Status object with spinner
        """
        style = spinner_style or self.config.spinner_style
        return Status(message, spinner=style, console=self.console)
    
    def display_error_with_suggestions(self, error_message: str, task_id: str) -> None:
        """
        Display error message with recovery suggestions.
        
        Args:
            error_message: Error message from task
            task_id: Task identifier for context
        """
        if not self.config.show_error_suggestions:
            self.console.print(f"[red]Error: {error_message}[/red]")
            return
        
        # Create error panel with suggestions
        suggestions = self._generate_error_suggestions(error_message)
        
        error_panel = Panel(
            f"[red bold]❌ Task Failed[/red bold]\n\n"
            f"[red]Error:[/red] {error_message}\n\n"
            f"[yellow bold]💡 Suggestions:[/yellow bold]\n" +
            "\n".join(f"• {suggestion}" for suggestion in suggestions),
            title=f"[red]Task {task_id[:8]}... Failed[/red]",
            border_style="red",
            padding=(1, 2)
        )
        
        self.console.print(error_panel)
    
    def _generate_error_suggestions(self, error_message: str) -> List[str]:
        """Generate helpful suggestions based on error message."""
        error_lower = error_message.lower()
        suggestions = []
        
        if "connection" in error_lower or "network" in error_lower:
            suggestions.extend([
                "Check your internet connection",
                "Verify the backend service is running",
                "Try again in a few moments"
            ])
        elif "timeout" in error_lower:
            suggestions.extend([
                "The operation may take longer than expected",
                "Try increasing the timeout setting",
                "Check if the video URL is accessible"
            ])
        elif "url" in error_lower or "video" in error_lower:
            suggestions.extend([
                "Verify the video URL is correct and accessible",
                "Check if the video platform is supported",
                "Try with a different video URL"
            ])
        elif "provider" in error_lower or "model" in error_lower:
            suggestions.extend([
                "Check your AI provider configuration",
                "Verify API keys are valid and active",
                "Try using a different model or provider"
            ])
        elif "permission" in error_lower or "auth" in error_lower:
            suggestions.extend([
                "Check your API credentials",
                "Verify account permissions and quotas",
                "Update your provider configuration"
            ])
        else:
            suggestions.extend([
                "Check the application logs for more details",
                "Try the operation again",
                "Contact support if the issue persists"
            ])
        
        return suggestions
    
    def create_enhanced_progress_layout(self, status: TaskStatusResponse) -> Layout:
        """
        Create an enhanced layout with multiple progress indicators.
        
        Args:
            status: Current task status
            
        Returns:
            Rich Layout with comprehensive progress display
        """
        layout = Layout()
        
        # Split into main sections
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="main"),
            Layout(name="footer", size=5)
        )
        
        # Header with task info
        task_info = f"[bold blue]Task:[/bold blue] {self._current_task_id[:12]}... | " \
                   f"[bold blue]Status:[/bold blue] {status.status.title()}"
        layout["header"].update(Panel(task_info, border_style="blue"))
        
        # Main area split between progress and phases
        layout["main"].split_row(
            Layout(name="progress", ratio=2),
            Layout(name="phases", ratio=1)
        )
        
        # Progress area
        progress_content = []
        if self._progress:
            progress_content.append(self._progress)
        
        # Add status message
        if status.message:
            progress_content.append(self.create_status_message_panel(status))
        
        layout["progress"].update(Panel(
            "\n".join(str(item) for item in progress_content),
            title="[bold]Progress[/bold]",
            border_style="green"
        ))
        
        # Phase indicators - use backend status directly
        if self.config.show_phase_indicators:
            phase_tree = self.create_phase_indicator_tree(status.status)
            layout["phases"].update(Panel(
                phase_tree,
                title="[bold]Phases[/bold]",
                border_style="yellow"
            ))
        
        # Footer with timing and stats
        footer_content = self._create_footer_stats(status)
        layout["footer"].update(Panel(footer_content, border_style="dim"))
        
        return layout
    
    def _create_footer_stats(self, status: TaskStatusResponse) -> Table:
        """Create footer statistics table."""
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column("Stat", style="dim")
        table.add_column("Value", style="bold")
        table.add_column("Stat", style="dim")
        table.add_column("Value", style="bold")
        
        # Calculate timing
        elapsed = time.time() - self._start_time if self._start_time else 0
        
        # Estimate remaining time based on progress
        remaining = "Unknown"
        if status.progress and status.progress > 0:
            total_estimated = elapsed / (status.progress / 100)
            remaining_seconds = total_estimated - elapsed
            if remaining_seconds > 0:
                remaining = f"{remaining_seconds:.0f}s"
        
        table.add_row(
            "Elapsed:", f"{elapsed:.1f}s",
            "Remaining:", remaining
        )
        
        # Add progress percentage
        progress_text = f"{status.progress:.1f}%" if status.progress else "Unknown"
        table.add_row(
            "Progress:", progress_text,
            "Task ID:", self._current_task_id[:8] + "..." if self._current_task_id else "Unknown"
        )
        
        return table
    
    def display_completion_summary(self, result: TaskResult) -> None:
        """
        Display a comprehensive completion summary.
        
        Args:
            result: Final task result
        """
        # Create completion panel
        if result.status == TaskStatus.COMPLETED:
            title = "[green bold]✅ Task Completed Successfully![/green bold]"
            border_style = "green"
            
            # Content summary
            content_lines = []
            if result.markdown:
                content_lines.append(f"📝 Generated content: {len(result.markdown):,} characters")
            if result.json_data:
                content_lines.append(f"📊 JSON data: {len(str(result.json_data)):,} characters")
            
            # Timing information
            if result.created_at and result.completed_at:
                content_lines.append(f"⏱️ Processing time: {result.completed_at}")
            
            content = "\n".join(content_lines) if content_lines else "Task completed successfully"
            
        else:
            title = f"[red bold]❌ Task {result.status.title()}[/red bold]"
            border_style = "red"
            content = result.error_message or f"Task ended with status: {result.status}"
        
        summary_panel = Panel(
            content,
            title=title,
            border_style=border_style,
            padding=(1, 2)
        )
        
        self.console.print(summary_panel)
        
        # Add next steps suggestion for successful completion
        if result.status == TaskStatus.COMPLETED and result.markdown:
            next_steps = Panel(
                "💡 [bold]Next Steps:[/bold]\n"
                "• Review the generated content above\n"
                "• Save to file using --output option\n"
                "• Use bilinote history to view past tasks",
                title="[blue]What's Next?[/blue]",
                border_style="blue",
                padding=(1, 2)
            )
            self.console.print(next_steps)