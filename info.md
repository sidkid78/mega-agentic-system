Briefing Document: Integrated Contextual Grant Discovery System

Executive Summary

The Integrated Contextual Grant Discovery System is a comprehensive software module designed to streamline the discovery, analysis, and application strategy for federal assistance programs. The system's core innovation is its ability to maintain a persistent, shared context across a multi-stage user journey. This "context awareness" allows each workflow to build upon the results of previous steps, providing personalized, intelligent, and efficient guidance.

The system is structured around five primary, interconnected workflows: initial Grant Discovery, Program Deep-Dive analysis, multi-program Application Strategy development, Similar Programs exploration, and final Program Profile Export. These workflows are managed by a central GrantDiscoveryModule and leverage a shared GrantDiscoveryContext dataclass to preserve session state, including user profiles, search results, and detailed analyses. This architecture avoids redundant processing, enhances strategic decision-making, and creates a seamless, guided experience from initial opportunity identification to final application planning.

Core System Architecture

The system is built upon a modular architecture designed for integrated, context-aware operation. The main components work in concert to manage data, state, and workflow execution.

* GrantDiscoveryModule: This is the central class that encapsulates all system logic and resources. It holds the federal assistance dataset and contains the methods for executing each of the distinct workflows. All shared resources, such as scoring weights and analysis patterns, are initialized and managed within this module.
* GrantDiscoveryContext: A critical dataclass that serves as the "memory" of a user's session. An instance of this class is created at the beginning of a grant discovery journey and is persisted via a unique session_id. It stores the applicant's profile, initial discovery results, cached program analyses, and a complete history of workflows executed during the session.
* Context Management: A global dictionary (_active_contexts) functions as an in-memory session store, mapping session_ids to their corresponding GrantDiscoveryContext objects. This mechanism allows the system to retrieve and update a user's context as they move between different workflows.
* MCP Server Interface: A layer of interface functions (grant_discovery_prompt, program_deep_dive_prompt, etc.) acts as the primary entry point for a client application. These functions handle incoming requests, call the appropriate GrantDiscoveryModule methods, and format the results into user-friendly Markdown.
* Workflow Handler: The handle_grant_discovery_workflow function is the main router. It directs incoming requests to the correct interface function based on the specified workflow, ensuring proper parameter handling and context preservation via the session_id.

Context Preservation and Management

The system's defining feature is its sophisticated management of user context, which enables a continuous and intelligent analysis journey. This is achieved through the GrantDiscoveryContext dataclass.

GrantDiscoveryContext Structure

This dataclass maintains the complete state of a user's interaction with the system.

Attribute	Type	Description
session_id	str	A unique identifier for the entire discovery session.
applicant_profile	Dict	Stores the user's organizational profile, including type, sector, location, and funding needs.
discovery_results	List[Dict]	A list of grant programs found during the initial discovery phase, including relevance scores.
analyzed_programs	Dict[str, Dict]	A cache of detailed program analyses, keyed by program number, to avoid redundant processing.
workflow_history	List[Dict]	A chronological log of each workflow step taken, including timestamps and results metadata.
last_updated	str	An ISO format timestamp indicating the last time the context was modified.

Context-Aware Functionality

The persistent context enables several advanced features:

* Analysis Caching: The program-deep-dive workflow checks the analyzed_programs cache before performing a new analysis, saving significant processing time.
* Personalized Recommendations: Workflows generate "next steps" that are tailored to the user's previous actions. For example, after a deep dive, the system can recommend a strategy that includes other top-ranked programs from the initial discovery.
* Enhanced Strategic Fit: The _assess_strategic_fit method leverages the discovery_results to determine if a program under analysis was a top match, providing its original rank and score.
* Synergistic Discovery: The similar-programs workflow cross-references its findings with the original discovery_results, flagging programs that represent high-synergy opportunities versus new expansion opportunities.

Integrated Workflows

The system guides the user through a logical progression of five core workflows, each building on the last.

1. Grant Discovery ()

* Purpose: The initial entry point for discovering relevant grant programs based on an applicant's profile.
* Process:
  1. Accepts an applicant_profile (organization type, sector, location, funding range, etc.).
  2. Creates a new GrantDiscoveryContext and a unique session_id.
  3. Executes a discovery analysis, calculating a relevance score for programs against the profile.
  4. Populates the context with the discovery_results.
  5. Generates context-aware "next steps," such as performing a deep-dive on the top match or developing a strategy for multiple high-scoring programs.

2. Program Deep-Dive ()

* Purpose: To perform a comprehensive, multi-faceted analysis of a single grant program.
* Process:
  1. Accepts a program_number and an optional session_id.
  2. If a session_id is provided, it first checks the context's cache for a pre-existing analysis.
  3. If not cached, it performs a detailed analysis covering eligibility, funding, complexity, competition, and strategic fit.
  4. The analysis is enhanced by the user's profile from the context to provide personalized insights and recommendations.
  5. The new analysis is stored in the GrantDiscoveryContext to prevent future redundant work.

3. Application Strategy ()

* Purpose: To develop a coordinated, multi-program application strategy that optimizes resource allocation and timelines.
* Process:
  1. Accepts a list of program_numbers and an optional session_id.
  2. Leverages cached or newly generated deep-dive analyses for each program.
  3. Develops an integrated strategy that includes an optimized timeline, identification of reusable application components, risk mitigation, and success maximization tactics.
  4. The output provides a clear plan for managing parallel and sequential activities across multiple applications.

4. Similar Programs ()

* Purpose: To expand the opportunity pipeline by identifying programs similar to a high-value target.
* Process:
  1. Accepts a base_program_number and an optional session_id.
  2. Identifies similar programs based on criteria like the administering department.
  3. Crucially, it enhances the results using the discovery_context by indicating which similar programs were part of the user's original discovery results, their rank, and their strategic value ("high_synergy" vs. "expansion_opportunity").

5. Export Program Profiles ()

* Purpose: The final workflow that consolidates all generated intelligence into a comprehensive, actionable export package.
* Process:
  1. Accepts a list of program_numbers and an optional session_id.
  2. Summarizes the complete grant discovery journey, confirming the completion of all prior stages.
  3. Generates a theoretical export package containing deep-dive analyses, application checklists, success strategies, and a portfolio-level analysis with a coordinated timeline and resource plan.

Analysis and Scoring Methodology

The GrantDiscoveryModule utilizes a set of pre-configured, shared resources to ensure consistent and robust analysis across all workflows.

Relevance Scoring Weights

The initial discovery process scores programs based on a weighted model where eligibility is the most critical factor.

Criterion	Weight	Description
eligibility_match	40%	Determines if the applicant is eligible to apply.
funding_fit	25%	Assesses if the program's funding amount matches the applicant's needs.
objective_alignment	20%	Measures alignment between the applicant's goals and the program's objectives.
geographic_relevance	10%	Considers the appropriateness of the program's location focus.
program_activity	5%	Checks if the program is currently active.

Semantic Matching

To bridge the gap between user terminology and federal program language, the system uses sector mappings.

* Sectors Mapped: healthcare, education, environment, agriculture, technology, housing, economic development.
* Example: A user profile with the sector environment is mapped to keywords like conservation, climate, energy, and pollution for matching against program descriptions.

Data Extraction Patterns

The system uses regular expressions to extract structured data from unstructured text in program descriptions.

* Deadline Patterns: Identifies fixed dates, monthly, quarterly, rolling, and annual deadlines.
* Eligibility Patterns: Extracts requirements related to organization type, geographic location, and financial status.

Application Complexity Assessment

A scoring system is used to classify the complexity of a grant application process.

Level	Score Weight	Indicators
simple	1	Basic application form.
moderate	2	Detailed application with narrative and budget.
complex	3	Multiple forms and technical proposals.
very_complex	4	Multi-stage process with peer review or site visits.

Technical Details

* Author: Federal Assistance Intelligence Team
* Version: 1.0.0
* Last Updated: 2025-01-24
* Primary Dependencies:
  * pandas
  * datetime / dateutil
  * typing
  * dataclasses
