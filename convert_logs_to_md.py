"""
Script to convert agent_logs.md JSON to properly formatted Markdown.
"""
import json
import re
from pathlib import Path


def extract_json_from_md(file_path: str) -> dict:
    """Extract JSON content from a markdown file wrapped in ```json blocks."""
    content = Path(file_path).read_text(encoding='utf-8')
    
    # Normalize line endings to Unix style
    content = content.replace('\r\n', '\n').replace('\r', '\n')
    
    # Remove the markdown code fence - look for ```json at start and ``` at end of file
    # The closing ``` should be on its own line (i.e., preceded by newline)
    json_match = re.search(r'```json\s*(.*?)\n```\s*$', content, re.DOTALL)
    if json_match:
        json_str = json_match.group(1).strip()
    else:
        # Try to parse the whole content as JSON
        json_str = content.strip()
    
    # Debug: show a snippet around the error location
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        # Show context around the error
        start = max(0, e.pos - 200)
        end = min(len(json_str), e.pos + 200)
        debug_info = f"Error at char {e.pos}:\n\n{repr(json_str[start:end])}"
        Path(file_path).parent.joinpath("debug_json_error.txt").write_text(debug_info, encoding='utf-8')
        print(f"Debug info written to debug_json_error.txt")
        raise


def format_duration(seconds: float) -> str:
    """Format seconds into a human-readable duration."""
    minutes = int(seconds // 60)
    secs = seconds % 60
    if minutes > 0:
        return f"{minutes}m {secs:.1f}s"
    return f"{secs:.1f}s"


def escape_markdown(text: str) -> str:
    """Escape special markdown characters in regular text."""
    # Only escape certain characters that might break formatting
    return text.replace('|', '\\|')


def convert_to_markdown(data: dict) -> str:
    """Convert the JSON data to well-formatted Markdown."""
    lines = []
    
    # Title
    lines.append("# Agent Task Execution Report")
    lines.append("")
    
    # Task Overview
    lines.append("## Task Overview")
    lines.append("")
    lines.append(f"| Property | Value |")
    lines.append("|----------|-------|")
    lines.append(f"| **Task ID** | `{data.get('task_id', 'N/A')}` |")
    lines.append(f"| **Status** | {data.get('status', 'N/A').upper()} |")
    lines.append(f"| **Complexity** | {data.get('complexity', 'N/A').capitalize()} |")
    lines.append(f"| **Mode Used** | {data.get('mode_used', 'N/A').capitalize()} |")
    lines.append(f"| **Quality Score** | {data.get('quality_score', 0):.2f}/10 |")
    lines.append(f"| **Execution Time** | {format_duration(data.get('execution_time', 0))} |")
    lines.append(f"| **Agents Involved** | {data.get('agents_involved', 0)} |")
    lines.append(f"| **Iterations** | {data.get('iterations', 0)} |")
    lines.append(f"| **Created At** | {data.get('created_at', 'N/A')} |")
    lines.append(f"| **Completed At** | {data.get('completed_at', 'N/A')} |")
    lines.append("")
    
    # Description
    if data.get('description'):
        lines.append("## Task Description")
        lines.append("")
        lines.append(data['description'])
        lines.append("")
    
    # Main Output
    if data.get('output'):
        lines.append("---")
        lines.append("")
        lines.append("## Final Output")
        lines.append("")
        lines.append(data['output'])
        lines.append("")
    
    # Metadata - Sub Results
    metadata = data.get('metadata', {})
    sub_results = metadata.get('sub_results', [])
    
    if sub_results:
        lines.append("---")
        lines.append("")
        lines.append("## Agent Contributions")
        lines.append("")
        lines.append(f"Total sub-tasks: **{metadata.get('sub_tasks', len(sub_results))}**")
        lines.append("")
        
        for i, result in enumerate(sub_results, 1):
            agent = result.get('agent', 'Unknown Agent')
            score = result.get('score', 0)
            output = result.get('output', '')
            
            lines.append(f"### {i}. {agent}")
            lines.append("")
            lines.append(f"**Score:** {score:.2f}/10")
            lines.append("")
            lines.append("<details>")
            lines.append("<summary>Click to expand output</summary>")
            lines.append("")
            lines.append(output)
            lines.append("")
            lines.append("</details>")
            lines.append("")
    
    # Agents List
    agents_list = metadata.get('agents_list', [])
    if agents_list:
        lines.append("---")
        lines.append("")
        lines.append("## Agents Involved")
        lines.append("")
        for agent in agents_list:
            lines.append(f"- {agent}")
        lines.append("")
    
    # Error (if any)
    if data.get('error'):
        lines.append("---")
        lines.append("")
        lines.append("## Error")
        lines.append("")
        lines.append(f"```")
        lines.append(str(data['error']))
        lines.append("```")
        lines.append("")
    
    return '\n'.join(lines)


def main():
    input_file = Path(__file__).parent / "agent_logs.md"
    output_file = Path(__file__).parent / "agent_logs_formatted.md"
    
    print(f"Reading from: {input_file}")
    
    try:
        data = extract_json_from_md(str(input_file))
        print("Successfully parsed JSON data")
        
        markdown = convert_to_markdown(data)
        print(f"Generated {len(markdown)} characters of Markdown")
        
        output_file.write_text(markdown, encoding='utf-8')
        print(f"Output written to: {output_file}")
        
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON: {e}")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        return 1
    
    return 0


if __name__ == "__main__":
    exit(main())
