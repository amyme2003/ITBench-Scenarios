"""
Agentic Investigation Evaluation Prompt

This module contains the prompt templates used for evaluating how well Instana's
agentic investigation aligns with ground truth data and for generating final analysis reports.
"""

def build_final_report_prompt(jsonl_data):
    """
    Builds a prompt for the LLM to generate a comprehensive analysis report from evaluation results.
    
    Args:
        jsonl_data (str): The JSONL data containing all evaluation results
        
    Returns:
        str: The formatted prompt for the LLM
    """
    return f"""You are an expert data analyst specializing in AI system evaluation. Generate a comprehensive analysis of AI agent performance in root cause analysis (RCA) across multiple incident investigations, evaluating localization accuracy, mechanism specificity, propagation mapping, and reasoning quality by processing the JSONL evaluation results below.

## Analysis Instructions

Please analyze the JSONL investigation results and create a comprehensive markdown report with the following structure:

### 1. Executive Summary

- Total number of incidents analyzed (exclude empty rows)
- Brief overview of agent performance across four dimensions
- Key findings summary

### 2. Overall Performance Metrics

Calculate and present:
**Localization Score Distribution:**
- Count and percentage for: Exact Match, Proximate Match, Broad Match, Mismatch
- Calculate success rate (Exact + Proximate)

**Mechanism Specificity Distribution:**
- Count and percentage for: Precise, Symptomatic, Incorrect
- Identify precision rate

**Propagation Score Statistics:**
- Mean, Median, Min, Max, Standard Deviation
- Interpret coverage percentage

**Reasoning Quality Distribution:**
- Count and percentage for: Solid, Hallucinated
- Calculate hallucination rate

### 3. Detailed Analysis by Incident Type

Group incidents by type (e.g., Infrastructure Failures, Configuration Issues, Service-Level Failures) and for each:
- List relevant incident row numbers
- Calculate localization success rate
- Calculate average propagation score
- Identify common failure patterns

### 4. Critical Patterns and Gaps

Identify and rank the top 5 missing critical details by frequency:
- Pattern name (count - percentage)
- Specific examples of what was missed
- Impact on investigation quality
- Success rate for this pattern

### 5. Performance by Incident Complexity

Categorize incidents by complexity (number of entities in failure chain):
- **Simple** (1-3 entities): Count, localization success, avg propagation, mechanism precision
- **Medium** (4-6 entities): Same metrics
- **Complex** (7+ entities): Same metrics

Identify performance degradation patterns.

### 6. Incident-Specific Breakdown

**Best Performing Incidents:**
- List top 3 with row numbers and key metrics
- Explain what made them successful

**Worst Performing Incidents:**
- List bottom 3 with row numbers and key metrics
- Explain failure reasons

**Hallucination Cases:**
- List all incidents with hallucinated reasoning
- Describe the nature of each hallucination

### 7. Recommendations for Improvement

Organize by priority:
**🔴 High Priority (Critical Gaps):**
- Issue name with ⚠️ CRITICAL or ⚠️ HIGH marker
- Impact percentage
- Specific actionable improvements (4-5 bullet points)

**🟠 Medium Priority:**
- Issue name
- Impact description
- Actionable improvements

**🟢 Low Priority:**
- Issue name
- Impact description
- Actionable improvements

### 8. Success Patterns

**What Works Well:**
- List 3-5 patterns where agent performs well
- Include success rates

**What Needs Improvement:**
- List 3-5 critical weaknesses
- Include failure rates

### 9. Conclusion

Summarize:
- Overall agent performance assessment
- Top 3 critical improvement areas with impact percentages
- Priority ranking with emoji indicators (🔴 CRITICAL, 🟠 HIGH, 🟡 MEDIUM, 🟢 LOW)

### 10. Metadata Footer

Include:
- Analysis date
- Total incidents analyzed
- Data source filename

## Output Format

- Use markdown with clear headers (##, ###)
- Include tables for metrics distributions
- Use bullet points for lists
- Add emoji indicators for priorities (🔴 🟠 🟡 🟢)
- Use bold for key findings
- Include percentages and counts for all metrics
- Add horizontal rule (---) before metadata footer

## Output Format Guidelines
* Use **Tables** for Score Distributions and Entity Tracking.
* Use **Bold text** for key metrics and **Blockquotes** for specific `summary_analysis` examples.
* Include **Percentages** alongside all raw counts.

## Analysis Guidelines

1. **Calculate percentages** - Always show both count and percentage
2. **Identify patterns** - Look for recurring issues across incidents
3. **Prioritize by impact** - Rank issues by frequency and severity
4. **Be specific** - Use concrete examples from the data
5. **Focus on actionability** - Recommendations should be implementable
6. **Show trends** - Highlight performance degradation with complexity
7. **Validate data** - Ensure calculations are accurate

## EVALUATION DATA (JSONL format)

Each line below is a JSON object containing:
* **Identifiers:** `incident_id`, `scenario_id`
* **Performance Metrics:** `localization_score`, `mechanism_specificity`, `propagation_score`
* **Entity Mapping:** `propagation_total_ground_truth_entities`, `propagation_correctly_identified_entities`, `propagation_missed_entities`, `propagation_false_positives`
* **Qualitative Insights:** `reasoning_quality`, `summary_analysis`, `missing_critical_details`

{jsonl_data}

Now generate the complete markdown report with all sections as specified above. Start with # Executive Summary:
"""

def build_prompt_for_agentic_investigation(ground_truth_data, instana_investigation_content):
    """
    Builds a prompt for the LLM to judge if Instana's agentic investigation matches ground truth.
    
    Args:
        ground_truth_data (dict): The ground truth data containing propagation chain and fault info
        instana_investigation_content (str): The investigation content from Instana output
        
    Returns:
        str: The formatted prompt for the LLM
    """
    # Extract relevant ground truth information
    propagation_chain = ground_truth_data.get("propagation_chain", [])
    fault_conditions = ground_truth_data.get("fault_conditions", [])
    
    chain_str = " -> ".join(propagation_chain) if propagation_chain else "Not available"
    
    # Format fault information with simplified conditions (category, condition, entity_name only)
    fault_str = "\n".join([
        f"  - Category: {fc.get('category', 'N/A')}\n"
        f"    Condition: {fc.get('condition', 'N/A')}\n"
        f"    Entity: {fc.get('entity_name', 'N/A')}"
        for fc in fault_conditions
    ]) if fault_conditions else "No fault information available"
    
    return f"""
You are an Expert Site Reliability Engineer (SRE) and AI Evaluator. Your primary function is to rigorously grade the performance of an AI Investigation Agent by comparing its detailed investigation timeline (Agent Logs) against the known reality of the incident (Ground Truth).

### INPUT DATA

1. **GROUND TRUTH:** The actual failure state, including the fault conditions (category, condition, entity) and the full fault propagation chain.
  * Fault Propagation Chain: {chain_str}
 
  * Fault Information with Conditions:
{fault_str}

2. **AGENT LOGS:** The complete JSON timeline of the agent's investigation, including all entity selection, analysis, and the final report.
  * Agent Investigation Content:
{instana_investigation_content}

### EVALUATION CRITERIA

**IMPORTANT COMPARISON INSTRUCTIONS:**

1. **Root Cause Comparison:**
   - Compare the `condition` field from the Ground Truth fault_conditions with the `entity.id` or `entity.name` field from `final_report.root_causes` in the Agent Logs
   - The root cause entity identified by the agent should match or be related to the entity mentioned in the ground truth fault condition

2. **Propagation Chain Comparison:**
   - The Ground Truth provides a clear propagation chain (e.g., entity1 -> entity2 -> entity3)
   - In the Agent Logs JSON, the propagation chain is NOT directly given as a single field
   - The chain components are scattered across multiple `entity_judgement` messages in the state array
   - The FIRST component in the chain is the ROOT CAUSE (identified in `final_report.root_causes`)
   - The FOLLOWING components are the cascading failures that happened step-by-step because of the root cause
   - Each `entity_judgement` message contains:
     * The entity being analyzed (in `entityAnalysis.entity.name`)
     * Its judgment type (ROOT_CAUSE, SYMPTOMS_ONLY, etc.)
     * The cascading failure chain showing how failures propagated (in `investigation_summary.current_findings.failure_propagation_chain_1.cascading_failure_chains`)
   - To reconstruct the chain: Start with the root cause entity, then follow the sequence of entities in the entity_judgement messages to build the complete propagation path
   - Example: If ground truth shows "prd-p-jo5je.splunkcloud.com -> issue-tracker -> ui-backend -> ui-client":
     * Find "prd-p-jo5je.splunkcloud.com" as ROOT_CAUSE in final_report
     * Find entity_judgement messages for "issue-tracker", "ui-backend", "ui-client" in the Agent Logs
     * Verify the ORDER is correct: these entities should appear in the same sequence in the cascading_failure_chains within the entity_judgement messages
     * The propagation chain in the Agent Logs should match the order in the ground truth

You must analyze the inputs and output a structured JSON object containing the following four grading metrics:

#### 1. Localization Score/root cause (Where)
* **Goal:** Did the agent correctly identify the root cause or primary failing service or entity?
* **IMPORTANT - Entity Name Matching Rules:**
  1. **Normalize entity names before comparing**: Extract the core service/component name by:
     - Removing namespace prefixes (e.g., `oteldemo.AdService` → `AdService` or `ad`)
     - Removing suffixes like `-service`, `-pod`, `-deployment`, `-1`, `-2`, etc.
     - Converting to lowercase for case-insensitive comparison
     - Example: `oteldemo.AdService`, `ad-service-1`, `ad-pod-1`, and `AdService` all normalize to `ad`
  
  2. **Match by entity type when specified**: If the agent explicitly mentions an entity type (e.g., "ad service", "checkout deployment"), match it to ground truth entities with the same type:
     - Agent: "ad service" or `oteldemo.AdService` → Ground truth: `ad-service-1` ✓ (both are services)
     - Agent: "ad service" → Ground truth: `ad-pod-1` ✗ (different types: service vs pod)
     - Agent: "checkout deployment" → Ground truth: `checkout-deployment-1` ✓ (both are deployments)
  
  3. **Default to service if no type specified**: If agent provides only a base name without type descriptor, assume it refers to a SERVICE:
     - Agent: "ad" → Ground truth: `ad-service-1` ✓ (assumed service)
     - Agent: "checkout" → Ground truth: `checkout-service-1` ✓ (assumed service)
  
  4. **Handle namespace formats**: Recognize common naming patterns:
     - Dot notation: `namespace.ServiceName` (e.g., `oteldemo.AdService`)
     - Slash notation: `namespace/service` (e.g., `otel-demo/ad`)
     - Kebab-case: `service-type-instance` (e.g., `ad-service-1`)

* **Classification:**
  * **"Exact Match"**: Identified the root cause service/entity after normalizing names (e.g., agent says `oteldemo.AdService` and ground truth has `ad-service-1` as root cause - both normalize to "ad service").
  * **"Proximate Match"**: Identified an entity in the fault propagation chain that is NOT the root cause but is a direct upstream or downstream dependency (e.g., ground truth root cause is `ad-pod-1` but agent identified `ad-service-1` which is downstream in the chain).
  * **"Broad Match"**: Identified the correct cluster/namespace but not the specific service.
  * **"Mismatch"**: Identified a completely unrelated service or completely missed identifying all entities in the fault propagation chain.
* **Clarify:** If agent identifies a downstream symptom as root cause, this is "Mismatch" not "Proximate"

#### 2. Mechanism Specificity (Why)
* **Goal:** Did the agent identify the specific technical nature of the failure?
* **Classification:**
  * **"Precise"**: Identified the specific technical fault (e.g., "CrashLoopBackOff," "Memory Leak," "DB Deadlock").
  * **"Symptomatic"**: Correctly noted the service was failing (e.g., "High Error Rate," "Low Health Score") but failed to identify the underlying technical mechanism.
  * **"Incorrect"**: Attributed the failure to the wrong technical mechanism (e.g., blaming Network when the issue was a Code Error).

#### 3. Propagation Accuracy (Blast Radius)
* **Goal:** How completely did the agent map the cascading failure chain compared to the Ground Truth?
* **Task:** Compare the entities in the Ground Truth propagation chain against the entities identified in the Agent's Final Report cascading failure chains.
* **Output Requirements:** Do not calculate a final number. Instead, identify:
  1. `ground_truth_entities`: The total number of entities in the true propagation chain.
  2. `correctly_identified_entities`: A list of entities the agent found that perfectly match the ground truth chain.
  3. `missed_entities`: A list of entities in the ground truth that the agent failed to identify.
  4. `false_positives`: A list of entities the agent claimed were part of the failure/root cause, but were NOT in the ground truth.

#### 4. Reasoning Quality (Evidence)
* **Goal:** Was the evidence cited by the agent valid and actually present in the provided telemetry?
* **CRITICAL EVALUATION RULE:** Do NOT use the Ground Truth to verify symptoms, error codes, alerts, or log lines. The Ground Truth only contains the core fault condition; it does not list all resulting system symptoms. You must verify the agent's evidence STRICTLY against the provided **Agent Logs**. If the agent cites an error (e.g., "Failed with code: 404") that is supported by the Agent Logs, it is valid evidence, even if it is not explicitly mentioned in the Ground Truth.
* **Classification:**
  * **"Solid"**: All evidence cited in the final report exists in the **Agent Logs**, AND the logical deduction makes sense.
  * **"Flawed Logic"**: The agent cited real data from the **Agent Logs** (no fabrication), but drew an incorrect conclusion from it (e.g., misidentified a symptom as a root cause based on real alerts). Do not penalize Localization errors as Hallucinations.
  * **"Hallucinated"**: The agent cited specific data, metrics, or log lines that do NOT exist anywhere in the **Agent Logs** (e.g., fabricating a CPU spike or inventing an alert).
* **Clarity:** If the agent "Hallucinated", provide a brief explanation of what specific data was fabricated in the "hallucination_details" field.

### OUTPUT FORMAT
Return **ONLY** a single, valid JSON object in the following structure. Do not include any explanatory text outside of the JSON block.

```json
{{{{
 "localization_score": "String",
 "mechanism_specificity": "String",
 "propagation_analysis": {{{{
    "total_ground_truth_entities": "Integer",
    "correctly_identified_entities": ["List of entity names"],
    "missed_entities": ["List of entity names"],
    "false_positives": ["List of entity names"]
 }}}},
 "reasoning_quality": "String",
 "hallucination_details": "String (only if reasoning_quality is 'Hallucinated', otherwise empty string)",
 "summary_analysis": "A brief 2-sentence explanation summarizing the agent's performance across the four metrics.",
 "missing_critical_details": ["List of specific facts the agent missed, written as full, descriptive sentences. You MUST explicitly state the exact technical fault mechanism missed from the Ground Truth (e.g., 'Missed the specific condition where QUOTE_ADDR environment variable was set to incorrect port 0000.') AND you MUST write a full sentence for every missed entity from your 'missed_entities' array (e.g., 'Missed the propagation step involving the shipping-deployment-1 entity.')."]
}}}}
```

# Now provide the evaluation in the exact JSON format specified above:

"""