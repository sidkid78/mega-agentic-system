import subprocess
import tempfile
import os
import sys
import ast
import json
from typing import Any, Dict, List, Optional, Literal
from pathlib import Path
from google import genai
from google.genai.errors import APIError
from pydantic import BaseModel, TypeAdapter

from main import extract_interaction_text, gemini_interact, usage_tracker


def _interact_code(
    client: genai.Client,
    model: str,
    prompt: str,
    *,
    system_instruction: Optional[str] = None,
    thinking_level: Optional[str] = None,
    temperature: Optional[float] = None,
    schema: Optional[Dict[str, Any]] = None,
) -> str:
    """Shared Interactions API helper for non-streaming code operations."""
    kwargs: Dict[str, Any] = {"model": model, "input": prompt}
    system_instruction = with_genai_docs(system_instruction, prompt)
    if system_instruction:
        kwargs["system_instruction"] = system_instruction

    gen_config: Dict[str, Any] = {}
    if thinking_level:
        gen_config["thinking_level"] = thinking_level
    if temperature is not None:
        gen_config["temperature"] = temperature
    if gen_config:
        kwargs["generation_config"] = gen_config

    if schema is not None:
        kwargs["response_format"] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": schema,
        }

    interaction = gemini_interact(client, label="code", **kwargs)
    return extract_interaction_text(interaction)


# Structured output schemas
class CodeOutput(BaseModel):
    """Schema for structured code generation output."""
    code: str
    explanation: str
    dependencies: List[str]
    complexity: str  # "simple", "moderate", "complex"
    language: str


class CodeReview(BaseModel):
    """Schema for code review output."""
    issues: List[str]
    suggestions: List[str]
    security_concerns: List[str]
    performance_notes: List[str]
    rating: int  # 1-10


class TestCase(BaseModel):
    """Schema for test case generation."""
    test_name: str
    test_code: str
    description: str


def generate_code(
    client: genai.Client,
    requirements: str,
    model: str = "gemini-4-hydrogen",
    language: str = "python",
    style: str = "clean",
    include_tests: bool = False,
    include_comments: bool = True,
    max_complexity: str = "moderate",
    use_thinking: bool = True,
    temperature: Optional[float] = None,
) -> str:
    """
    Generate code based on natural language requirements using Gemini AI.

    Args:
        client (genai.Client): An initialized Gemini API client for making requests
        requirements (str): A natural language description of what the code should do
        model (str, optional): The Gemini model to use. Defaults to "gemini-4-hydrogen".
        language (str, optional): Programming language. Defaults to "python".
        style (str, optional): Code style. Defaults to "clean".
        include_tests (bool, optional): Include unit tests. Defaults to False.
        include_comments (bool, optional): Include code comments. Defaults to True.
        max_complexity (str, optional): Maximum code complexity. Defaults to "moderate".
        use_thinking (bool, optional): Use thinking mode for complex code. Defaults to True.
        temperature (float, optional): Optional sampling temperature. Defaults to None.

    Returns:
        str: The generated code as a string
    """
    prompt = f"""Generate {language} code for the following requirements:

Requirements:
{requirements}

Style Guidelines:
- Style: {style}
- Max Complexity: {max_complexity}
- Include Comments: {"Yes" if include_comments else "No"}
- Include Tests: {"Yes" if include_tests else "No"}

Provide clean, well-documented code with:
- Proper error handling
- Type hints (if supported by language)
- Docstrings/comments
- Best practices for {language}
{"- Unit tests" if include_tests else ""}

Output the code only, without additional explanations unless needed for setup."""

    thinking_level = (
        ("medium" if max_complexity == "complex" else "low")
        if use_thinking
        # Gemini 4 models reject "minimal"; "low" is their lightest level.
        else "low"
    )
    try:
        return _interact_code(
            client,
            model,
            prompt,
            system_instruction=(
                f"You are an expert {language} developer who writes clean, "
                "efficient, and well-documented code following industry best practices."
            ),
            thinking_level=thinking_level,
            temperature=temperature,
        )
    except APIError as e:
        print(f"API Error: {e.code} - {e.message}")
        raise


def generate_code_structured(
    client: genai.Client,
    requirements: str,
    model: str = "gemini-4-hydrogen"
) -> CodeOutput:
    """
    Generate code with structured output including metadata.
    """
    prompt = f"""Generate Python code for: {requirements}

Also provide:
- A brief explanation of the implementation
- List of required dependencies/libraries
- Complexity assessment (simple/moderate/complex)
- Language used"""

    text = _interact_code(
        client,
        model,
        prompt,
        schema=CodeOutput.model_json_schema(),
    )
    return CodeOutput.model_validate_json(text)


def generate_code_streaming(
    client: genai.Client,
    requirements: str,
    model: str = "gemini-4-hydrogen"
):
    """
    Generate code with streaming output for real-time feedback via Interactions API.
    """
    prompt = f"""Generate Python code for the following requirements:

{requirements}

Provide clean, well-documented code with error handling."""

    stream = client.interactions.create(
        model=model,
        input=prompt,
        system_instruction="You are an expert Python developer.",
        stream=True,
    )

    for event in stream:
        etype = getattr(event, "event_type", None)
        if etype == "step.delta":
            delta = getattr(event, "delta", None)
            if delta is not None and getattr(delta, "type", None) == "text":
                text = getattr(delta, "text", None)
                if text:
                    yield text
        elif etype == "interaction.completed":
            interaction = getattr(event, "interaction", None)
            if interaction is not None:
                try:
                    usage_tracker.record(model, interaction, label="code")
                except Exception:
                    pass


def review_code(
    client: genai.Client,
    code: str,
    model: str = "gemini-4-hydrogen"
) -> CodeReview:
    """
    Review code and provide structured feedback.
    """
    prompt = f"""Review the following Python code and provide structured feedback:
```python
{code}
```

Analyze for:
- Code issues and bugs
- Improvement suggestions
- Security concerns
- Performance notes
- Overall quality rating (1-10)"""

    text = _interact_code(
        client,
        model,
        prompt,
        schema=CodeReview.model_json_schema(),
    )
    return CodeReview.model_validate_json(text)


def explain_code(
    client: genai.Client,
    code: str,
    detail_level: Literal["brief", "detailed", "line-by-line"] = "detailed",
    model: str = "gemini-4-hydrogen"
) -> str:
    """
    Generate an explanation of what code does.
    """
    detail_instructions = {
        "brief": "Provide a brief 2-3 sentence summary of what this code does.",
        "detailed": "Provide a detailed explanation of what this code does, including the main logic flow and key components.",
        "line-by-line": "Provide a line-by-line explanation of this code, explaining each significant line or block."
    }

    prompt = f"""Explain the following Python code:
```python
{code}
```

{detail_instructions[detail_level]}"""

    return _interact_code(client, model, prompt)


def generate_tests(
    client: genai.Client,
    code: str,
    test_framework: str = "pytest",
    model: str = "gemini-4-hydrogen"
) -> List[TestCase]:
    """
    Generate unit tests for given code.
    """
    prompt = f"""Generate unit tests for the following Python code using {test_framework}:
```python
{code}
```

Create comprehensive tests covering:
- Normal cases
- Edge cases
- Error cases

Return a JSON array of test cases."""

    schema = TypeAdapter(List[TestCase]).json_schema()
    text = _interact_code(client, model, prompt, schema=schema)
    test_data = json.loads(text)
    return [TestCase(**test) for test in test_data]


def refactor_code(
    client: genai.Client,
    code: str,
    goals: List[str],
    model: str = "gemini-4-hydrogen"
) -> str:
    """
    Refactor code to meet specific goals.
    """
    goals_str = "\n".join(f"- {goal}" for goal in goals)

    prompt = f"""Refactor the following Python code to meet these goals:

{goals_str}

Original code:
```python
{code}
```

Provide the refactored code with comments explaining major changes."""

    return _interact_code(client, model, prompt)


def convert_code(
    client: genai.Client,
    code: str,
    source_lang: str,
    target_lang: str,
    model: str = "gemini-4-hydrogen"
) -> str:
    """
    Convert code from one programming language to another.
    """
    prompt = f"""Convert the following {source_lang} code to {target_lang}:
```{source_lang}
{code}
```

Maintain the same functionality and structure while following {target_lang} best practices."""

    return _interact_code(client, model, prompt)


def execute_code(
    code: str,
    timeout: int = 30,
    env_vars: Optional[Dict[str, str]] = None
) -> Dict[str, Any]:
    """
    Execute Python code safely in an isolated subprocess with timeout protection.
    
    This function writes the provided Python code to a temporary file and executes it
    in a separate Python subprocess. The execution is time-limited to prevent infinite
    loops or hanging processes. All output (stdout and stderr) is captured and returned
    along with the exit code.
    
    Args:
        code (str): The Python code to execute as a string
        timeout (int, optional): Execution timeout in seconds. Defaults to 30.
        env_vars (Dict[str, str], optional): Environment variables to set. Defaults to None.
    
    Returns:
        Dict[str, Any]: A dictionary containing:
            - stdout (str): Standard output from the code execution
            - stderr (str): Standard error output from the code execution
            - returncode (int): The exit code of the process (0 for success)
            - timed_out (bool): Whether the execution timed out
            - execution_time (float): Time taken to execute in seconds
    
    Example:
        >>> code = "print('Hello, World!')"
        >>> result = execute_code(code)
        >>> print(result['stdout'])
        Hello, World!
        >>> print(result['returncode'])
        0
    
    Note:
        The temporary file is automatically cleaned up after execution.
    """
    import time

    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
        f.write(code)
        temp_file = f.name

    start_time = time.time()
    timed_out = False
    
    try:
        # Prepare environment
        env = os.environ.copy()
        # Force the child interpreter into UTF-8 mode so emoji/non-cp1252 output
        # doesn't crash with UnicodeEncodeError on Windows consoles/pipes.
        env['PYTHONUTF8'] = '1'
        # The temp file lives in %TEMP%, so put backend/ on the path and run from
        # there — lets executed code import sibling modules (mega_agentic_system,
        # image_generation, ...) and keeps relative state files (e.g.
        # mega_system_state.pkl) consistent with the API server's cwd.
        backend_dir = os.path.dirname(os.path.abspath(__file__))
        existing_pythonpath = env.get('PYTHONPATH', '')
        env['PYTHONPATH'] = backend_dir + (os.pathsep + existing_pythonpath if existing_pythonpath else '')
        if env_vars:
            env.update(env_vars)

        result = subprocess.run(
            # Use the server's own interpreter (the venv that has the backend's
            # deps) instead of bare 'python', which resolves via PATH to whatever
            # Python comes first — often the system install without these packages.
            [sys.executable, temp_file],
            capture_output=True,
            text=True,
            encoding='utf-8',  # decode captured output as UTF-8, not the parent's cp1252 locale
            errors='replace',
            timeout=timeout,
            cwd=backend_dir,
            env=env
        )

        execution_time = time.time() - start_time
        
        return {
            'stdout': result.stdout,
            'stderr': result.stderr,
            'returncode': result.returncode,
            'timed_out': False,
            'execution_time': execution_time
        }
    
    except subprocess.TimeoutExpired:
        execution_time = time.time() - start_time
        return {
            'stdout': '',
            'stderr': f'Execution timed out after {timeout} seconds',
            'returncode': -1,
            'timed_out': True,
            'execution_time': execution_time
        }
    
    finally:
        # Windows-specific: retry file deletion to handle file locking
        max_retries = 3
        for i in range(max_retries):
            try:
                os.unlink(temp_file)
                break
            except PermissionError:
                if i < max_retries - 1:
                    time.sleep(0.1)


def validate_syntax(code: str, language: str = "python") -> Dict[str, Any]:
    """
    Validate the syntax of code without executing it.
    
    Args:
        code (str): The code to validate
        language (str, optional): Programming language. Defaults to "python".
    
    Returns:
        Dict[str, Any]: Dictionary with 'valid' (bool) and 'errors' (list)
    
    Example:
        >>> result = validate_syntax("print('hello'")
        >>> if not result['valid']:
        ...     print(result['errors'])
    """
    if language.lower() == "python":
        try:
            ast.parse(code)
            return {"valid": True, "errors": []}
        except SyntaxError as e:
            return {
                "valid": False,
                "errors": [f"Line {e.lineno}: {e.msg}"]
            }
    else:
        return {
            "valid": None,
            "errors": [f"Syntax validation not implemented for {language}"]
        }


def generate_and_execute(
    client: genai.Client,
    requirements: str,
    model: str = "gemini-4-hydrogen",
    auto_fix: bool = True,
    max_retries: int = 3
) -> Dict[str, Any]:
    """
    Generate code and execute it, with automatic error fixing.
    
    If execution fails and auto_fix is True, will attempt to fix the code
    and retry execution up to max_retries times.
    
    Args:
        client (genai.Client): An initialized Gemini API client
        requirements (str): Natural language description of requirements
        model (str, optional): Model to use. Defaults to "gemini-4-hydrogen".
        auto_fix (bool, optional): Automatically fix errors. Defaults to True.
        max_retries (int, optional): Maximum fix attempts. Defaults to 3.
    
    Returns:
        Dict[str, Any]: Dictionary containing 'code', 'execution_result', and 'attempts'
    
    Example:
        >>> result = generate_and_execute(client, "Print fibonacci numbers")
        >>> print(result['execution_result']['stdout'])
        >>> print(f"Succeeded after {result['attempts']} attempts")
    """
    code = generate_code(client, requirements, model=model)
    attempts = 1
    
    while attempts <= max_retries:
        # Validate syntax first
        validation = validate_syntax(code)
        if not validation['valid']:
            if not auto_fix or attempts == max_retries:
                return {
                    'code': code,
                    'execution_result': {
                        'stdout': '',
                        'stderr': '\n'.join(validation['errors']),
                        'returncode': -1
                    },
                    'attempts': attempts
                }
            
            # Try to fix syntax errors
            fix_prompt = f"""The following code has syntax errors:
```python
{code}
```

Errors:
{chr(10).join(validation['errors'])}

Fix the code and provide only the corrected version."""

            code = _interact_code(client, model, fix_prompt)
            attempts += 1
            continue
        
        # Execute the code
        result = execute_code(code)
        
        # If successful or out of retries, return
        if result['returncode'] == 0 or not auto_fix or attempts == max_retries:
            return {
                'code': code,
                'execution_result': result,
                'attempts': attempts
            }
        
        # Try to fix runtime errors
        fix_prompt = f"""The following code executed with errors:
```python
{code}
```

Error output:
{result['stderr']}

Fix the code and provide only the corrected version."""

        code = _interact_code(client, model, fix_prompt)
        attempts += 1
    
    return {
        'code': code,
        'execution_result': result,
        'attempts': attempts
    }


# Usage Examples
if __name__ == "__main__":
    from main import create_client
    
    client = create_client()
    
    try:
        print("=" * 80)
        print("CODE GENERATION EXAMPLES")
        print("=" * 80)
        
        # Example 1: Basic code generation
        print("\n1. Basic code generation...")
        code = generate_code(
            client, 
            "Create a function to calculate fibonacci numbers recursively"
        )
        print(code)
        
        # Example 2: Structured output
        print("\n2. Structured code generation...")
        result = generate_code_structured(
            client,
            "Build a simple web scraper for news headlines"
        )
        print(f"Language: {result.language}")
        print(f"Complexity: {result.complexity}")
        print(f"Dependencies: {result.dependencies}")
        print(f"\nCode:\n{result.code}")
        
        # Example 3: Code with tests
        print("\n3. Generating code with tests...")
        code_with_tests = generate_code(
            client,
            "Create a function to validate email addresses",
            include_tests=True
        )
        print(code_with_tests)
        
        # Example 4: Streaming generation
        print("\n4. Streaming code generation...")
        for chunk in generate_code_streaming(
            client,
            "Create a simple calculator class"
        ):
            print(chunk, end='', flush=True)
        print("\n")
        
        # Example 5: Code review
        print("\n5. Reviewing code...")
        sample_code = """
def divide(a, b):
    return a / b
"""
        review = review_code(client, sample_code)
        print(f"Rating: {review.rating}/10")
        print(f"Issues: {review.issues}")
        print(f"Suggestions: {review.suggestions}")
        
        # Example 6: Explain code
        print("\n6. Explaining code...")
        explanation = explain_code(client, sample_code, detail_level="detailed")
        print(explanation)
        
        # Example 7: Generate and execute
        print("\n7. Generate and execute code...")
        result = generate_and_execute(
            client,
            "Print the first 10 fibonacci numbers",
            auto_fix=True
        )
        print(f"Attempts: {result['attempts']}")
        print(f"Output:\n{result['execution_result']['stdout']}")
        
        # Example 8: Refactoring
        print("\n8. Refactoring code...")
        refactored = refactor_code(
            client,
            sample_code,
            ["add error handling", "add type hints", "add docstring"]
        )
        print(refactored)
        
        # Example 9: Language conversion
        print("\n9. Converting Python to JavaScript...")
        python_code = "def greet(name):\n    return f'Hello, {name}!'"
        js_code = convert_code(client, python_code, "python", "javascript")
        print(js_code)
        
        print("\n" + "=" * 80)
        print("All examples completed!")
        print("=" * 80)
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        try:
            client.close()
        except Exception:
            pass

# def execute_code(code: str) -> Dict[str, Any]:
#     """
#     Execute Python code safely in an isolated subprocess with timeout protection.
    
#     This function writes the provided Python code to a temporary file and executes it
#     in a separate Python subprocess. The execution is time-limited to prevent infinite
#     loops or hanging processes. All output (stdout and stderr) is captured and returned
#     along with the exit code.
    
#     Args:
#         code (str): The Python code to execute as a string
    
#     Returns:
#         Dict[str, Any]: A dictionary containing:
#             - stdout (str): Standard output from the code execution
#             - stderr (str): Standard error output from the code execution
#             - returncode (int): The exit code of the process (0 for success)
    
#     Example:
#         >>> code = "print('Hello, World!')"
#         >>> result = execute_code(code)
#         >>> print(result['stdout'])
#         Hello, World!
#         >>> print(result['returncode'])
#         0
    
#     Note:
#         The code execution has a 30-second timeout to prevent runaway processes.
#         The temporary file is automatically cleaned up after execution.
#     """
#     import time
    
#     with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
#         f.write(code)
#         temp_file = f.name

#     try:
#         result = subprocess.run( 
#             ['python', temp_file],
#             capture_output=True,
#             text=True,
#             timeout=30 
#         )

#         return {
#             'stdout': result.stdout,
#             'stderr': result.stderr,
#             'returncode': result.returncode 
#         }
#     finally:
#         # Windows-specific: retry file deletion to handle file locking
#         max_retries = 3
#         for i in range(max_retries):
#             try:
#                 os.unlink(temp_file)
#                 break
#             except PermissionError:
#                 if i < max_retries - 1:
#                     time.sleep(0.1)  # Brief delay before retry
#                 else:
#                     # If still fails, just pass - temp files get cleaned up eventually
#                     pass

# # Usage
# if __name__ == "__main__":
#     client = create_client()
#     code = generate_code(client, "Create a function to calculate fibonacci numbers")
#     result = execute_code(code)
#     print(result)
#     print(code)