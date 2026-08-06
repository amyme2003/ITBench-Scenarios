#!/usr/bin/env python3
"""
Optimize investigation data for LLM evaluation by removing redundancy.

This script creates a minimal, evaluation-focused format that significantly
reduces token count while preserving all information needed for evaluation.

Usage:
    from optimize_investigation_data import optimize_investigation_json
    
    # Optimize in-place
    optimized = optimize_investigation_json(input_file, output_file)
    
    # Or use as standalone
    python optimize_investigation_data.py input.json output.json
"""

import json
import sys
from pathlib import Path
from typing import Dict, Any, List, Optional


def _extract_entity_info(entity: Dict[str, Any], entity_type: Optional[str] = None) -> Dict[str, Any]:
    """
    Extract essential entity information including plugin type.
    
    Args:
        entity: Entity dictionary with name, plugin_id, etc.
        entity_type: Optional type classification (e.g., "Root Cause", "Symptom")
        
    Returns:
        Simplified entity info with name, type, and plugin_type
    """
    entity_info = {
        "entity": entity.get("name"),
        "type": entity_type
    }
    
    # Extract last part of plugin_id if it exists
    plugin_id = entity.get("plugin_id", "")
    if plugin_id:
        # Get the last part after the last dot
        entity_info["plugin_type"] = plugin_id.split(".")[-1]
    
    return entity_info


def optimize_investigation_json(input_path: str, output_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Extract only essential information needed for evaluation.
    
    Removes:
    - Duplicate data across entity_judgements
    - Verbose investigation_summary in each judgement
    - Redundant entity metadata (IDs, steady_ids, plugin_ids)
    - Test/debug change events
    
    Args:
        input_path: Path to the input JSON file (can be raw or transformed)
        output_path: Optional path to save optimized JSON. If None, returns data only.
        
    Returns:
        Minimal evaluation-ready format
    """
    # Read input file
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    if "data" not in data or "state" not in data["data"]:
        raise ValueError("Invalid input format: missing 'data.state' field")
    
    state_array = data["data"]["state"]
    
    # Parse all state items if they're strings
    parsed_state = []
    for item in state_array:
        if isinstance(item, str):
            try:
                parsed_state.append(json.loads(item))
            except json.JSONDecodeError:
                continue
        else:
            parsed_state.append(item)
    
    # Extract only essential information
    selected_entities = []
    root_cause_entities = []
    symptom_entities = []
    change_events_summary = None
    final_report = None
    
    for item in parsed_state:
        if not isinstance(item, dict):
            continue
        
        msg_type = item.get("messageType")
        
        # Get initial entity selection (simplified)
        if msg_type == "select_entities":
            for entity in item.get("entities", []):
                entity_info = {
                    "name": entity.get("name"),
                    "reason": entity.get("reason_for_selection", "")
                }
                
                # Extract last part of plugin_id if it exists
                plugin_id = entity.get("plugin_id", "")
                if plugin_id:
                    # Get the last part after the last dot
                    entity_info["plugin_type"] = plugin_id.split(".")[-1]
                
                selected_entities.append(entity_info)
        
        # Get change events summary (filter out test events)
        elif msg_type == "change_event_analysis":
            change_data = item.get("data", {})
            correlated_events = change_data.get("correlated_events", [])
            
            # Filter out test/debug events
            filtered_events = []
            for event in correlated_events:
                event_details = event.get("event_details", {})
                problem = event_details.get("problem", "")
                
                # Skip test events
                if any(test_word in problem.lower() for test_word in ["test", "testing", "debug", "e2e"]):
                    continue
                
                entity = event_details.get("entity", {})
                event_info = {
                    "entity": entity.get("name"),
                    "event_type": event_details.get("event_type"),
                    "problem": problem[:100],  # Truncate
                    "timestamp": event_details.get("timestamp")
                }
                
                # Extract plugin_type if available
                plugin_id = entity.get("plugin_id", "")
                if plugin_id:
                    event_info["plugin_type"] = plugin_id.split(".")[-1]
                
                filtered_events.append(event_info)
            
            if filtered_events:
                change_events_summary = {
                    "count": len(filtered_events),
                    "events": filtered_events[:5]  # Keep only top 5
                }
        
        # # Get entity judgements (only verdict and key facts)
        # elif msg_type == "entity_judgement":
        #     analysis = item.get("entityAnalysis", {})
        #     entity = analysis.get("entity", {})
        #     judgement = analysis.get("entity_judgment", {})
            
        #     entity_info = {
        #         "name": entity.get("name"),
        #         "judgement": judgement.get("judgment"),
        #         "reason": judgement.get("reason", "")[:300]  # Truncate
        #     }
            
        #     if judgement.get("judgment") == "ROOT_CAUSE":
        #         root_cause_entities.append(entity_info)
        #     elif judgement.get("judgment") == "SYMPTOMS_ONLY":
        #         symptom_entities.append(entity_info)
        
        # Get final report (simplified)
        elif msg_type == "final_report":
            report = item.get("report", {})
            final_report = {
                "incident_summary": report.get("incident_summary", "")[:500],  # Truncate
                "root_causes": [
                    {
                        "entity": rc.get("entity", {}).get("name"),
                        "reason": rc.get("reason", "")[:300],  # Truncate
                        "propagation_chain": [
                            _extract_entity_info(chain_item.get("entity", {}), chain_item.get("type"))
                            for chain_item in rc.get("failure_propagation", {}).get("cascading_failure_chains", [])
                        ]
                    }
                    for rc in report.get("root_causes", [])
                ],
                "exonerated_entities": [
                    ex.get("entity", {}).get("name")
                    for ex in report.get("exonerated_entities", [])
                ]
            }
    
    # Create minimal output
    optimized = {
        "investigation_id": data.get("id"),
        "selected_entities": selected_entities,
        "change_events": change_events_summary,
        # "entity_analysis": {
        #     "root_causes": root_cause_entities,
        #     "symptoms": symptom_entities
        # },
        "final_report": final_report
    }
    
    # Save to output file if specified
    if output_path:
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(optimized, f, indent=2, ensure_ascii=False)
        print(f"✓ Optimized data saved to: {output_path}")
    
    return optimized


def main():
    """Main execution function for standalone use."""
    if len(sys.argv) < 2:
        print("Usage: python optimize_investigation_data.py <input_file> [output_file]")
        print("\nExample:")
        print("  python optimize_investigation_data.py investigation.json investigation-optimized.json")
        sys.exit(1)
    
    input_file = Path(sys.argv[1])
    
    # Determine output file
    if len(sys.argv) >= 3:
        output_file = Path(sys.argv[2])
    else:
        # Default: add '-optimized' suffix
        output_file = input_file.parent / f"{input_file.stem}-optimized{input_file.suffix}"
    
    # Check if input file exists
    if not input_file.exists():
        print(f"Error: File not found: {input_file}", file=sys.stderr)
        sys.exit(1)
    
    # Optimize the data
    print(f"Reading: {input_file}")
    try:
        optimized = optimize_investigation_json(str(input_file), str(output_file))
        
        # Print statistics
        input_size = input_file.stat().st_size
        output_size = output_file.stat().st_size
        reduction = ((input_size - output_size) / input_size) * 100 if input_size > 0 else 0
        
        print(f"✓ Optimization complete!")
        print(f"  Input:  {input_size:,} bytes")
        print(f"  Output: {output_size:,} bytes")
        print(f"  Reduction: {reduction:.1f}%")
        
        # Estimate tokens (rough: 1 token ≈ 4 characters)
        input_tokens = input_size // 4
        output_tokens = output_size // 4
        token_reduction = input_tokens - output_tokens
        
        print(f"\n  Estimated tokens:")
        print(f"  Input:  ~{input_tokens:,} tokens")
        print(f"  Output: ~{output_tokens:,} tokens")
        print(f"  Saved:  ~{token_reduction:,} tokens")
        
        if optimized.get("final_report"):
            root_causes = optimized["final_report"].get("root_causes", [])
            print(f"\n  Root causes: {len(root_causes)}")
            if optimized.get("entity_analysis"):
                print(f"  Symptoms: {len(optimized['entity_analysis']['symptoms'])}")
        
    except Exception as e:
        print(f"Error during optimization: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

# Made with Bob
