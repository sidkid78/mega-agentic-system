"""
Multi-Agent Architecture System for Automated Application Development

This module implements a two-phase approach to building applications:
1. Planning Phase: A planning orchestrator creates detailed architecture and specifications
2. Execution Phase: Specialized coding agents implement the plan using file operation tools

The system separates strategic planning from tactical execution, allowing for:
- Clear decomposition of complex projects
- Specialized expert agents for different components
- Structured implementation with dependency management
- Tool-enabled code generation and file manipulation
"""

from google import genai
from google.genai import types
from google.genai.errors import APIError
from pathlib import Path
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional, Literal
from pydantic import BaseModel, Field
import asyncio
from enum import Enum

from agent_tools_integration import AgentToolsManager

# Configure logging with more detail
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(f'arch_system_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

client = genai.Client()

agent_tools_manager = AgentToolsManager(
    workspace_root="./agent_workspace",
    client=client
)

logger.info("Agent tools manager initialized with SDK integration")

# ============================================================================
# Structured Output Schemas
# ============================================================================

class TaskStatus(str, Enum):
    """Status of a task."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class Component(BaseModel):
    """A component in the architecture."""
    name: str
    type: str  # "frontend", "backend", "database", "api", etc.
    description: str
    technologies: List[str]


class Dependency(BaseModel):
    """A dependency between tasks."""
    task_id: str
    depends_on: List[str]


class TechnicalSpec(BaseModel):
    """Technical specifications for a task."""
    framework: Optional[str] = None
    libraries: List[str] = []
    patterns: List[str] = []
    requirements: List[str] = []


class ImplementationTask(BaseModel):
    """A single implementation task."""
    task_id: str
    expert_role: str
    description: str
    files_to_create: List[str]
    dependencies: List[str] = []
    technical_specs: TechnicalSpec
    priority: int = Field(default=5, ge=1, le=10)
    estimated_complexity: Literal["simple", "moderate", "complex"] = "moderate"


class ArchitecturePlan(BaseModel):
    """Complete architecture and implementation plan."""
    project_name: str
    project_overview: str
    components: List[Component]
    implementation_plan: List[ImplementationTask]
    total_estimated_time: str
    risk_factors: List[str] = []


class TaskResult(BaseModel):
    """Result of executing a task."""
    task_id: str
    status: TaskStatus
    output: str
    files_created: List[str] = []
    errors: List[str] = []
    iterations: int = 0
    execution_time_seconds: float = 0.0


# Planning Orchestrator (no file tools, just thinks)
class PlanningOrchestrator:
    """Creates detailed architecture and expert specifications using structured outputs."""
    
    def __init__(self, client: genai.Client, model: str = "gemini-3.1-pro-preview"):
        logger.info("Initializing PlanningOrchestrator")
        self.client = client
        self.model = model
        logger.info("PlanningOrchestrator initialized successfully")
    
    def plan(self, project_description: str, streaming: bool = False) -> ArchitecturePlan:
        """
        Create detailed implementation plan.
        
        Args:
            project_description: Description of the project to build
            streaming: Whether to stream the planning process
        
        Returns:
            ArchitecturePlan: Structured architecture and implementation plan
        """
        logger.info("Starting planning phase")
        logger.debug(f"Project description length: {len(project_description)} characters")
        
        prompt = f"""Analyze this project and create a detailed implementation plan:

{project_description}

Create a comprehensive plan that includes:
1. Project overview and objectives
2. System architecture with components
3. Detailed implementation tasks with:
   - Clear task IDs
   - Expert roles needed (Frontend Engineer, Backend Engineer, DevOps, etc.)
   - Files to create for each task
   - Dependencies between tasks
   - Technical specifications (frameworks, libraries, patterns)
   - Complexity estimates
4. Risk factors to consider
5. Estimated timeline

Break down complex tasks into manageable pieces. Each task should be implementable by a single expert in one session."""

        config = types.GenerateContentConfig(
            thinking_config=types.ThinkingConfig(
                thinking_level=types.ThinkingLevel.HIGH
            ),   
            include_thoughts=True,
            system_instruction="""You are a Senior Technical Architect with expertise in:
- Software architecture and design patterns
- Full-stack development (frontend, backend, databases)
- DevOps and deployment
- Project planning and task decomposition

Create detailed, actionable plans that expert developers can implement directly.""",
            response_mime_type="application/json",
            response_schema=ArchitecturePlan,
        )
        
        try:
            if streaming:
                logger.info("Using streaming mode for planning")
                return self._plan_streaming(prompt, config)
            else:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=config
                )
                
                plan = ArchitecturePlan.model_validate_json(response.text)
                logger.info(f"Planning completed. Generated {len(plan.implementation_plan)} tasks")
                return plan
        
        except APIError as e:
            logger.error(f"API error during planning: {e.code} - {e.message}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error during planning phase: {str(e)}", exc_info=True)
            raise
    
    def _plan_streaming(self, prompt: str, config: types.GenerateContentConfig) -> ArchitecturePlan:
        """Stream the planning process for real-time feedback."""
        print("🤔 Thinking about architecture...")
        
        full_response = ""
        for chunk in self.client.models.generate_content_stream(
            model=self.model,
            contents=prompt,
            config=config
        ):
            if chunk.text:
                full_response += chunk.text
                print(".", end="", flush=True)
        
        print("\n")
        plan = ArchitecturePlan.model_validate_json(full_response)
        return plan

# Execution Orchestrator (has file tools, executes the plan)
# ============================================================================
# Execution Orchestrator
# ============================================================================

# ============================================================================
# Execution Orchestrator with SDK Integration
# ============================================================================

class ExecutionOrchestrator:
    """Executes implementation plan with specialized coding agents and SDK features."""
    
    def __init__(
        self,
        client: genai.Client,
        agent_tools_manager: AgentToolsManager,
        model: str = "gemini-3.8-flash"
    ):
        logger.info("Initializing ExecutionOrchestrator with SDK integration")
        self.client = client
        self.agent_tools_manager = agent_tools_manager
        self.model = model
        self.tools = self.agent_tools_manager.get_tool_declarations()
        logger.info("ExecutionOrchestrator initialized successfully")
    
    def execute_plan(
        self,
        architecture_plan: ArchitecturePlan,
        use_caching: bool = True,
        streaming: bool = True
    ) -> List[TaskResult]:
        """
        Execute the implementation plan with specialized agents.
        
        Args:
            architecture_plan: The plan to execute
            use_caching: Use SDK caching for large context
            streaming: Stream execution progress
        
        Returns:
            List of task results
        """
        logger.info("Starting execution phase")
        logger.info(f"Total tasks to execute: {len(architecture_plan.implementation_plan)}")
        
        # Optionally cache the project overview for reuse
        cache_name = None
        if use_caching and len(architecture_plan.project_overview) > 1000:
            logger.info("Caching project overview for reuse")
            cache_result = self.agent_tools_manager.execute_tool(
                "create_cache",
                {
                    "cache_key": "project_overview",
                    "contents": f"Project: {architecture_plan.project_name}\n\n{architecture_plan.project_overview}",
                    "ttl": "7200s",  # 2 hours
                    "system_instruction": "You are working on this project. Use this context for all tasks."
                }
            )
            if cache_result.get("success"):
                cache_name = cache_result["cache_name"]
                logger.info(f"Project overview cached: {cache_name}")
        
        results = []
        
        for idx, task in enumerate(architecture_plan.implementation_plan, 1):
            logger.info(f"Executing task {idx}/{len(architecture_plan.implementation_plan)}: {task.task_id}")
            print(f"\n{'='*80}")
            print(f"🔧 Task {idx}/{len(architecture_plan.implementation_plan)}: {task.task_id}")
            print(f"   Role: {task.expert_role}")
            print(f"   Complexity: {task.estimated_complexity}")
            print(f"{'='*80}\n")
            
            try:
                start_time = datetime.now()
                result = self._execute_task(task, cache_name, streaming)
                execution_time = (datetime.now() - start_time).total_seconds()
                result.execution_time_seconds = execution_time
                
                results.append(result)
                logger.info(f"Task {task.task_id} completed in {execution_time:.2f}s")
                
                print(f"\n✅ Task completed in {execution_time:.2f}s")
                if result.files_created:
                    print(f"   Files created: {', '.join(result.files_created)}")
            
            except Exception as e:
                logger.error(f"Error executing task {task.task_id}: {str(e)}", exc_info=True)
                results.append(TaskResult(
                    task_id=task.task_id,
                    status=TaskStatus.FAILED,
                    output="",
                    errors=[str(e)]
                ))
                print(f"\n❌ Task failed: {str(e)}")
        
        logger.info(f"Execution phase completed. {len(results)} tasks processed")
        
       
    def _execute_task(
        self,
        task: ImplementationTask,
        cache_name: Optional[str],
        streaming: bool
    ) -> TaskResult:
        """Execute a single task with a coding agent."""
        logger.debug(f"Creating coding agent for task: {task.task_id}")
        
        # Build detailed prompt
        agent_prompt = f"""You are a {task.expert_role} working on: {task.task_id}

Task Description:
{task.description}

Technical Specifications:
- Framework: {task.technical_specs.framework or 'Not specified'}
- Libraries: {', '.join(task.technical_specs.libraries) or 'None'}
- Patterns: {', '.join(task.technical_specs.patterns) or 'None'}
- Requirements: {', '.join(task.technical_specs.requirements) or 'None'}

Files to Create:
{chr(10).join(f'- {file}' for file in task.files_to_create)}

Dependencies (must be completed first):
{chr(10).join(f'- {dep}' for dep in task.dependencies) if task.dependencies else 'None'}

Instructions:
1. Use read_file to check if dependencies exist
2. Write clean, production-quality code following best practices
3. Use create_file to create each required file
4. Follow the technical specifications exactly
5. Add comments and documentation
6. Consider using upload_to_sdk for large files (images, assets, etc.)
7. Report what you created

Begin implementation now. Use the available tools to create the files."""

        logger.debug(f"Agent prompt created for {task.expert_role}")
        
        # Build config with optional caching
        config = types.GenerateContentConfig(
            tools=self.tools,
            temperature=0.4,
            system_instruction=f"You are an expert {task.expert_role}. Write high-quality, production-ready code."
        )
        
        if cache_name:
            config.cached_content = cache_name
        
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=agent_prompt,
                config=config
            )
            
            # Handle function calls with streaming feedback
            return self._handle_agent_execution(
                response,
                agent_prompt,
                task.task_id,
                streaming
            )
        
        except APIError as e:
            logger.error(f"API error creating coding agent: {e.code} - {e.message}", exc_info=True)
            raise
        except Exception as e:
            logger.error(f"Error creating coding agent: {str(e)}", exc_info=True)
            raise
    
    def _handle_agent_execution(
        self,
        response,
        original_prompt: str,
        task_id: str,
        streaming: bool
    ) -> TaskResult:
        """Handle function calls from the coding agent."""
        logger.debug(f"Starting agent execution for task: {task_id}")
        
        conversation = [original_prompt]
        max_iterations = 30
        iteration = 0
        files_created = []
        errors = []
        
        while response.function_calls and iteration < max_iterations:
            iteration += 1
            logger.info(f"Task {task_id} - Iteration {iteration}/{max_iterations}")
            
            if streaming:
                print(f"  ⚙️  Iteration {iteration}:")
            
            function_responses = []
            
            for fc in response.function_calls:
                logger.debug(f"Function call: {fc.name} with args: {dict(fc.args)}")
                
                if streaming:
                    print(f"     → {fc.name}({self._format_args(dict(fc.args))})")
                
                try:
                    result = self.agent_tools_manager.execute_tool(fc.name, dict(fc.args))
                    
                    if result.get('success'):
                        if fc.name == "create_file":
                            files_created.append(dict(fc.args).get('path', 'unknown'))
                        
                        if streaming:
                            print(f"     ✓ Success")
                    else:
                        error_msg = result.get('error', 'Unknown error')
                        errors.append(f"{fc.name}: {error_msg}")
                        
                        if streaming:
                            print(f"     ✗ Error: {error_msg}")
                
                except Exception as e:
                    logger.error(f"Exception executing tool {fc.name}: {str(e)}", exc_info=True)
                    result = {"success": False, "error": str(e)}
                    errors.append(f"{fc.name}: {str(e)}")
                    
                    if streaming:
                        print(f"     ✗ Exception: {str(e)}")
                
                function_responses.append(
                    types.Part.from_function_response(
                        name=fc.name,
                        response=result
                    )
                )
            
            # Add to conversation
            conversation.append(response.candidates[0].content)
            conversation.append(types.Content(role="tool", parts=function_responses))
            
            try:
                # Continue conversation
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=conversation,
                    config=types.GenerateContentConfig(
                        tools=self.tools,
                        temperature=0.4
                    )
                )
            except Exception as e:
                logger.error(f"Error in conversation iteration {iteration}: {str(e)}", exc_info=True)
                errors.append(f"Iteration {iteration}: {str(e)}")
                break
        
        if iteration >= max_iterations:
            logger.warning(f"Max iterations ({max_iterations}) reached for task {task_id}")
            errors.append(f"Max iterations ({max_iterations}) reached")
        
        # Determine status
        status = TaskStatus.COMPLETED if not errors else TaskStatus.FAILED
        if errors and files_created:
            status = TaskStatus.COMPLETED  # Partial success
        
        result = TaskResult(
            task_id=task_id,
            status=status,
            output=response.text if hasattr(response, 'text') else "",
            files_created=files_created,
            errors=errors,
            iterations=iteration
        )
        
        logger.info(f"Task {task_id} execution completed: {status.value}")
        return result
    
    def _format_args(self, args: Dict[str, Any]) -> str:
        """Format function arguments for display."""
        formatted = []
        for key, value in args.items():
            if isinstance(value, str) and len(value) > 50:
                formatted.append(f"{key}='...{len(value)} chars...'")
            else:
                formatted.append(f"{key}={repr(value)[:50]}")
        return ", ".join(formatted)

# ============================================================================
# Main Application Builder
# ============================================================================

class ApplicationBuilder:
    """Complete application building pipeline."""
    
    def __init__(
        self,
        api_key: Optional[str] = None,
        workspace_root: str = "./agent_workspace"
    ):
        """
        Initialize the application builder.
        
        Args:
            api_key: Gemini API key (uses environment variable if not provided)
            workspace_root: Root directory for generated files
        """
        self.client = genai.Client(api_key=api_key) if api_key else genai.Client()
        self.workspace_root = workspace_root
        
        # Initialize agent tools manager with SDK integration
        self.agent_tools_manager = AgentToolsManager(
            workspace_root=workspace_root,
            client=self.client
        )
        
        logger.info(f"ApplicationBuilder initialized with workspace: {workspace_root}")
    
    def build(
        self,
        project_description: str,
        parallel_execution: bool = False,
        streaming: bool = True,
        save_plan: bool = True
    ) -> Dict[str, Any]:
        """
        Complete pipeline: Planning → Execution.
        
        Args:
            project_description: Description of the project to build
            parallel_execution: Execute independent tasks in parallel
            streaming: Stream progress in real-time
            save_plan: Save the architecture plan to a file
        
        Returns:
            Dictionary with plan and execution results
        """
        logger.info("=" * 80)
        logger.info("Starting application build process")
        logger.info("=" * 80)
        
        print("=" * 80)
        print("🚀 APPLICATION BUILDER")
        print("=" * 80)
        
        try:
            # Phase 1: Planning
            print("\n📋 PHASE 1: Planning & Architecture\n")
            logger.info("Phase 1: Planning & Architecture")
            
            planner = PlanningOrchestrator(self.client)
            architecture = planner.plan(project_description, streaming=streaming)
            
            print(f"\n✅ Architecture Plan Created")
            print(f"   Project: {architecture.project_name}")
            print(f"   Components: {len(architecture.components)}")
            print(f"   Tasks: {len(architecture.implementation_plan)}")
            print(f"   Estimated Time: {architecture.total_estimated_time}")
            
            if architecture.risk_factors:
                print(f"\n⚠️  Risk Factors:")
                for risk in architecture.risk_factors:
                    print(f"   - {risk}")
            
            # Save plan if requested
            if save_plan:
                plan_file = Path(self.workspace_root) / 'architecture_plan.json'
                plan_file.parent.mkdir(parents=True, exist_ok=True)
                plan_file.write_text(architecture.model_dump_json(indent=2))
                logger.info(f"Architecture plan saved to {plan_file}")
                print(f"\n💾 Plan saved to: {plan_file}")
            
            # Phase 2: Execution
            print("\n\n⚙️  PHASE 2: Code Implementation\n")
            logger.info("Phase 2: Code Implementation")
            
            # FIX: Pass agent_tools_manager instead of workspace_root
            executor = ExecutionOrchestrator(
                client=self.client,
                agent_tools_manager=self.agent_tools_manager,
                model="gemini-3.8-flash"
            )
            
            results = executor.execute_plan(
                architecture,
                use_caching=True,
                streaming=streaming
            )
            
            # Summary
            print("\n\n" + "=" * 80)
            print("📊 EXECUTION SUMMARY")
            print("=" * 80)
            
            completed = sum(1 for r in results if r.status == TaskStatus.COMPLETED)
            failed = sum(1 for r in results if r.status == TaskStatus.FAILED)
            total_files = sum(len(r.files_created) for r in results)
            
            print(f"\nTasks Completed: {completed}/{len(results)}")
            print(f"Tasks Failed: {failed}/{len(results)}")
            print(f"Files Created: {total_files}")
            
            if failed > 0:
                print(f"\n⚠️  Failed Tasks:")
                for result in results:
                    if result.status == TaskStatus.FAILED:
                        print(f"   - {result.task_id}")
                        for error in result.errors[:3]:  # Show first 3 errors
                            print(f"     • {error}")
            
            # Show metrics
            print(f"\n📈 Performance Metrics:")
            metrics = self.agent_tools_manager.get_metrics()
            if metrics.get("success"):
                for key, value in metrics["metrics"].items():
                    print(f"   {key}: {value}")
            
            print("\n✅ Build process completed!")
            logger.info("Application build process completed successfully")
            logger.info("=" * 80)
            
            return {
                "architecture": architecture.model_dump(),
                "results": [r.model_dump() for r in results],
                "summary": {
                    "total_tasks": len(results),
                    "completed": completed,
                    "failed": failed,
                    "files_created": total_files
                }
            }
        
        except APIError as e:
            logger.error(f"API error in build process: {e.code} - {e.message}", exc_info=True)
            print(f"\n❌ API Error: {e.message}")
            raise
        except Exception as e:
            logger.error(f"Fatal error in build process: {str(e)}", exc_info=True)
            print(f"\n❌ Error: {str(e)}")
            raise
    
    def close(self):
        """Close the client connection."""
        try:
            self.client.close()
            logger.info("Client connection closed")
        except Exception:
            pass

# ============================================================================
# Usage
# ============================================================================

if __name__ == "__main__":
    logger.info("Starting arch_system.py main execution")
    
    # Example 1: Simple project
    simple_project = """
    Create a todo list web application with:
    - React frontend
    - Node.js Express backend
    - SQLite database
    - REST API
    - Basic authentication
    """
    
    # Example 2: Read from file
    info_file_path = Path(r"C:\Users\sidki\source\repos\ultimate\info.md")
    
    if info_file_path.exists():
        logger.info(f"Reading project description from: {info_file_path}")
        with open(info_file_path, 'r', encoding='utf-8') as f:
            project_description = f.read()
        logger.info(f"Project description loaded ({len(project_description)} characters)")
    else:
        logger.info("Using example project description")
        project_description = simple_project
    
    try:
        # Build the application
        builder = ApplicationBuilder(workspace_root="./agent_workspace")
        
        results = builder.build(
            project_description=project_description,
            parallel_execution=False,  # Set to True for parallel execution
            streaming=True,
            save_plan=True
        )
        
        # Save results
        results_file = Path('./agent_workspace/build_results.json')
        results_file.write_text(json.dumps(results, indent=2))
        logger.info(f"Results saved to {results_file}")
        print(f"\n💾 Results saved to: {results_file}")
        
        builder.close()
        
    except KeyboardInterrupt:
        logger.info("Build interrupted by user")
        print("\n\n⚠️  Build interrupted by user")
    except Exception as e:
        logger.error(f"Application build failed: {str(e)}", exc_info=True)
        print(f"\n❌ Build failed: {str(e)}")
        raise
    
    logger.info("arch_system.py execution completed")

# # Usage
# if __name__ == "__main__":
#     logger.info("Starting arch_system.py main execution")
    
#     # Read the project briefing document
#     info_file_path = Path(r"C:\Users\sidki\source\repos\ultimate\info.md")
#     logger.info(f"Reading project description from: {info_file_path}")
    
#     if info_file_path.exists():
#         with open(info_file_path, 'r', encoding='utf-8') as f:
#             project_content = f.read()
#         logger.info(f"Project description loaded successfully ({len(project_content)} characters)")
#     else:
#         logger.error(f"Project description file not found: {info_file_path}")
#         raise FileNotFoundError(f"Project description file not found: {info_file_path}")

#     try:
#         project_description = builder.build(project_content, agent_tools_manager=agent_tools_manager)
        
#         results_file = 'arch_system_results.json'
#         with open(results_file, 'w') as f:
#             json.dump(project_description, f, indent=2)
#         logger.info(f"Results saved to {results_file}")
#         print(f"{results_file} saved")
#     except Exception as e:
#         logger.error(f"Application build failed: {str(e)}", exc_info=True)
#         raise
    
#     logger.info("arch_system.py execution completed")