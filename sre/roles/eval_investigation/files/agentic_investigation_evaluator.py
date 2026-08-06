"""
Agentic Investigation Evaluator

This script evaluates how well Instana's agentic investigation aligns with ground truth data
for IT incidents. It uses IBM's WatsonX AI to make judgments about the accuracy and completeness
of Instana's investigation by comparing it against known propagation chains, alerts, and fault information.
"""

import os
import json
import csv
import sys
from pathlib import Path
from ibm_watsonx_ai.foundation_models import ModelInference
from ibm_watsonx_ai import Credentials

# Ensure imports resolve relative to this file's directory (roles/eval_investigation/files/)
sys.path.insert(0, str(Path(__file__).parent))

from prompts.agentic_investigation_prompt import build_prompt_for_agentic_investigation
from common.config import config

def get_model():
    """
    Initialize and return the WatsonX AI model for evaluation.

    Returns:
        ModelInference: Configured WatsonX AI model instance
    """
    creds = Credentials(url=config.WATSONX_URL, api_key=config.WATSONX_API_KEY)
    return ModelInference(
        model_id="openai/gpt-oss-120b",
        credentials=creds,
        project_id=config.WATSONX_PROJECT_ID,
        # openai/gpt-oss-120b is a chat model — use the chat API
        # so the model follows system/user roles and outputs JSON directly
        # instead of reasoning in prose until hitting the token limit.
        params={"use_chat_api": True}
    )

def extract_ground_truth_data(ground_truths):
    """
    Extracts and structures ground truth information from scenario format files.
    Supports single scenario dict or list of scenario dicts (scenario-1.json, scenario-2.json, etc.).
    
    Args:
        ground_truths (dict or list): Scenario data - either a single scenario dict with 'scenario_id'
                                      or a list of scenario dicts
        
    Returns:
        dict: Dictionary mapping scenario IDs to structured ground truth data
    """
    ground_truth_by_id = {}
    
    # Handle single scenario dict
    if isinstance(ground_truths, dict):
        if "scenario_id" not in ground_truths:
            raise ValueError("Expected scenario dict to have 'scenario_id' field")
        scenarios = [ground_truths]
    # Handle list of scenarios
    elif isinstance(ground_truths, list):
        scenarios = ground_truths
    else:
        raise TypeError(f"Expected ground_truths to be a dict or list, but got {type(ground_truths).__name__}")
    
    for scenario in scenarios:
        # Get scenario ID
        scenario_id = scenario.get("scenario_id", "")
        if not scenario_id:
            print("Warning: Skipping scenario without scenario_id")
            continue
        
        # Build propagation chain from fault_propagation_chain
        propagation_chain = []
        if "fault_propagation_chain" in scenario:
            for prop in scenario["fault_propagation_chain"]:
                source = prop.get("source", "")
                target = prop.get("target", "")
                
                # Add source if it's the first item or different from last item
                if not propagation_chain or propagation_chain[-1] != source:
                    propagation_chain.append(source)
                propagation_chain.append(target)
        
        # Skip if propagation chain is empty
        if not propagation_chain:
            print(f"Skipping scenario {scenario_id} because fault_propagation_chain is empty")
            continue
        
        # Extract fault conditions from fault_condition field - only category, condition, and entity name
        fault_conditions = []
        faults = scenario.get("fault_condition", [])
        for fault in faults:
            entity = fault.get("entity", {})
            entity_name = entity.get("name", "") if isinstance(entity, dict) else str(entity)
            fault_conditions.append({
                "category": fault.get("category", ""),
                "condition": fault.get("condition", ""),
                "entity_name": entity_name
            })
        
        ground_truth_by_id[scenario_id] = {
            "propagation_chain": propagation_chain,
            "fault_conditions": fault_conditions
        }
    
    return ground_truth_by_id

def get_llm_judgment(model, prompt, incident_id=None):
    """
    Get LLM judgment on the investigation quality.
    
    Args:
        model: WatsonX AI model instance
        prompt (str): The evaluation prompt
        incident_id (str): Incident ID for logging purposes
        
    Returns:
        dict: A dictionary containing evaluation metrics
    """
    try:
        params = config.get_llm_params()

        print("\n" + "="*80)
        print(f"PROCESSING INVESTIGATION FOR INCIDENT: {incident_id}")
        print("="*80)
        print(prompt)
        print("="*80 + "\n")

        response = model.generate(prompt=prompt, params=params)

        print("\n" + "=" * 80)
        print("FULL LLM RESPONSE:")
        print("=" * 80)
        print(response)
        print("=" * 80 + "\n")

        generated_text = ""
        if isinstance(response, dict):
            # Chat API response shape: {"choices": [{"message": {"content": "..."}}]}
            if 'choices' in response:
                choices = response['choices']
                if choices and 'message' in choices[0]:
                    generated_text = choices[0]['message'].get('content', '').strip()
            # Generation API response shape: {"results": [{"generated_text": "..."}]}
            elif 'results' in response:
                results = response['results']
                if results and 'generated_text' in results[0]:
                    generated_text = results[0]['generated_text'].strip()
        elif isinstance(response, str):
            generated_text = response.strip()

        print(f"DEBUG: API response keys: {list(response.keys()) if isinstance(response, dict) else type(response)}")
        print(f"DEBUG: stop_reason = {response.get('results', [{}])[0].get('stop_reason') if isinstance(response, dict) and 'results' in response else 'n/a (chat api)'}")

        if not generated_text:
            print("WARNING: Empty response from LLM, returning default values")
            return {
                "localization_score": "Mismatch",
                "mechanism_specificity": "Incorrect",
                "propagation_score": 0.0,
                "reasoning_quality": "Hallucinated",
                "summary_analysis": "Empty response from LLM",
                "missing_critical_details": ["All details missing"]
            }

        # Try to parse JSON response
        import re

        print(f"\nDEBUG: generated_text length = {len(generated_text)} chars")
        print(f"DEBUG: generated_text (first 500 chars):\n{generated_text[:500]}")
        print(f"DEBUG: generated_text (last 500 chars):\n{generated_text[-500:]}")

        # Strategy 1: response wrapped in ```json ... ``` fences
        json_match = re.search(r'```json\s*(\{.*?\})\s*```', generated_text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1)
            print("DEBUG: Matched strategy 1 — ```json fence```")
        else:
            # Strategy 2: find the outermost JSON object (handles nested braces up to 2 levels)
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', generated_text, re.DOTALL)
            if json_match:
                json_str = json_match.group(0)
                print(f"DEBUG: Matched strategy 2 — bare JSON object (len={len(json_str)})")
            else:
                json_str = generated_text
                print("DEBUG: No JSON structure found — passing raw text to json.loads")

        print(f"DEBUG: json_str to parse (first 500 chars):\n{json_str[:500]}")

        try:
            judgment_data = json.loads(json_str)
            print("Successfully parsed JSON judgment:")
            print(json.dumps(judgment_data, indent=2))
            return judgment_data
        except json.JSONDecodeError as je:
            print(f"WARNING: Failed to parse JSON response: {str(je)}")
            print(f"DEBUG: JSONDecodeError at position {je.pos}, line {je.lineno}, col {je.colno}")
            print(f"DEBUG: Full json_str that failed to parse:\n{json_str}")

            return {
                "localization_score": "Mismatch",
                "mechanism_specificity": "Incorrect",
                "propagation_score": 0.0,
                "reasoning_quality": "Hallucinated",
                "summary_analysis": "Failed to parse LLM response",
                "missing_critical_details": ["Unable to parse response"]
            }

    except Exception as e:
        print(f"ERROR in get_llm_judgment: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            "localization_score": "Mismatch",
            "mechanism_specificity": "Incorrect",
            "propagation_score": 0.0,
            "reasoning_quality": "Hallucinated",
            "summary_analysis": f"Error: {str(e)}",
            "missing_critical_details": ["Error occurred during evaluation"]
        }

def _append_to_aggregate_files(evaluation_data, evaluation_results_dir):
    """
    Append evaluation data to aggregate JSONL and CSV files.
    Checks if incident_id already exists before appending.
    
    Args:
        evaluation_data (dict): The evaluation result to append
        evaluation_results_dir (str): Directory containing evaluation results
    """
    incident_id = evaluation_data.get("incident_id", "")
    
    # Define aggregate file paths
    jsonl_file = os.path.join(evaluation_results_dir, "aggregate_evaluations.jsonl")
    csv_file = os.path.join(evaluation_results_dir, "aggregate_evaluations.csv")
    
    # If incident_id already exists in JSONL, remove it before appending (overwrite behaviour)
    if os.path.exists(jsonl_file):
        with open(jsonl_file, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        kept = []
        for line in lines:
            try:
                data = json.loads(line.strip())
                if data.get("incident_id", "") != incident_id:
                    kept.append(line)
            except json.JSONDecodeError:
                kept.append(line)
        with open(jsonl_file, 'w', encoding='utf-8') as f:
            f.writelines(kept)
    
    # Append to JSONL file
    with open(jsonl_file, 'a', encoding='utf-8') as f:
        f.write(json.dumps(evaluation_data, ensure_ascii=False) + '\n')
    
    print(f"✓ Appended to JSONL: {jsonl_file}")
    
    # Prepare CSV row
    csv_row = {
        "incident_id": evaluation_data.get("incident_id", ""),
        "scenario_id": evaluation_data.get("scenario_id", ""),
        "localization_score": evaluation_data.get("localization_score", ""),
        "mechanism_specificity": evaluation_data.get("mechanism_specificity", ""),
        "propagation_score": evaluation_data.get("propagation_score", 0.0),
        "propagation_total_ground_truth_entities": evaluation_data.get("propagation_total_ground_truth_entities", 0),
        "propagation_correctly_identified_count": len(evaluation_data.get("propagation_correctly_identified_entities", [])),
        "propagation_correctly_identified_entities": "; ".join(evaluation_data.get("propagation_correctly_identified_entities", [])),
        "propagation_missed_count": len(evaluation_data.get("propagation_missed_entities", [])),
        "propagation_missed_entities": "; ".join(evaluation_data.get("propagation_missed_entities", [])),
        "propagation_false_positives_count": len(evaluation_data.get("propagation_false_positives", [])),
        "propagation_false_positives": "; ".join(evaluation_data.get("propagation_false_positives", [])),
        "reasoning_quality": evaluation_data.get("reasoning_quality", ""),
        "hallucination_details": evaluation_data.get("hallucination_details", ""),
        "summary_analysis": evaluation_data.get("summary_analysis", ""),
        "missing_critical_details": "; ".join(evaluation_data.get("missing_critical_details", [])) if isinstance(evaluation_data.get("missing_critical_details"), list) else str(evaluation_data.get("missing_critical_details", ""))
    }
    
    # Define CSV fieldnames
    fieldnames = [
        "incident_id",
        "scenario_id",
        "localization_score",
        "mechanism_specificity",
        "propagation_score",
        "propagation_total_ground_truth_entities",
        "propagation_correctly_identified_count",
        "propagation_correctly_identified_entities",
        "propagation_missed_count",
        "propagation_missed_entities",
        "propagation_false_positives_count",
        "propagation_false_positives",
        "reasoning_quality",
        "hallucination_details",
        "summary_analysis",
        "missing_critical_details"
    ]
    
    # If incident_id already exists in CSV, remove that row before appending (overwrite behaviour)
    existing_rows = []
    has_header = False
    if os.path.exists(csv_file) and os.path.getsize(csv_file) > 0:
        with open(csv_file, 'r', newline='', encoding='utf-8') as csvfile:
            reader = csv.DictReader(csvfile)
            has_header = True
            existing_rows = [row for row in reader if row.get("incident_id") != incident_id]
        # Rewrite file without the matching row
        with open(csv_file, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(existing_rows)

    # Append new row (write header if file is brand new)
    file_is_empty = not os.path.exists(csv_file) or os.path.getsize(csv_file) == 0
    with open(csv_file, 'a', newline='', encoding='utf-8') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        if file_is_empty:
            writer.writeheader()
        writer.writerow(csv_row)

    print(f"✓ Appended to CSV: {csv_file}")


def evaluate_agentic_investigation(ground_truths_file, instana_investigation_file):
    """
    Evaluates how well Instana's agentic investigation aligns with ground truth data.
    
    This function compares Instana's investigation content against known propagation chains,
    alerts, and fault information from ground truth data. It uses IBM's WatsonX AI to make
    judgments about the accuracy and completeness of the investigation.
    
    Args:
        ground_truths_file (str): Path to the JSON file containing ground truth data (single scenario file)
        instana_investigation_file (str): Path to the JSON file containing Instana investigation data
        
    Returns:
        dict: The evaluation result as a dictionary
    """
    model = get_model()
    
    # Load ground truth - expecting a single scenario file
    with open(ground_truths_file, "r") as f:
        ground_truth_scenario = json.load(f)
    
    with open(instana_investigation_file, "r") as f:
        instana_investigations = json.load(f)
    
        # Extract ground truth data from the single scenario
        ground_truth_by_id = extract_ground_truth_data([ground_truth_scenario])
        
        # Get the scenario_id from ground truth
        scenario_id = ground_truth_scenario.get("scenario_id", "unknown")
        
        # Extract incident number from scenario_id (e.g., "scenario-1" -> "1")
        incident_number = scenario_id.replace("scenario-", "")
        
        # Process the investigation
        incident_id = instana_investigations["investigation_id"]
        gt_data = ground_truth_by_id[scenario_id]
        
        # Print comparison information
        print(f"\n{'='*80}")
        print(f"COMPARISON FOR INCIDENT: {incident_id}")
        print(f"{'='*80}")
        print(f"\nGround Truth:")
        print(f"  Fault Conditions: {gt_data.get('fault_conditions', [])}")
        print(f"  Propagation Chain: {gt_data.get('propagation_chain', [])}")
            
        # Build prompt and get judgment
        prompt = build_prompt_for_agentic_investigation(gt_data, instana_investigations)
        judgment_data = get_llm_judgment(model, prompt, incident_id)
        
        # Extract metrics from judgment data
        localization = judgment_data.get("localization_score", "Mismatch")
        mechanism = judgment_data.get("mechanism_specificity", "Incorrect")
        propagation_data = judgment_data.get("propagation_analysis", {})
        reasoning = judgment_data.get("reasoning_quality", "Hallucinated")
        summary = judgment_data.get("summary_analysis", "")
        missing_details = judgment_data.get("missing_critical_details", [])
        
        # Calculate propagation score from detailed propagation data
        gt_total = propagation_data.get('total_ground_truth_entities', 0)
        correctly_identified = propagation_data.get('correctly_identified_entities', [])
        false_positives = propagation_data.get('false_positives', [])
        
        correct_count = len(correctly_identified) if isinstance(correctly_identified, list) else 0
        false_positives_count = len(false_positives) if isinstance(false_positives, list) else 0
        
        # Base calculation
        if gt_total > 0:
            base_score = correct_count / gt_total
        else:
            base_score = 0.0
        
        # Apply penalties for false positives
        penalty = false_positives_count * 0.1
        prop_score = max(0.0, base_score - penalty)
        
        print(f"\nPropagation Score Calculation:")
        print(f"  Ground Truth Entities: {gt_total}")
        print(f"  Correctly Identified: {correct_count}")
        print(f"  False Positives: {false_positives_count}")
        print(f"  Base Score: {base_score:.2f}")
        print(f"  Penalty: {penalty:.2f}")
        print(f"  Final Score: {prop_score:.2f}\n")
        
        # Calculate overall score based on the new metrics
        # Localization: Exact Match=1.0, Proximate=0.75, Broad=0.5, Mismatch=0.0
        loc_score = {
            "Exact Match": 1.0,
            "Proximate Match": 0.75,
            "Broad Match": 0.5,
            "Mismatch": 0.0
        }.get(localization, 0.0)
        
        # Mechanism: Precise=1.0, Symptomatic=0.5, Incorrect=0.0
        mech_score = {
            "Precise": 1.0,
            "Symptomatic": 0.5,
            "Incorrect": 0.0
        }.get(mechanism, 0.0)
        
        # Reasoning: Solid=1.0, Hallucinated=0.0
        reason_score = 1.0 if reasoning == "Solid" else 0.0
        
        # Overall credit: weighted average
        credit = (loc_score * 0.3 + mech_score * 0.3 + prop_score * 0.3 + reason_score * 0.1)
        
        # Prepare JSON output with complete evaluation data.
        # OUTPUT_DIR is injected as an env var by the AWX role; falls back to a local dir.
        evaluation_results_dir = os.environ.get(
            "OUTPUT_DIR",
            os.path.join(os.path.dirname(__file__), "evaluation_results")
        )
        os.makedirs(evaluation_results_dir, exist_ok=True)
        
        json_output_file = os.path.join(evaluation_results_dir, f"inc-{incident_number}-{incident_id}.json")
        
        json_output = {
            "incident_id": incident_id,
            "scenario_id": scenario_id,
            "localization_score": localization,
            "mechanism_specificity": mechanism,
            "propagation_score": round(prop_score, 2),
            "propagation_total_ground_truth_entities": gt_total,
            "propagation_correctly_identified_entities": correctly_identified if isinstance(correctly_identified, list) else [],
            "propagation_missed_entities": propagation_data.get('missed_entities', []) if isinstance(propagation_data.get('missed_entities'), list) else [],
            "propagation_false_positives": false_positives if isinstance(false_positives, list) else [],
            "reasoning_quality": reasoning,
            "hallucination_details": judgment_data.get("hallucination_details", ""),
            "summary_analysis": summary,
            "missing_critical_details": missing_details if isinstance(missing_details, list) else [],
        }
        
        with open(json_output_file, "w", encoding="utf-8") as json_file:
            json.dump(json_output, json_file, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Saved evaluation JSON to: {json_output_file}\n")
        
        # Append to aggregate files (JSONL and CSV)
        _append_to_aggregate_files(json_output, evaluation_results_dir)
        
        print("\n" + "="*80)
        print("EVALUATION SUMMARY:")
        print("="*80)
        print(f"Incident ID: {incident_id}")
        print(f"Scenario ID: {scenario_id}")
        print(f"Localization Score: {localization}")
        print(f"Mechanism Specificity: {mechanism}")
        print(f"Propagation Score: {prop_score:.2f}")
        print(f"Reasoning Quality: {reasoning}")
        print(f"Overall Credit: {credit:.2f}")
        print("="*80 + "\n")
        
        return json_output