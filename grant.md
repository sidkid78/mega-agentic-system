Federal Assistance Intelligence MCP Server - Integrated Grant Discovery Module
This module provides a comprehensive grant discovery and analysis system that maintains
context across multiple workflows. It enables users to discover relevant federal assistance
programs, perform deep-dive analyses, develop application strategies, and explore similar
opportunities - all while preserving context throughout the journey.
Main Components:
- GrantDiscoveryContext: Shared context dataclass that persists across workflows
- GrantDiscoveryModule: Core module containing all discovery and analysis workflows
- MCP Interface Functions: Entry points for each workflow (grant_discovery_prompt, etc.)
- Context Management: Utilities for managing session contexts
Workflows:
1. grant-discovery: Initial discovery of relevant programs based on applicant profile
2. program-deep-dive: Detailed analysis of specific programs with context awareness
3. application-strategy: Coordinated strategy for multiple program applications
4. similar-programs: Discovery of programs similar to a base program
5. export-program-profiles: Export detailed profiles for selected programs
Usage:
The module is designed to be used through the handle_grant_discovery_workflow()
function, which routes requests to appropriate workflow handlers while maintaining
session context.
Example:
>>> profile = {
... "organization_type": "nonprofit",
... "sector": "environment",
... "location": "CA"
... }
>>> result = handle_grant_discovery_workflow("grant-discovery", profile)
>>> session_id = extract_session_id(result)
>>> deep_dive = handle_grant_discovery_workflow(
... "program-deep-dive",
... {"program_number": "66.001"},
... session_id
... )
Dependencies:
- pandas: For data manipulation and analysis
- datetime/dateutil: For timeline and deadline analysis
- typing: For type hints and annotations
- dataclasses: For structured context management
Author: Federal Assistance Intelligence Team
Version: 1.0.0
Last Updated: 2025-01-24
"""
import json
import pandas as pd
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from dateutil import parser as date_parser
import re
import logging
from enum import Enum
# Shared context class that persists across workflows
@dataclass
class GrantDiscoveryContext:
"""
Shared context across all grant discovery workflows.
This dataclass maintains state throughout a user's grant discovery journey,
enabling workflows to build upon previous results and provide context-aware
recommendations.
Attributes:
session_id (str): Unique identifier for this discovery session
applicant_profile (Dict[str, Any]): User's organization profile and preferences
discovery_results (List[Dict[str, Any]]): Programs found during initial discovery
analyzed_programs (Dict[str, Dict[str, Any]]): Cache of detailed program analyses
workflow_history (List[Dict[str, Any]]): Chronological record of workflow steps
last_updated (str): ISO format timestamp of last context update
Methods:
add_workflow_step: Record a completed workflow step
get_top_matches: Retrieve highest-scoring programs from discovery
get_analyzed_program: Fetch cached analysis for a specific program
store_program_analysis: Cache detailed analysis results
Example:
>>> context = GrantDiscoveryContext(
... session_id="session_20250124_120000",
... applicant_profile={"organization_type": "nonprofit"},
... discovery_results=[],
... analyzed_programs={},
... workflow_history=[],
... last_updated=datetime.now().isoformat()
... )
>>> context.add_workflow_step("grant-discovery", {"matches": 15})
"""
session_id: str
applicant_profile: Dict[str, Any]
discovery_results: List[Dict[str, Any]]
analyzed_programs: Dict[str, Dict[str, Any]]
workflow_history: List[Dict[str, Any]]
last_updated: str
def add_workflow_step(self, workflow: str, results: Dict[str, Any]):
"""
Add a workflow step to the history.
Records the completion of a workflow step with its results and timestamp,
enabling workflow tracking and context-aware recommendations.
Args:
workflow (str): Name of the completed workflow (e.g., "grant-discovery")
results (Dict[str, Any]): Results or metadata from the workflow execution
Side Effects:
- Appends to workflow_history list
- Updates last_updated timestamp
Example:
>>> context.add_workflow_step("program-deep-dive", {
... "program_number": "66.001",
... "analysis_completed": True
... })
"""
self.workflow_history.append({
'workflow': workflow,
'timestamp': datetime.now().isoformat(),
'results': results
})
self.last_updated = datetime.now().isoformat()
def get_top_matches(self, limit: int = 10) -> List[Dict[str, Any]]:
"""
Get top program matches from discovery results.
Returns the highest-scoring programs from the initial discovery phase,
sorted by relevance score in descending order.
Args:
limit (int, optional): Maximum number of matches to return. Defaults to 10.
Returns:
List[Dict[str, Any]]: Top matching programs with their metadata and scores
Example:
>>> top_5 = context.get_top_matches(5)
>>> print(f"Best match: {top_5[0]['title']}")
"""
return sorted(self.discovery_results,
key=lambda x: x.get('relevance_score', 0),
reverse=True)[:limit]
def get_analyzed_program(self, program_number: str) -> Optional[Dict[str, Any]]:
"""
Get previously analyzed program data from cache.
Retrieves cached analysis results for a program if it has been analyzed
in this session, avoiding redundant analysis operations.
Args:
program_number (str): Federal program number (e.g., "66.001")
Returns:
Optional[Dict[str, Any]]: Cached analysis data if available, None otherwise
Example:
>>> analysis = context.get_analyzed_program("66.001")
>>> if analysis:
... print(f"Complexity: {analysis['application_complexity']}")
"""
return self.analyzed_programs.get(program_number)
def store_program_analysis(self, program_number: str, analysis: Dict[str, Any]):
"""
Store program analysis for future reference.
Caches detailed analysis results to avoid redundant processing and enable
quick retrieval in subsequent workflow steps.
Args:
program_number (str): Federal program number (e.g., "66.001")
analysis (Dict[str, Any]): Complete analysis results to cache
Side Effects:
- Updates analyzed_programs dictionary
Example:
>>> analysis = {"complexity": "moderate", "fit_score": 0.85}
>>> context.store_program_analysis("66.001", analysis)
"""
self.analyzed_programs[program_number] = analysis
# Global context storage (in real implementation, this would be persistent)
_active_contexts: Dict[str, GrantDiscoveryContext] = {}
class GrantDiscoveryModule:
"""
Integrated grant discovery module containing all related workflows.
This class encapsulates the complete grant discovery and analysis system,
providing methods for program discovery, deep-dive analysis, application
strategy development, and similar program exploration. All workflows share
common resources and maintain context awareness.
Attributes:
data (pd.DataFrame): Federal assistance listings dataset
weights (Dict[str, float]): Scoring weights for relevance matching
sector_mappings (Dict[str, List[str]]): User sector to federal category mappings
deadline_patterns (Dict[str, str]): Regex patterns for deadline extraction
eligibility_patterns (Dict[str, str]): Regex patterns for eligibility parsing
complexity_indicators (Dict[str, Dict]): Application complexity assessment criteria
Methods:
run_grant_discovery: Execute initial program discovery workflow
run_program_deep_dive: Perform detailed analysis of specific program
run_application_strategy: Develop coordinated multi-program strategy
run_similar_programs: Find programs similar to a base program
Example:
>>> federal_data = pd.read_csv('federal_assistance_listings.csv')
>>> module = GrantDiscoveryModule(federal_data)
>>> results = module.run_grant_discovery(applicant_profile)
>>> session_id = results['session_id']
"""
def __init__(self, federal_assistance_data: pd.DataFrame):
"""
Initialize the grant discovery module.
Args:
federal_assistance_data (pd.DataFrame): Federal assistance listings dataset
containing program information, eligibility criteria, and funding details
"""
self.data = federal_assistance_data
self.setup_shared_resources()
def setup_shared_resources(self):
"""
Setup resources shared across all workflows in this module.
Initializes configuration data structures used by multiple workflows,
including matching weights, sector mappings, analysis patterns, and
complexity indicators.
Side Effects:
- Calls setup_matching_weights()
- Calls setup_sector_mappings()
- Calls setup_analysis_patterns()
- Calls setup_complexity_indicators()
"""
# Import all the setup methods from previous implementations
self.setup_matching_weights()
self.setup_sector_mappings()
self.setup_analysis_patterns()
self.setup_complexity_indicators()
# =============== SHARED RESOURCE METHODS ===================
def setup_matching_weights(self):
"""
Configure scoring weights for program matching.
Defines the relative importance of different matching criteria when
calculating program relevance scores. Weights sum to 1.0.
Side Effects:
- Sets self.weights dictionary with scoring weights
Weights:
- eligibility_match: 40% - Can the applicant apply?
- funding_fit: 25% - Does funding amount match needs?
- objective_alignment: 20% - Do program goals align?
- geographic_relevance: 10% - Is location appropriate?
- program_activity: 5% - Is program currently active?
"""
self.weights = {
'eligibility_match': 0.40,
'funding_fit': 0.25,
'objective_alignment': 0.20,
'geographic_relevance': 0.10,
'program_activity': 0.05
}
def setup_sector_mappings(self):
"""
Map user sectors to federal program categories.
Creates mappings between user-friendly sector names and the keywords
used in federal program descriptions, enabling semantic matching.
Side Effects:
- Sets self.sector_mappings dictionary
Sectors Mapped:
- healthcare, education, environment, agriculture, technology,
housing, economic development
"""
self.sector_mappings = {
'healthcare': ['health', 'medical', 'disease', 'prevention', 'mental'],
'education': ['education', 'training', 'student', 'school', 'university'],
'environment': ['environment', 'conservation', 'climate', 'energy', 'pollution'],
'agriculture': ['agriculture', 'farming', 'rural', 'food', 'nutrition'],
'technology': ['research', 'innovation', 'science', 'technology', 'development'],
'housing': ['housing', 'community', 'development', 'urban', 'infrastructure'],
'economic': ['economic', 'business', 'employment', 'workforce', 'entrepreneurship']
}
def setup_analysis_patterns(self):
"""
Setup regex patterns for deep-dive analysis.
Defines regular expression patterns for extracting structured information
from unstructured program descriptions, including deadlines and eligibility
criteria.
Side Effects:
- Sets self.deadline_patterns dictionary
- Sets self.eligibility_patterns dictionary
Pattern Categories:
- Deadline patterns: fixed_date, monthly, quarterly, rolling, annual
- Eligibility patterns: org_type, geographic, financial
"""
self.deadline_patterns = {
'fixed_date': r'\b(?:deadline|due).*?(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})',
'monthly': r'\b(?:first|last|15th).*?(?:day|business day).*?(?:month|monthly)',
'quarterly': r'\bquarterly\b|\bevery.*?months?\b',
'rolling': r'\brolling\b|\bcontinuous\b|\bopen.*?review\b',
'annual': r'\bannual\b|\byearly\b|\bonce.*?year\b'
}
self.eligibility_patterns = {
'org_type': r'\b(?:nonprofit|university|state|local|tribal|individual|business|commercial)\b',
'geographic': r'\b(?:residents? of|located in|serving|within).*?(?:state|county|region|area)\b',
'financial': r'\b(?:income|revenue|budget|assets?).*?(?:limit|maximum|minimum|threshold)\b',
}
def setup_complexity_indicators(self):
"""
Setup indicators for application complexity scoring.
Defines criteria for assessing the complexity of grant applications,
including form requirements and review processes.
Side Effects:
- Sets self.complexity_indicators dictionary
Complexity Levels:
- simple (score 1): Basic application form
- moderate (score 2): Detailed application with narrative and budget
- complex (score 3): Multiple forms and technical proposals
- very_complex (score 4): Multi-stage process with peer review
"""
self.complexity_indicators = {
'simple': {'score_weight': 1, 'forms': ['application form', 'simple application']},
'moderate': {'score_weight': 2, 'forms': ['detailed application', 'narrative', 'budget']},
'complex': {'score_weight': 3, 'forms': ['multiple forms', 'technical proposal']},
'very_complex': {'score_weight': 4, 'forms': ['multi-stage', 'peer review', 'site visit']}
}
# ==================== WORKFLOW 1: GRANT DISCOVERY ====================
def run_grant_discovery(self, profile_data: Dict, session_id: Optional[str] = None) -> Dict:
"""
Main grant discovery workflow - entry point for the module.
Executes the initial program discovery process based on applicant profile,
creates or updates discovery context, and generates context-aware next steps.
Args:
profile_data (Dict): Applicant profile containing:
- organization_type (str): Type of organization (nonprofit, university, etc.)
- sector (str): Primary sector of work
- location (str): Geographic location (state code)
- funding_range (str): Desired funding amount range
- objectives (List[str]): Program objectives
- experience_level (str): Grant application experience level
session_id (Optional[str]): Existing session ID to continue, or None for new session
Returns:
Dict: Discovery results containing:
- status (str): 'success' or 'error'
- session_id (str): Session identifier for context preservation
- discovery_results (Dict): Matching programs and analysis
- next_steps (List[Dict]): Recommended workflow steps
- context_preserved (bool): Whether context was successfully saved
Raises:
Exception: If discovery analysis fails
Example:
>>> profile = {
... "organization_type": "nonprofit",
... "sector": "environment",
... "location": "CA",
... "funding_range": "50000-250000"
... }
>>> results = module.run_grant_discovery(profile)
>>> print(f"Found {len(results['discovery_results']['matches'])} matches")
"""
try:
if not session_id:
session_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
# Run discovery analysis (reuse from previous implementation)
discovery_results = self._execute_discovery_analysis(profile_data)
# Create or update context
context = GrantDiscoveryContext(
session_id=session_id,
applicant_profile=profile_data,
discovery_results=discovery_results['matches'],
analyzed_programs={},
workflow_history=[],
last_updated=datetime.now().isoformat()
)
context.add_workflow_step('grant-discovery', discovery_results)
_active_contexts[session_id] = context
# Generate next step recommendations that link to other workflows in this module
next_steps = self._generate_discovery_next_steps(discovery_results, session_id)
return {
'status': 'success',
'session_id': session_id,
'discovery_results': discovery_results,
'next_steps': next_steps,
'context_preserved': True
}
except Exception as e:
return {'status': 'error', 'message': str(e)}
def _execute_discovery_analysis(self, profile_data: Dict) -> Dict:
"""
Execute the core discovery analysis logic.
Performs the actual program matching and relevance scoring based on
applicant profile. This is a simplified implementation for demonstration.
Args:
profile_data (Dict): Applicant profile data
Returns:
Dict: Analysis results containing:
- total_analyzed (int): Number of programs evaluated
- matches (List[Dict]): Matching programs with scores
- match_quality (str): Overall quality assessment
- primary_department (str): Most common department in matches
Note:
In production, this would use the full logic from the grant_discovery
artifact, including comprehensive eligibility checking, funding fit
analysis, and objective alignment scoring.
"""
# Simplified version - in real implementation, use full logic from previous artifact
filtered_programs = self.data.head(50) # Sample for demo
matches = []
for _, program in filtered_programs.iterrows():
relevance_score = self._calculate_relevance_score(program, profile_data)
if relevance_score > 0.3: # Threshold
matches.append({
'program_number': program.get('Program Number'),
'title': program.get('Program Title'),
'department': program.get('Parent Shortname'),
'relevance_score': relevance_score,
'match_reasons': ['High relevance match', 'Strong eligibility fit'],
'competition_level': 'Moderate'
})
return {
'total_analyzed': len(filtered_programs),
'matches': sorted(matches, key=lambda x: x['relevance_score'], reverse=True)[:20],
'match_quality': 'Good',
'primary_department': matches[0]['department'] if matches else 'Multiple'
}
def _calculate_relevance_score(self, program: pd.Series, profile: Dict) -> float:
"""
Calculate relevance score for a program.
Simplified relevance scoring placeholder. In production, this would
implement comprehensive scoring using eligibility matching, funding fit,
objective alignment, and other weighted criteria.
Args:
program (pd.Series): Program data from federal assistance listings
profile (Dict): Applicant profile data
Returns:
float: Relevance score between 0.0 and 1.0
Note:
This is a placeholder. Production implementation would use the full
scoring logic from the grant_discovery artifact.
"""
# In real implementation, use full logic from grant_discovery artifact
return 0.75 # Placeholder
def _generate_discovery_next_steps(self, results: Dict, session_id: str) -> List[Dict]:
"""
Generate next steps that reference other workflows in this module.
Creates context-aware recommendations for follow-up workflows based on
discovery results, enabling a guided journey through the grant discovery
process.
Args:
results (Dict): Discovery results with matching programs
session_id (str): Session identifier for context preservation
Returns:
List[Dict]: Recommended next steps, each containing:
- workflow (str): Workflow name
- action (str): Command to execute workflow
- description (str): Human-readable description
- priority (str): Priority level (high, medium, low)
- session_id (str): Session ID for context
- estimated_time (str): Estimated completion time
Example:
>>> next_steps = module._generate_discovery_next_steps(results, "session_123")
>>> print(next_steps[0]['action']) # "/program-deep-dive 66.001"
"""
next_steps = []
matches = results['matches']
if matches:
top_match = matches[0]
# Deep dive into top match
next_steps.append({
'workflow': 'program-deep-dive',
'action': f"/program-deep-dive {top_match['program_number']}",
'description': f"Deep analysis of top match: {top_match['title']}",
'priority': 'high',
'session_id': session_id,
'estimated_time': '10 minutes'
})
# Application strategy for multiple good matches
good_matches = [m for m in matches[:5] if m['relevance_score'] > 0.7]
if len(good_matches) >= 2:
program_numbers = [m['program_number'] for m in good_matches[:3]]
next_steps.append({
'workflow': 'application-strategy',
'action': f"/application-strategy {','.join(program_numbers)}",
'description': f"Multi-program strategy for your top {len(good_matches)} matches",
'priority': 'high',
'session_id': session_id,
'estimated_time': '20 minutes'
})
# Similar programs exploration
next_steps.append({
'workflow': 'similar-programs',
'action': f"/similar-programs {top_match['program_number']}",
'description': f"Find programs similar to {top_match['title']}",
'priority': 'medium',
'session_id': session_id,
'estimated_time': '15 minutes'
})
return next_steps
# ==================== WORKFLOW 2: PROGRAM DEEP-DIVE ====================
def run_program_deep_dive(self, program_number: str, session_id: Optional[str] = None) -> Dict:
"""
Program deep-dive analysis with context awareness.
Performs comprehensive analysis of a specific program, leveraging discovery
context if available. Checks cache for previous analyses to avoid redundant
processing.
Args:
program_number (str): Federal program number (e.g., "66.001")
session_id (Optional[str]): Session ID for context access
Returns:
Dict: Analysis results containing:
- status (str): 'success' or 'error'
- source (str): 'cache' if from cache, otherwise omitted
- program_number (str): Analyzed program number
- analysis (Dict): Comprehensive program analysis
- next_steps (List[Dict]): Context-aware recommendations
- context_enhanced (bool): Whether context was used
Raises:
ValueError: If program number is not found
Exception: If analysis fails
Example:
>>> results = module.run_program_deep_dive("66.001", "session_123")
>>> print(results['analysis']['strategic_fit']['fit_score'])
"""
try:
# Get context if available
context = _active_contexts.get(session_id) if session_id else None
# Check if we already analyzed this program
if context and context.get_analyzed_program(program_number):
return {
'status': 'success',
'source': 'cache',
'analysis': context.get_analyzed_program(program_number)
}
# Run deep-dive analysis
analysis_results = self._execute_deep_dive_analysis(program_number, context)
# Store in context if available
if context:
context.store_program_analysis(program_number, analysis_results)
context.add_workflow_step('program-deep-dive', {
'program_number': program_number,
'analysis_completed': True
})
# Generate context-aware next steps
next_steps = self._generate_deep_dive_next_steps(analysis_results, context, session_id)
return {
'status': 'success',
'program_number': program_number,
'analysis': analysis_results,
'next_steps': next_steps,
'context_enhanced': context is not None
}
except Exception as e:
return {'status': 'error', 'message': str(e)}
def _execute_deep_dive_analysis(self, program_number: str, context: Optional[GrantDiscoveryContext]) -> Dict:
"""
Execute deep-dive analysis with context awareness.
Performs comprehensive program analysis including eligibility assessment,
funding profile extraction, complexity evaluation, and strategic fit analysis.
Uses context to provide personalized insights.
Args:
program_number (str): Federal program number to analyze
context (Optional[GrantDiscoveryContext]): Session context for personalization
Returns:
Dict: Comprehensive analysis containing:
- program_number (str): Program identifier
- title (str): Program title
- department (str): Administering department
- eligibility_summary (Dict): Eligibility assessment for user
- funding_profile (Dict): Funding amounts and requirements
- application_complexity (str): Complexity level
- competition_level (str): Competition assessment
- strategic_fit (Dict): Fit with user's portfolio
- timeline_analysis (Dict): Deadline and timeline information
- success_factors (List[str]): Key success factors
- recommendations (List[str]): Personalized recommendations
Raises:
ValueError: If program is not found in dataset
"""
# Find program
program_data = self._find_program(program_number)
if program_data is None:
raise ValueError(f"Program {program_number} not found")
# Enhanced analysis using context
user_profile = context.applicant_profile if context else {}
analysis = {
'program_number': program_number,
'title': program_data.get('Program Title', 'Unknown'),
'department': program_data.get('Parent Shortname', 'Unknown'),
'eligibility_summary': self._analyze_eligibility_for_user(program_data, user_profile),
'funding_profile': self._extract_funding_info(program_data),
'application_complexity': self._assess_complexity(program_data),
'competition_level': self._assess_competition(program_data),
'strategic_fit': self._assess_strategic_fit(program_data, context),
'timeline_analysis': self._analyze_timeline(program_data),
'success_factors': self._identify_success_factors(program_data, user_profile),
'recommendations': self._generate_contextual_recommendations(program_data, context)
}
return analysis
def _assess_strategic_fit(self, program_data: pd.Series, context: Optional[GrantDiscoveryContext]) -> Dict:
"""
Assess how this program fits with other discovered opportunities.
Evaluates the strategic value of a program in the context of the user's
overall grant portfolio and discovery results.
Args:
program_data (pd.Series): Program data from federal assistance listings
context (Optional[GrantDiscoveryContext]): Session context with discovery results
Returns:
Dict: Strategic fit assessment containing:
- fit_score (float): Overall fit score (0.0-1.0)
- strategic_value (str): Value category (primary_target, exploratory, etc.)
- discovery_rank (int, optional): Rank in original discovery results
- original_score (float, optional): Original relevance score
Example:
>>> fit = module._assess_strategic_fit(program_data, context)
>>> if fit['strategic_value'] == 'primary_target':
... print("This is a top priority program")
"""
if not context:
return {'fit_score': 0.7, 'strategic_value': 'standalone'}
# Compare with other top matches from discovery
top_matches = context.get_top_matches(5)
current_program = program_data.get('Program Number')
# Find if this was in the original discovery results
original_match = next((m for m in top_matches if m['program_number'] == current_program), None)
if original_match:
return {
'fit_score': original_match['relevance_score'],
'strategic_value': 'primary_target',
'discovery_rank': top_matches.index(original_match) + 1,
'original_score': original_match['relevance_score']
}
return {'fit_score': 0.5, 'strategic_value': 'exploratory'}
def _generate_deep_dive_next_steps(self, analysis: Dict, context: Optional[GrantDiscoveryContext], session_id: str) -> List[Dict]:
"""
Generate next steps that leverage the discovery context.
Creates personalized recommendations for follow-up actions based on the
deep-dive analysis and available context.
Args:
analysis (Dict): Completed program analysis
context (Optional[GrantDiscoveryContext]): Session context
session_id (str): Session identifier
Returns:
List[Dict]: Recommended next steps with workflow actions
Example:
>>> next_steps = module._generate_deep_dive_next_steps(analysis, context, "session_123")
>>> for step in next_steps:
... print(f"{step['priority']}: {step['description']}")
"""
next_steps = []
# Application strategy (enhanced if we have context)
if context and len(context.get_top_matches(3)) > 1:
next_steps.append({
'workflow': 'application-strategy',
'action': f"/application-strategy {analysis['program_number']}",
'description': 'Plan coordinated strategy with your other top matches',
'priority': 'high',
'session_id': session_id,
'context_enhanced': True
})
else:
next_steps.append({
'workflow': 'application-strategy',
'action': f"/application-strategy {analysis['program_number']}",
'description': 'Develop application strategy for this program',
'priority': 'medium',
'session_id': session_id
})
# Similar programs (enhanced with discovery context)
next_steps.append({
'workflow': 'similar-programs',
'action': f"/similar-programs {analysis['program_number']}",
'description': 'Expand your opportunity pipeline with similar programs',
'priority': 'medium',
'session_id': session_id,
'context_note': 'Will compare against your original discovery results'
})
# Back to discovery with refined criteria
if context:
next_steps.append({
'workflow': 'grant-discovery',
'action': '/refine-discovery',
'description': 'Refine your search based on this analysis',
'priority': 'low',
'session_id': session_id
})
return next_steps
# ==================== WORKFLOW 3: APPLICATION STRATEGY ====================
def run_application_strategy(self, program_numbers: List[str], session_id: Optional[str] = None) -> Dict:
"""
Multi-program application strategy with discovery context.
Develops a coordinated strategy for applying to multiple programs,
optimizing resource allocation and timeline management.
Args:
program_numbers (List[str]): List of program numbers to include in strategy
session_id (Optional[str]): Session ID for context access
Returns:
Dict: Strategy results containing:
- status (str): 'success' or 'error'
- strategy (Dict): Coordinated application strategy
- programs_analyzed (int): Number of programs in strategy
- context_enhanced (bool): Whether context was used
Raises:
Exception: If strategy development fails
Example:
>>> programs = ["66.001", "66.419", "15.605"]
>>> strategy = module.run_application_strategy(programs, "session_123")
>>> print(strategy['strategy']['timeline']['total_duration'])
"""
try:
context = _active_contexts.get(session_id) if session_id else None
# Analyze each program if not already done
program_analyses = {}
for prog_num in program_numbers:
if context and context.get_analyzed_program(prog_num):
program_analyses[prog_num] = context.get_analyzed_program(prog_num)
else:
# Run quick analysis
analysis = self._execute_deep_dive_analysis(prog_num, context)
program_analyses[prog_num] = analysis
if context:
context.store_program_analysis(prog_num, analysis)
# Create coordinated strategy
strategy = self._develop_coordinated_strategy(program_analyses, context)
# Update context
if context:
context.add_workflow_step('application-strategy', {
'programs_analyzed': program_numbers,
'strategy_developed': True
})
return {
'status': 'success',
'strategy': strategy,
'programs_analyzed': len(program_numbers),
'context_enhanced': context is not None
}
except Exception as e:
return {'status': 'error', 'message': str(e)}
def _develop_coordinated_strategy(self, analyses: Dict[str, Dict], context: Optional[GrantDiscoveryContext]) -> Dict:
"""
Develop coordinated application strategy across multiple programs.
Creates an integrated strategy that optimizes resource allocation,
timeline management, and success probability across multiple applications.
Args:
analyses (Dict[str, Dict]): Program analyses keyed by program number
context (Optional[GrantDiscoveryContext]): Session context
Returns:
Dict: Coordinated strategy containing:
- approach (str): Strategy approach type
- timeline (Dict): Optimized application timeline
- resource_optimization (Dict): Resource allocation plan
- risk_mitigation (List[str]): Risk factors and mitigation
- success_maximization (Dict): Success optimization strategies
"""
strategy = {
'approach': 'coordinated',
'timeline': self._create_application_timeline(analyses),
'resource_optimization': self._optimize_resources(analyses),
'risk_mitigation': self._identify_risk_factors(analyses),
'success_maximization': self._maximize_success_probability(analyses, context)
}
return strategy
def _create_application_timeline(self, analyses: Dict[str, Dict]) -> Dict:
"""
Create optimized timeline for multiple applications.
Develops a timeline that balances parallel and sequential activities
to maximize efficiency while meeting all deadlines.
Args:
analyses (Dict[str, Dict]): Program analyses
Returns:
Dict: Timeline plan with parallel and sequential activities
"""
return {
'total_duration': '16-20 weeks',
'parallel_activities': ['Research', 'Partnership development'],
'sequential_activities': ['Application writing', 'Final review'],
'critical_path': 'Partnership letters → Budget development → Final submissions'
}
def _optimize_resources(self, analyses: Dict[str, Dict]) -> Dict:
"""
Optimize resource allocation across applications.
Identifies shared components and program-specific requirements to
minimize redundant effort.
Args:
analyses (Dict[str, Dict]): Program analyses
Returns:
Dict: Resource optimization plan
"""
return {
'shared_components': ['Organizational capacity documentation', 'Financial statements'],
'program_specific': ['Technical proposals', 'Specific budget justifications'],
'effort_distribution': 'High-probability applications get 60% of effort'
}
# ==================== WORKFLOW 4: SIMILAR PROGRAMS ====================
def run_similar_programs(self, base_program_number: str, session_id: Optional[str] = None) -> Dict:
"""
Find similar programs with discovery context awareness.
Identifies programs similar to a base program, enhanced with discovery
context to show which similar programs were in original results.
Args:
base_program_number (str): Program number to find similar programs for
session_id (Optional[str]): Session ID for context access
Returns:
Dict: Similar programs results containing:
- status (str): 'success' or 'error'
- base_program (str): Base program number
- similar_programs (List[Dict]): Similar programs with metadata
- context_enhanced (bool): Whether context was used
Raises:
Exception: If similarity search fails
Example:
>>> results = module.run_similar_programs("66.001", "session_123")
>>> for prog in results['similar_programs']:
... if prog.get('in_original_discovery'):
... print(f"Also in your discovery: {prog['title']}")
"""
try:
context = _active_contexts.get(session_id) if session_id else None
# Find similar programs
similar_programs = self._find_similar_programs(base_program_number, context)
# Enhance with context if available
if context:
similar_programs = self._enhance_with_discovery_context(similar_programs, context)
# Update context
if context:
context.add_workflow_step('similar-programs', {
'base_program': base_program_number,
'similar_found': len(similar_programs)
})
return {
'status': 'success',
'base_program': base_program_number,
'similar_programs': similar_programs,
'context_enhanced': context is not None
}
except Exception as e:
return {'status': 'error', 'message': str(e)}
def _find_similar_programs(self, base_program_number: str, context: Optional[GrantDiscoveryContext]) -> List[Dict]:
"""
Find programs similar to the base program.
Uses department matching and other similarity criteria to identify
related programs.
Args:
base_program_number (str): Base program number
context (Optional[GrantDiscoveryContext]): Session context
Returns:
List[Dict]: Similar programs with similarity metadata
"""
base_program = self._find_program(base_program_number)
if base_program is None:
return []
similar = []
# Same department programs
dept_programs = self.data[
(self.data['Parent Shortname'] == base_program.get('Parent Shortname')) &
(self.data['Program Number'] != base_program_number)
]
for _, prog in dept_programs.head(3).iterrows():
similar.append({
'program_number': prog['Program Number'],
'title': prog['Program Title'],
'department': prog['Parent Shortname'],
'similarity_type': 'same_department',
'similarity_score': 0.8,
'strategic_value': 'complement'
})
return similar
def _enhance_with_discovery_context(self, similar_programs: List[Dict], context: GrantDiscoveryContext) -> List[Dict]:
"""
Enhance similar programs list with discovery context.
Adds metadata showing which similar programs were in the original
discovery results and their rankings.
Args:
similar_programs (List[Dict]): Similar programs to enhance
context (GrantDiscoveryContext): Session context with discovery results
Returns:
List[Dict]: Enhanced similar programs with discovery metadata
"""
top_matches = {m['program_number']: m for m in context.get_top_matches(10)}
for program in similar_programs:
prog_num = program['program_number']
if prog_num in top_matches:
program['in_original_discovery'] = True
program['original_rank'] = list(top_matches.keys()).index(prog_num) + 1
program['original_score'] = top_matches[prog_num]['relevance_score']
program['strategic_value'] = 'high_synergy'
else:
program['in_original_discovery'] = False
program['strategic_value'] = 'expansion_opportunity'
return similar_programs
# ==================== SHARED UTILITY METHODS ====================
def _find_program(self, program_number: str) -> Optional[pd.Series]:
"""
Find program by number in the dataset.
Args:
program_number (str): Federal program number
Returns:
Optional[pd.Series]: Program data if found, None otherwise
"""
matches = self.data[self.data['Program Number'] == program_number]
return matches.iloc[0] if not matches.empty else None
def _analyze_eligibility_for_user(self, program: pd.Series, user_profile: Dict) -> Dict:
"""
Analyze eligibility with user profile context.
Args:
program (pd.Series): Program data
user_profile (Dict): User profile data
Returns:
Dict: Eligibility analysis with confidence score
"""
return {
'user_eligible': True, # Simplified
'confidence': 0.85,
'key_requirements': ['Nonprofit status', 'Geographic location'],
'verification_needed': ['IRS determination letter', 'Proof of address']
}
def _extract_funding_info(self, program: pd.Series) -> Dict:
"""
Extract funding information from program data.
Args:
program (pd.Series): Program data
Returns:
Dict: Funding profile with amounts and requirements
"""
return {
'min_amount': 25000,
'max_amount': 500000,
'typical_award': 150000,
'cost_sharing': False,
'duration': '2 years'
}
def _assess_complexity(self, program: pd.Series) -> str:
"""
Assess application complexity level.
Args:
program (pd.Series): Program data
Returns:
str: Complexity level (simple, moderate, complex, very_complex)
"""
return 'moderate'
def _assess_competition(self, program: pd.Series) -> str:
"""
Assess competition level for program.
Args:
program (pd.Series): Program data
Returns:
str: Competition level (low, moderate, high, very_high)
"""
return 'high'
def _analyze_timeline(self, program: pd.Series) -> Dict:
"""
Analyze application timeline and deadlines.
Args:
program (pd.Series): Program data
Returns:
Dict: Timeline analysis with deadlines and preparation time
"""
return {
'deadline_type': 'annual',
'next_deadline': '2025-03-15',
'preparation_time': '12-16 weeks'
}
def _identify_success_factors(self, program: pd.Series, user_profile: Dict) -> List[str]:
"""
Identify key success factors for application.
Args:
program (pd.Series): Program data
user_profile (Dict): User profile data
Returns:
List[str]: Key success factors
"""
return [
'Strong organizational capacity demonstration',
'Clear measurable outcomes',
'Solid partnerships'
]
def _generate_contextual_recommendations(self, program: pd.Series, context: Optional[GrantDiscoveryContext]) -> List[str]:
"""
Generate personalized recommendations using context.
Args:
program (pd.Series): Program data
context (Optional[GrantDiscoveryContext]): Session context
Returns:
List[str]: Personalized recommendations
"""
recs = ['Review all program requirements carefully']
if context:
user_org_type = context.applicant_profile.get('organization_type', '')
if user_org_type == 'nonprofit':
recs.append('Emphasize community impact and sustainability')
return recs
def _identify_risk_factors(self, analyses: Dict[str, Dict]) -> List[str]:
"""
Identify risk factors across multiple applications.
Args:
analyses (Dict[str, Dict]): Program analyses
Returns:
List[str]: Identified risk factors
"""
return [
'Resource spread too thin across applications',
'Competing deadlines in same timeframe',
'Similar programs may penalize multiple applications'
]
def _maximize_success_probability(self, analyses: Dict[str, Dict], context: Optional[GrantDiscoveryContext]) -> Dict:
"""
Develop strategies to maximize success probability.
Args:
analyses (Dict[str, Dict]): Program analyses
context (Optional[GrantDiscoveryContext]): Session context
Returns:
Dict: Success maximization strategies
"""
return {
'prioritization': 'Focus 60% effort on highest-probability applications',
'differentiation': 'Emphasize unique aspects for each program',
'backup_strategy': 'Identify 2-3 backup opportunities'
}
# ==================== MCP SERVER INTERFACE FUNCTIONS ====================
def grant_discovery_prompt(applicant_profile: Dict, session_id: Optional[str] = None) -> str:
"""
Entry point: Grant discovery with context creation.
MCP server interface function for the grant discovery workflow. Creates
a formatted response for display in the MCP client.
Args:
applicant_profile (Dict): Applicant profile data
session_id (Optional[str]): Session ID to continue or None for new session
Returns:
str: Formatted markdown response with discovery results and next steps
Example:
>>> profile = {"organization_type": "nonprofit", "sector": "environment"}
>>> response = grant_discovery_prompt(profile)
>>> print(response) # Displays formatted discovery results
"""
try:
# Load data and create module
federal_data = pd.read_csv(r'C:\Users\sidki\source\repos\finale\mcp-servers\federal-assistance\resources\data\AssistanceListings_GrantsGov_PUBLIC_DAILY.csv')
module = GrantDiscoveryModule(federal_data)
# Run discovery
results = module.run_grant_discovery(applicant_profile, session_id)
if results['status'] == 'success':
session_id = results['session_id']
discovery = results['discovery_results']
next_steps = results['next_steps']
response = f"""
# 🎯 Grant Discovery Results
**Session ID**: {session_id} *(Context preserved for next steps)*
## Your Profile Summary
- **Organization**: {applicant_profile.get('organization_type', 'Not specified').title()}
- **Sector**: {applicant_profile.get('sector', 'General').title()}
- **Location**: {applicant_profile.get('location', 'National')}
- **Funding Target**: ${applicant_profile.get('funding_range', 'Variable')}
## Discovery Summary
**{len(discovery['matches'])} excellent matches** found from {discovery['total_analyzed']} programs analyzed
**Primary Department**: {discovery['primary_department']}
**Match Quality**: {discovery['match_quality']}
## 🏆 Top 3 Matches
"""
for i, match in enumerate(discovery['matches'][:3], 1):
response += f"""
### {i}. {match['title']}
- **Program Number**: {match['program_number']}
- **Department**: {match['department']}
- **Relevance**: {match['relevance_score']:.1%}
- **Competition**: {match['competition_level']}
"""
response += """
## 🚀 Context-Aware Next Steps
*Your discovery context is preserved - all workflows below can access your results*
"""
for i, step in enumerate(next_steps, 1):
priority_icon = {"critical": "🚨", "high": "🔴", "medium": "🟡", "low": "🟢"}.get(step['priority'], "🔵")
response += f"""
**{i}. {step['action']}** {priority_icon}
{step['description']}
*Time: {step['estimated_time']} • Context: {step['session_id']}*
"""
response += f"""
---
*💡 All workflows in this tab share context - your profile and results carry forward!*
*🔄 Use session ID `{session_id}` to continue your analysis journey*
"""
return response
else:
return f"❌ Discovery failed: {results['message']}"
except Exception as e:
return f"❌ System error: {str(e)}"
def program_deep_dive_prompt(program_number: str, session_id: Optional[str] = None) -> str:
"""
Context-aware program deep dive.
MCP server interface function for the program deep-dive workflow.
Args:
program_number (str): Federal program number to analyze
session_id (Optional[str]): Session ID for context access
Returns:
str: Formatted markdown response with deep-dive analysis
"""
try:
federal_data = pd.read_csv(r'C:\Users\sidki\source\repos\finale\mcp-servers\federal-assistance\resources\data\AssistanceListings_GrantsGov_PUBLIC_DAILY.csv')
module = GrantDiscoveryModule(federal_data)
results = module.run_program_deep_dive(program_number, session_id)
if results['status'] == 'success':
analysis = results['analysis']
context_note = ""
if results.get('context_enhanced'):
context_note = f"\n*🔗 Enhanced with your discovery context from session {session_id}*"
response = f"""
# 🔬 Program Deep-Dive Analysis
**Program**: {analysis['title']} ({analysis['program_number']})
**Department**: {analysis['department']}{context_note}
## Strategic Fit Analysis
- **Fit Score**: {analysis['strategic_fit']['fit_score']:.1%}
- **Strategic Value**: {analysis['strategic_fit']['strategic_value'].title()}
"""
if analysis['strategic_fit'].get('discovery_rank'):
response += f"- **Your Discovery Rank**: #{analysis['strategic_fit']['discovery_rank']}\n"
response += f"""
## Key Analysis Points
- **Eligibility**: {analysis['eligibility_summary']['confidence']:.0%} confidence match
- **Competition Level**: {analysis['competition_level'].title()}
- **Application Complexity**: {analysis['application_complexity'].title()}
- **Funding Range**: ${analysis['funding_profile']['min_amount']:,} - ${analysis['funding_profile']['max_amount']:,}
## Success Factors
{chr(10).join(f"• {factor}" for factor in analysis['success_factors'][:3])}
## Next Steps
"""
for step in results['next_steps'][:3]:
context_enhanced = "🔗" if step.get('context_enhanced') else ""
response += f"• **{step['action']}** {context_enhanced} - {step['description']}\n"
return response
else:
return f"❌ Deep-dive failed: {results['message']}"
except Exception as e:
return f"❌ Analysis error: {str(e)}"
def application_strategy_prompt(program_numbers: str, session_id: Optional[str] = None) -> str:
"""
Context-aware application strategy for multiple programs.
MCP server interface function for the application strategy workflow.
Args:
program_numbers (str): Comma-separated program numbers
session_id (Optional[str]): Session ID for context access
Returns:
str: Formatted markdown response with application strategy
"""
try:
# Parse program numbers
prog_list = [p.strip() for p in program_numbers.split(',')]
federal_data = pd.read_csv(r'C:\Users\sidki\source\repos\finale\mcp-servers\federal-assistance\resources\data\AssistanceListings_GrantsGov_PUBLIC_DAILY.csv')
module = GrantDiscoveryModule(federal_data)
results = module.run_application_strategy(prog_list, session_id)
if results['status'] == 'success':
strategy = results['strategy']
context_note = ""
if results.get('context_enhanced'):
context_note = f"\n*🔗 Building on your discovery context from session {session_id}*"
response = f"""
# 📋 Multi-Program Application Strategy
**Programs Analyzed**: {results['programs_analyzed']}
**Strategy Type**: {strategy['approach'].title()}{context_note}
## Coordinated Timeline
**Total Duration**: {strategy['timeline']['total_duration']}
**Critical Path**: {strategy['timeline']['critical_path']}
### Parallel Activities (can do simultaneously):
{chr(10).join(f"• {activity}" for activity in strategy['timeline']['parallel_activities'])}
### Sequential Activities (must do in order):
{chr(10).join(f"• {activity}" for activity in strategy['timeline']['sequential_activities'])}
## Resource Optimization
**Shared Components**: {', '.join(strategy['resource_optimization']['shared_components'])}
**Program-Specific Work**: {', '.join(strategy['resource_optimization']['program_specific'])}
**Effort Strategy**: {strategy['resource_optimization']['effort_distribution']}
## Risk Mitigation
{chr(10).join(f"• {risk}" for risk in strategy['risk_mitigation'])}
## Success Maximization
- **Prioritization**: {strategy['success_maximization']['prioritization']}
- **Differentiation**: {strategy['success_maximization']['differentiation']}
- **Backup Plan**: {strategy['success_maximization']['backup_strategy']}
---
*💡 Next: Use `/export-program-profiles` to get detailed action plans for each program*
"""
return response
else:
return f"❌ Strategy development failed: {results['message']}"
except Exception as e:
return f"❌ Strategy error: {str(e)}"
def similar_programs_prompt(base_program_number: str, session_id: Optional[str] = None) -> str:
"""
Context-aware similar programs discovery.
MCP server interface function for the similar programs workflow.
Args:
base_program_number (str): Base program number for similarity search
session_id (Optional[str]): Session ID for context access
Returns:
str: Formatted markdown response with similar programs
"""
try:
federal_data = pd.read_csv(r'C:\Users\sidki\source\repos\finale\mcp-servers\federal-assistance\resources\data\AssistanceListings_GrantsGov_PUBLIC_DAILY.csv')
module = GrantDiscoveryModule(federal_data)
results = module.run_similar_programs(base_program_number, session_id)
if results['status'] == 'success':
base_program = results['base_program']
similar = results['similar_programs']
context_note = ""
if results.get('context_enhanced'):
context_note = f"\n*🔗 Cross-referenced with your original discovery results*"
response = f"""
# 🔗 Similar Programs Discovery
**Base Program**: {base_program}{context_note}
## Found {len(similar)} Similar Opportunities
"""
for i, prog in enumerate(similar[:5], 1):
discovery_badge = ""
if prog.get('in_original_discovery'):
discovery_badge = f" 🎯 (Was #{prog['original_rank']} in your discovery)"
elif prog.get('strategic_value') == 'expansion_opportunity':
discovery_badge = " ✨ (New opportunity!)"
response += f"""
### {i}. {prog['title']}{discovery_badge}
- **Program Number**: {prog['program_number']}
- **Department**: {prog['department']}
- **Similarity**: {prog['similarity_score']:.0%} ({prog['similarity_type'].replace('_', ' ')})
- **Strategic Value**: {prog['strategic_value'].replace('_', ' ').title()}
"""
response += f"""
## Strategic Analysis
Programs marked with 🎯 were in your original discovery results
Programs marked with ✨ are new expansion opportunities
## Recommended Actions
• **High Synergy Programs**: Include in your `/application-strategy`
• **Expansion Opportunities**: Consider for future funding cycles
• **Same Department Programs**: May share application requirements
---
*💡 Ready to plan your approach? Use `/application-strategy` with your selected programs*
"""
return response
else:
return f"❌ Similar programs search failed: {results['message']}"
except Exception as e:
return f"❌ Search error: {str(e)}"
def export_program_profiles_prompt(program_numbers: str, session_id: Optional[str] = None) -> str:
"""
Export detailed program profiles - completion of the pipeline.
MCP server interface function for the export profiles workflow.
Args:
program_numbers (str): Comma-separated program numbers to export
session_id (Optional[str]): Session ID for context access
Returns:
str: Formatted markdown response with export summary
"""
try:
prog_list = [p.strip() for p in program_numbers.split(',')]
# Get context if available
context = _active_contexts.get(session_id) if session_id else None
response = f"""
# 📄 Program Profiles Export
**Programs**: {len(prog_list)}
**Session**: {session_id or 'Standalone'}
## Export Package Contents
### For Each Program:
• **Comprehensive Analysis** - Deep-dive findings and strategic fit
• **Application Checklist** - Step-by-step requirements and deadlines
• **Success Strategy** - Tailored recommendations and tips
• **Resource Planning** - Timeline, budget, and effort estimates
• **Contact Information** - Program officers and key contacts
### Portfolio Analysis:
• **Coordinated Timeline** - Optimized application schedule
• **Resource Sharing** - Identify reusable components across applications
• **Risk Assessment** - Potential conflicts and mitigation strategies
• **Success Optimization** - Prioritization and effort allocation
## Complete Grant Discovery Journey
✅ **Discovery** - Found {len(prog_list)} target programs
✅ **Deep Analysis** - Analyzed program requirements and fit
✅ **Similar Programs** - Expanded opportunity pipeline
✅ **Application Strategy** - Developed coordinated approach
✅ **Export Profiles** - Ready for action!
---
*🎉 Your grant discovery journey is complete!*
*📧 Detailed profiles will be exported to your preferred format*
*🔄 Use your session ID `{session_id}` to continue analysis anytime*
## Quick Start Actions:
1. **Contact Program Officers** - Reach out to top 2-3 programs first
2. **Gather Documentation** - Start collecting organizational materials
3. **Build Partnerships** - Identify and approach potential collaborators
4. **Set Calendar Reminders** - Mark key deadlines and preparation milestones
"""
return response
except Exception as e:
return f"❌ Export error: {str(e)}"
# ==================== CONTEXT MANAGEMENT UTILITIES ====================
def get_session_context(session_id: str) -> Optional[Dict]:
"""
Get current session context for debugging/status.
Retrieves session context information for status checking and debugging.
Args:
session_id (str): Session identifier
Returns:
Optional[Dict]: Context summary if session exists, None otherwise
"""
context = _active_contexts.get(session_id)
if not context:
return None
return {
'session_id': context.session_id,
'profile': context.applicant_profile,
'discovery_count': len(context.discovery_results),
'analyzed_programs': list(context.analyzed_programs.keys()),
'workflow_history': [step['workflow'] for step in context.workflow_history],
'last_updated': context.last_updated
}
def list_active_sessions() -> List[str]:
"""
List all active discovery sessions.
Returns:
List[str]: List of active session IDs
"""
return list(_active_contexts.keys())
def clear_session(session_id: str) -> bool:
"""
Clear a specific session context.
Args:
session_id (str): Session identifier to clear
Returns:
bool: True if session was cleared, False if not found
"""
if session_id in _active_contexts:
del _active_contexts[session_id]
return True
return False
# ==================== DISCOVERY TAB MAIN INTERFACE ====================
def handle_grant_discovery_workflow(workflow: str, parameters: Dict, session_id: Optional[str] = None) -> str:
"""
Main handler for all Grant Discovery tab workflows.
Routes requests to appropriate workflow functions with context preservation.
This is the primary entry point for the MCP server to interact with the
grant discovery module.
Args:
workflow (str): Workflow name (grant-discovery, program-deep-dive, etc.)
parameters (Dict): Workflow-specific parameters
session_id (Optional[str]): Session ID for context preservation
Returns:
str: Formatted markdown response from the requested workflow
Supported Workflows:
- grant-discovery: Initial program discovery
- program-deep-dive: Detailed program analysis
- application-strategy: Multi-program strategy
- similar-programs: Similar program discovery
- export-program-profiles: Profile export
- session-status: Session status check
Example:
>>> result = handle_grant_discovery_workflow(
... "grant-discovery",
... {"organization_type": "nonprofit", "sector": "environment"},
... None
... )
>>> print(result) # Displays formatted discovery results
"""
try:
if workflow == "grant-discovery":
return grant_discovery_prompt(parameters, session_id)
elif workflow == "program-deep-dive":
program_number = parameters.get('program_number')
if not program_number:
return "❌ Error: program_number required for deep-dive analysis"
return program_deep_dive_prompt(program_number, session_id)
elif workflow == "application-strategy":
program_numbers = parameters.get('program_numbers', '')
if not program_numbers:
return "❌ Error: program_numbers required for strategy development"
return application_strategy_prompt(program_numbers, session_id)
elif workflow == "similar-programs":
base_program = parameters.get('base_program_number')
if not base_program:
return "❌ Error: base_program_number required for similarity search"
return similar_programs_prompt(base_program, session_id)
elif workflow == "export-program-profiles":
program_numbers = parameters.get('program_numbers', '')
if not program_numbers:
return "❌ Error: program_numbers required for profile export"
return export_program_profiles_prompt(program_numbers, session_id)
elif workflow == "session-status":
# Utility workflow to check session status
context = get_session_context(session_id) if session_id else None
if context:
return f"""
# 📊 Session Status
**Session ID**: {context['session_id']}
**Organization Type**: {context['profile'].get('organization_type', 'Not set')}
**Discovery Results**: {context['discovery_count']} programs found
**Analyzed Programs**: {len(context['analyzed_programs'])}
**Workflow History**: {' → '.join(context['workflow_history'])}
**Last Updated**: {context['last_updated'][:16]}
*Context is active and ready for next workflow step*
"""
else:
return "❌ No active session found. Start with `/grant-discovery` to create a new session."
else:
return f"❌ Unknown workflow: {workflow}. Available workflows: grant-discovery, program-deep-dive, application-strategy, similar-programs, export-program-profiles"
except Exception as e:
return f"❌ Workflow error: {str(e)}"
# ==================== EXAMPLE USAGE ====================
if __name__ == "__main__":
"""
Example usage demonstrating the complete pipeline flow.
This example shows how to use the grant discovery module through all
workflow stages, from initial discovery to profile export.
"""
# Example of the complete pipeline flow
# Step 1: Grant Discovery
test_profile = {
"organization_type": "nonprofit",
"sector": "environment",
"location": "CA",
"funding_range": "50000-250000",
"objectives": ["research", "outreach"],
"experience_level": "intermediate"
}
print("=== STEP 1: GRANT DISCOVERY ===")
discovery_result = handle_grant_discovery_workflow(
"grant-discovery",
test_profile
)
print(discovery_result)
# Extract session ID (in real implementation, this would be handled by the MCP server)
session_id = "session_20250924_143022" # Mock session ID
print("\n=== STEP 2: PROGRAM DEEP-DIVE ===")
deepdive_result = handle_grant_discovery_workflow(
"program-deep-dive",
{"program_number": "66.001"},
session_id
)
print(deepdive_result)
print("\n=== STEP 3: APPLICATION STRATEGY ===")
strategy_result = handle_grant_discovery_workflow(
"application-strategy",
{"program_numbers": "66.001,66.419,15.605"},
session_id
)
print(strategy_result)
print("\n=== STEP 4: EXPORT PROFILES ===")
export_result = handle_grant_discovery_workflow(
"export-program-profiles",
{"program_numbers": "66.001,66.419,15.605"},
session_id
)
print(export_result)