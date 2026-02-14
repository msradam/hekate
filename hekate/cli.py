import sys
import time

from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.table import Table

from . import config
from .agent import create_agent, reset_callback_state
from .k6_client import connect
from .state import state

console = Console()

BANNER = r"""
 [bold cyan] _   _      _         _
 | | | | ___| | ____ _| |_ ___
 | |_| |/ _ \ |/ / _` | __/ _ \
 |  _  |  __/   < (_| | ||  __/
 |_| |_|\___|_|\_\__,_|\__\___|[/bold cyan]
"""


def wait_for_sse(timeout: float = 3.0):
    start = time.time()
    while time.time() - start < timeout:
        if state.metrics_streaming:
            return True
        time.sleep(0.2)
    return False


def print_status():
    table = Table(show_header=False, box=None, padding=(0, 1))
    table.add_column(style="bold")
    table.add_column()

    rest_style = "green" if state.control_available else "red"
    sse_style = "green" if state.metrics_streaming else "red"
    rest_icon = "✓" if state.control_available else "✗"
    sse_icon = "✓" if state.metrics_streaming else "✗"

    table.add_row("REST API", f"[{rest_style}]{rest_icon}[/{rest_style}]")
    table.add_row("SSE Stream", f"[{sse_style}]{sse_icon}[/{sse_style}]")
    table.add_row("Metrics", f"[cyan]{len(state.current_metrics)}[/cyan]")
    console.print(table)


def print_help():
    help_text = Text()
    help_text.append("Commands\n", style="bold")
    help_text.append("  /status  ", style="cyan")
    help_text.append("Show connection status\n")
    help_text.append("  /help    ", style="cyan")
    help_text.append("Show this help\n")
    help_text.append("  /quit    ", style="cyan")
    help_text.append("Exit\n\n")
    help_text.append("Example queries\n", style="bold")
    help_text.append('  "how\'s it going?"       ', style="dim")
    help_text.append("Quick status\n")
    help_text.append('  "what\'s the p95?"        ', style="dim")
    help_text.append("Specific metric\n")
    help_text.append('  "scale to 200"           ', style="dim")
    help_text.append("Change VUs\n")
    help_text.append('  "show recent requests"   ', style="dim")
    help_text.append("Individual requests\n")
    help_text.append('  "any failed requests?"   ', style="dim")
    help_text.append("Find failures\n")
    console.print(help_text)


def run_repl(agent):
    while True:
        try:
            console.print()
            user_input = console.input("[bold cyan]hekate>[/bold cyan] ").strip()

            if not user_input:
                continue

            if user_input.lower() in ["/quit", "/exit", "quit", "exit"]:
                console.print("[dim]Goodbye![/dim]")
                break

            if user_input.lower() == "/status":
                print_status()
                continue

            if user_input.lower() == "/help":
                print_help()
                continue

            try:
                reset_callback_state()
                agent(user_input)
                print()
            except KeyboardInterrupt:
                console.print("\n[dim][Interrupted][/dim]")
            except Exception as e:
                console.print(f"\n[red]Error: {e}[/red]")

        except (KeyboardInterrupt, EOFError):
            console.print("\n[dim]Goodbye![/dim]")
            break


def main():
    console.print(BANNER)
    console.print(
        Panel.fit(
            "[bold]Conversational k6 Load Test Monitor[/bold]",
            border_style="cyan",
        )
    )
    console.print()

    with console.status("[bold]Connecting to k6...", spinner="dots"):
        connect()
        wait_for_sse()

    if state.control_available:
        console.print("  [green]✓[/green] REST API connected")
    else:
        console.print("  [yellow]⚠[/yellow] REST API unavailable")

    if state.metrics_streaming:
        console.print("  [green]✓[/green] SSE stream connected")
    else:
        console.print("  [yellow]⚠[/yellow] SSE stream unavailable")

    if not state.control_available and not state.metrics_streaming:
        console.print()
        console.print("[yellow]No k6 test detected.[/yellow] Start k6 with:")
        console.print("  [dim]K6_WEB_DASHBOARD=true k6 run script.js[/dim]")
        console.print("\n[dim]Starting in offline mode...[/dim]")

    console.print()
    with console.status("[bold]Loading model...", spinner="dots"):
        try:
            agent = create_agent()
            agent("Say 'ready' in one word.")
            agent.messages.clear()
        except Exception as e:
            console.print(f"\n[red]✗ Failed: {e}[/red]")
            if config.MODEL_BACKEND == "mlx":
                console.print("[dim]Start MLX server: mlx_lm.server --model <path>[/dim]")
            elif config.MODEL_BACKEND == "llamacpp":
                console.print("[dim]Start llama.cpp: llama-server -m <model.gguf>[/dim]")
            else:
                console.print(f"[dim]Start Ollama: ollama pull {config.OLLAMA_MODEL}[/dim]")
            sys.exit(1)

    console.print("  [green]✓[/green] Model ready")
    console.print("\n[dim]Type /help for commands, or just ask questions.[/dim]\n")
    run_repl(agent)


if __name__ == "__main__":
    main()
